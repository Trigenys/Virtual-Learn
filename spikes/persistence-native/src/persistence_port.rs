//! DC05 domain-facing contract: std only, no driver, SQL, connection or engine type.
//! Scope is provided by a trusted caller after authorization; not an auth service.
use std::time::Duration;

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct Id([u8;16]);
impl Id {
    pub(crate) fn new(bytes:[u8;16])->Option<Self>{
        (bytes != [0;16]).then_some(Self(bytes))
    }
    pub(crate) fn bytes(self)->[u8;16]{self.0}
}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct Version(i64);
impl Version {
    pub(crate) fn new(value:i64)->Option<Self>{(value>=0).then_some(Self(value))}
    pub(crate) fn value(self)->i64{self.0}
    pub(crate) fn next(self)->Option<Self>{self.0.checked_add(1).map(Self)}
}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum Profile { Autonomous, Student, Teacher }
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum SchoolRole { Student, Teacher }
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum Scope {
    Autonomous,
    Classroom { role:SchoolRole, school:Id, classroom:Id, year:Id, teacher:Id },
}
impl Scope {
    pub(crate) fn profile(self)->Profile{
        match self {
            Self::Autonomous=>Profile::Autonomous,
            Self::Classroom{role:SchoolRole::Student,..}=>Profile::Student,
            Self::Classroom{role:SchoolRole::Teacher,..}=>Profile::Teacher,
        }
    }
}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct SessionKey { pub session:Id, pub scope:Scope }
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct SessionVersion { pub key:SessionKey, pub version:Version }

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum StoreError { WrongProfile, UnsupportedOperation, InvalidTime, VersionExhausted, Busy, Closed, Deadline, Unavailable }
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum WriteState {
    Pending,
    Committed(Version),
    Conflict, // absent, out-of-scope or stale: deliberately indistinguishable
    NotStarted,
    Cancelled, // explicit cancellation won before admission
    RolledBack,
    Unknown, // reconcile; never replay based on this alone
}

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum CancelRequest { Accepted, AlreadyAccepted, TooLate }

pub(crate) trait VersionReceipt {
    fn cancel_pending(&self)->CancelRequest;
    fn observe(&mut self, timeout:Duration)->WriteState;
}
pub(crate) trait SessionStore {
    type Receipt:VersionReceipt;
    fn read_version(&self,key:SessionKey)->Result<Option<SessionVersion>,StoreError>;
    // Technical CAS pilot, not a business transition or externally exposed command.
    fn advance_version(&self,key:SessionKey,expected:Version)->Result<Self::Receipt,StoreError>;
}

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct GroupKey { pub session:SessionKey, pub group:Id }
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct GroupSnapshot {
    pub key:GroupKey, pub membership_version:Version, pub member_count:u64, pub frozen_at:Option<i64>,
}
// A caller can persist this intent before submission. It is not a command ID.
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct FreezeIntent { pub key:GroupKey, pub expected:Version, pub at:i64 }

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum FreezeEvidence {
    NotVisible,     // absent or out of scope, deliberately indistinguishable
    NotObserved,    // same pre-state, not proof that no accepted job is pending
    MatchingEffect, // desired durable state observed, NOT proof of command identity
    DifferentState, // competing or later state; never an automatic retry signal
}
fn classify_freeze(intent:FreezeIntent,snapshot:Option<GroupSnapshot>)->Result<FreezeEvidence,StoreError>{
    if intent.at<0{return Err(StoreError::InvalidTime)}
    let next=intent.expected.next().ok_or(StoreError::VersionExhausted)?;
    let Some(snapshot)=snapshot else{return Ok(FreezeEvidence::NotVisible)};
    if snapshot.key!=intent.key{return Err(StoreError::Unavailable)}
    Ok(if snapshot.frozen_at==Some(intent.at) && snapshot.membership_version==next{
        FreezeEvidence::MatchingEffect
    }else if snapshot.frozen_at.is_none() && snapshot.membership_version==intent.expected{
        FreezeEvidence::NotObserved
    }else{
        FreezeEvidence::DifferentState
    })
}
// Narrow domain port; no participant identities, raw SQL or general update method.
// Caller authorization remains mandatory; student writes are excluded in this slice.
pub(crate) trait GroupStore {
    type Receipt:VersionReceipt;
    fn read_group(&self,key:GroupKey)->Result<Option<GroupSnapshot>,StoreError>;
    fn freeze_group(&self,key:GroupKey,expected:Version,at:i64)->Result<Self::Receipt,StoreError>;
    // Pure observation; does not execute or requeue a write. Caller authorization applies.
    fn reconcile_freeze(&self,intent:FreezeIntent)->Result<FreezeEvidence,StoreError>{
        if intent.at<0{return Err(StoreError::InvalidTime)}
        intent.expected.next().ok_or(StoreError::VersionExhausted)?;
        classify_freeze(intent,self.read_group(intent.key)?)
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test] fn dc05_port_validates_value_objects(){
        assert_eq!(Id::new([0;16]),None);
        assert!(Id::new([1;16]).is_some());
        assert_eq!(Version::new(-1),None);
        assert_eq!(Version::new(i64::MAX).unwrap().next(),None);
        assert_eq!(Version::new(0).unwrap().next(),Version::new(1));
    }
    // A caller can use the port without importing SQLite, Runtime, or an ABI.
    struct Memory(Version);
    struct Receipt(WriteState);
    impl VersionReceipt for Receipt {
        fn cancel_pending(&self)->CancelRequest{CancelRequest::TooLate}
        fn observe(&mut self,_:Duration)->WriteState{self.0}
    }
    impl SessionStore for Memory {
        type Receipt=Receipt;
        fn read_version(&self,key:SessionKey)->Result<Option<SessionVersion>,StoreError>{
            Ok(Some(SessionVersion{key,version:self.0}))
        }
        fn advance_version(&self,_:SessionKey,expected:Version)->Result<Receipt,StoreError>{
            if expected!=self.0 {return Ok(Receipt(WriteState::Conflict))}
            Ok(Receipt(WriteState::Committed(expected.next().ok_or(StoreError::VersionExhausted)?)))
        }
    }
    fn read_through_port<S:SessionStore>(store:&S,key:SessionKey)->Option<SessionVersion>{
        store.read_version(key).unwrap()
    }
    #[test] fn dc05_port_accepts_driver_free_test_double(){
        let key=SessionKey{session:Id::new([1;16]).unwrap(),scope:Scope::Autonomous};
        let version=Version::new(7).unwrap();
        assert_eq!(read_through_port(&Memory(version),key),Some(SessionVersion{key,version}));
    }

    #[test] fn dc05_reconciliation_distinguishes_state_not_identity(){
        let key=GroupKey{session:SessionKey{session:Id::new([1;16]).unwrap(),scope:Scope::Autonomous},group:Id::new([2;16]).unwrap()};
        let zero=Version::new(0).unwrap();
        let one=Version::new(1).unwrap();
        let intent=FreezeIntent{key,expected:zero,at:20};
        let before=GroupSnapshot{key,membership_version:zero,member_count:2,frozen_at:None};
        let after=GroupSnapshot{membership_version:one,frozen_at:Some(20),..before};
        assert_eq!(classify_freeze(intent,None),Ok(FreezeEvidence::NotVisible));
        assert_eq!(classify_freeze(intent,Some(before)),Ok(FreezeEvidence::NotObserved));
        assert_eq!(classify_freeze(intent,Some(after)),Ok(FreezeEvidence::MatchingEffect));
        assert_eq!(classify_freeze(FreezeIntent{at:21,..intent},Some(after)),Ok(FreezeEvidence::DifferentState));
        assert_eq!(classify_freeze(intent,Some(GroupSnapshot{membership_version:one,..before})),Ok(FreezeEvidence::DifferentState));
        assert_eq!(classify_freeze(intent,Some(GroupSnapshot{frozen_at:Some(20),..before})),Ok(FreezeEvidence::DifferentState));
        assert_eq!(classify_freeze(intent,Some(GroupSnapshot{key:GroupKey{group:Id::new([3;16]).unwrap(),..key},..after})),Err(StoreError::Unavailable));
        assert_eq!(classify_freeze(FreezeIntent{at:-1,..intent},None),Err(StoreError::InvalidTime));
        assert_eq!(classify_freeze(FreezeIntent{expected:Version::new(i64::MAX).unwrap(),..intent},None),Err(StoreError::VersionExhausted));
    }
}
