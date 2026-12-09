//! DC05 SQLite adapter; all SQL and native types stay on this side of the port.
use crate::{persistence_port::*,runtime::{Runtime,RuntimeError},scheduler::WriteError,
    transaction::{self,Decision,Observation,Outcome,TransactionTicket}};
use rusqlite::{params,OptionalExtension};
use std::time::Duration;

pub(crate) struct SqliteSessionStore<'a>{runtime:&'a Runtime,profile:Profile}

fn profile_id(profile:Profile)->i32{
    i32::from_be_bytes([b'V',b'L',0,match profile{
        Profile::Autonomous=>b'A',Profile::Student=>b'S',Profile::Teacher=>b'T',
    }])
}
fn runtime_error(error:RuntimeError)->StoreError{
    match error{
        RuntimeError::Busy|RuntimeError::Write(WriteError::Busy)=>StoreError::Busy,
        RuntimeError::Closed|RuntimeError::Write(WriteError::Closed)=>StoreError::Closed,
        RuntimeError::Deadline=>StoreError::Deadline,
        _=>StoreError::Unavailable,
    }
}
type ScopeBindings=(&'static str,Option<[u8;16]>,Option<[u8;16]>,Option<[u8;16]>,Option<[u8;16]>);
fn bindings(scope:Scope)->ScopeBindings{
    match scope{
        Scope::Autonomous=>("autonomous",None,None,None,None),
        Scope::Classroom{school,classroom,year,teacher,..}=>
            ("classroom",Some(school.bytes()),Some(classroom.bytes()),Some(year.bytes()),Some(teacher.bytes())),
    }
}

pub(crate) struct SqliteReceipt {
    ticket:TransactionTicket<Version>,
    terminal:Option<WriteState>,
}
impl VersionReceipt for SqliteReceipt{
    fn cancel_pending(&self)->CancelRequest{
        match self.ticket.cancel_pending(){
            crate::scheduler::CancelRequest::Accepted=>CancelRequest::Accepted,
            crate::scheduler::CancelRequest::AlreadyAccepted=>CancelRequest::AlreadyAccepted,
            crate::scheduler::CancelRequest::TooLate=>CancelRequest::TooLate,
        }
    }
    fn observe(&mut self,timeout:Duration)->WriteState{
        if let Some(state)=self.terminal{return state}
        let state=match self.ticket.wait(timeout){
            Observation::Pending=>WriteState::Pending,
            Observation::NotStarted(WriteError::Cancelled)=>WriteState::Cancelled,
            Observation::NotStarted(_)|Observation::Finished(Outcome::Rejected{..})=>WriteState::NotStarted,
            Observation::Finished(Outcome::Committed(version))=>WriteState::Committed(version),
            Observation::Finished(Outcome::Conflict)=>WriteState::Conflict,
            Observation::Finished(Outcome::RolledBack{..})=>WriteState::RolledBack,
            Observation::Unknown(_)|Observation::Finished(Outcome::Uncertain{..})=>WriteState::Unknown,
        };
        if state!=WriteState::Pending{self.terminal=Some(state)}
        state
    }
}
impl<'a> SqliteSessionStore<'a>{
    pub(crate) fn new(runtime:&'a Runtime,profile:Profile)->Result<Self,StoreError>{
        let id=runtime.read(|db|db.pragma_query_value(None,"application_id",|r|r.get::<_,i32>(0)))
            .map_err(runtime_error)?;
        if id!=profile_id(profile){return Err(StoreError::WrongProfile)}
        Ok(Self{runtime,profile})
    }
    fn check(&self,key:SessionKey)->Result<(),StoreError>{
        if key.scope.profile()!=self.profile{Err(StoreError::WrongProfile)}else{Ok(())}
    }
}
impl SessionStore for SqliteSessionStore<'_>{
    type Receipt=SqliteReceipt;
    fn read_version(&self,key:SessionKey)->Result<Option<SessionVersion>,StoreError>{
        self.check(key)?;
        let (mode,school,classroom,year,teacher)=bindings(key.scope);
        let value=self.runtime.read(|db|{
            db.query_row("SELECT lock_version FROM lab_sessions WHERE session_id=?1 AND mode=?2 AND school_id IS ?3 AND classroom_id IS ?4 AND year_id IS ?5 AND teacher_membership_id IS ?6",
                params![&key.session.bytes()[..],mode,school.as_ref().map(|x|&x[..]),classroom.as_ref().map(|x|&x[..]),year.as_ref().map(|x|&x[..]),teacher.as_ref().map(|x|&x[..])],|r|r.get::<_,i64>(0)).optional()
        }).map_err(runtime_error)?;
        match value{
            None=>Ok(None),
            Some(v)=>Ok(Some(SessionVersion{key,version:Version::new(v).ok_or(StoreError::Unavailable)?})),
        }
    }
    fn advance_version(&self,key:SessionKey,expected:Version)->Result<SqliteReceipt,StoreError>{
        self.check(key)?;
        let next=expected.next().ok_or(StoreError::VersionExhausted)?;
        let (mode,school,classroom,year,teacher)=bindings(key.scope);
        let ticket=transaction::submit(self.runtime,128,move|tx|{
            let count=tx.execute("UPDATE lab_sessions SET lock_version=?7 WHERE session_id=?1 AND mode=?2 AND school_id IS ?3 AND classroom_id IS ?4 AND year_id IS ?5 AND teacher_membership_id IS ?6 AND lock_version=?8",
                params![&key.session.bytes()[..],mode,school.as_ref().map(|x|&x[..]),classroom.as_ref().map(|x|&x[..]),year.as_ref().map(|x|&x[..]),teacher.as_ref().map(|x|&x[..]),next.value(),expected.value()])?;
            match count{
                0=>Ok(Decision::Conflict),
                1=>Ok(Decision::Commit(next)),
                _=>Err(rusqlite::Error::InvalidQuery),
            }
        }).map_err(runtime_error)?;
        Ok(SqliteReceipt{ticket,terminal:None})
    }
}

fn freeze_scoped(tx:&rusqlite::Transaction<'_>,key:GroupKey,expected:Version,next:Version,at:i64)->rusqlite::Result<usize>{
    let (mode,school,classroom,year,teacher)=bindings(key.session.scope);
    // Existing schema triggers enforce classroom size and roster consistency.
    tx.execute("UPDATE session_groups SET frozen_at=?8,membership_version=?9 WHERE group_id=?7 AND session_id=?1 AND membership_version=?10 AND frozen_at IS NULL AND EXISTS (SELECT 1 FROM lab_sessions s WHERE s.session_id=?1 AND s.mode=?2 AND s.school_id IS ?3 AND s.classroom_id IS ?4 AND s.year_id IS ?5 AND s.teacher_membership_id IS ?6)",
        params![&key.session.session.bytes()[..],mode,school.as_ref().map(|x|&x[..]),classroom.as_ref().map(|x|&x[..]),year.as_ref().map(|x|&x[..]),teacher.as_ref().map(|x|&x[..]),&key.group.bytes()[..],at,next.value(),expected.value()])
}

impl GroupStore for SqliteSessionStore<'_>{
    type Receipt=SqliteReceipt;
    fn read_group(&self,key:GroupKey)->Result<Option<GroupSnapshot>,StoreError>{
        self.check(key.session)?;
        let (mode,school,classroom,year,teacher)=bindings(key.session.scope);
        let row=self.runtime.read(|db|{
            db.query_row("SELECT g.membership_version, g.frozen_at, (SELECT count(*) FROM session_group_members m WHERE m.group_id=g.group_id) FROM session_groups g JOIN lab_sessions s ON s.session_id=g.session_id WHERE s.session_id=?1 AND s.mode=?2 AND s.school_id IS ?3 AND s.classroom_id IS ?4 AND s.year_id IS ?5 AND s.teacher_membership_id IS ?6 AND g.group_id=?7",
                params![&key.session.session.bytes()[..],mode,school.as_ref().map(|x|&x[..]),classroom.as_ref().map(|x|&x[..]),year.as_ref().map(|x|&x[..]),teacher.as_ref().map(|x|&x[..]),&key.group.bytes()[..]],
                |r|Ok((r.get::<_,i64>(0)?,r.get::<_,Option<i64>>(1)?,r.get::<_,i64>(2)?))).optional()
        }).map_err(runtime_error)?;
        match row {
            None=>Ok(None),
            Some((v,frozen_at,count))=>Ok(Some(GroupSnapshot{key,membership_version:Version::new(v).ok_or(StoreError::Unavailable)?,
                frozen_at,member_count:u64::try_from(count).map_err(|_|StoreError::Unavailable)?})),
        }
    }
    fn freeze_group(&self,key:GroupKey,expected:Version,at:i64)->Result<SqliteReceipt,StoreError>{
        self.check(key.session)?;
        if self.profile==Profile::Student{return Err(StoreError::UnsupportedOperation)}
        if at<0{return Err(StoreError::InvalidTime)}
        let next=expected.next().ok_or(StoreError::VersionExhausted)?;
        let ticket=transaction::submit(self.runtime,128,move|tx|{
            let count=freeze_scoped(tx,key,expected,next,at)?;
            match count{
                0=>Ok(Decision::Conflict),
                1=>Ok(Decision::Commit(next)),
                _=>Err(rusqlite::Error::InvalidQuery),
            }
        }).map_err(runtime_error)?;
        Ok(SqliteReceipt{ticket,terminal:None})
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    use crate::admission::{Evidence,Factory,Installation,Journal};
    use rusqlite::{Connection,OpenFlags};
    const WAIT:Duration=Duration::from_secs(12);
    fn id(bytes:Vec<u8>)->Id{Id::new(bytes.try_into().unwrap()).unwrap()}
    fn exercise(profile:Profile,journal:Journal,letter:u8,name:&str){
        // Independent generated DB06 root, never the DC04 mutated database.
        let root=std::path::PathBuf::from(std::env::var_os("VL_DC05_FIXTURES").expect("explicit DC05 fixtures"))
            .join(format!("{}-{name}",char::from(letter)));
        let reference=Connection::open_with_flags(root.join("reference.sqlite"),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let approved=Evidence::read(&reference).unwrap();
        drop(reference);
        let factory=Factory{installation:Installation{root,relative:"candidate.sqlite".into(),application_id:profile_id(profile),version:9,journal},approved};
        let session=if profile==Profile::Autonomous{Id::new([0x71;16]).unwrap()}else{
            id(std::fs::read(factory.installation.root.join("dc04-session.bin")).unwrap())
        };
        let mut rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
        let scope=if profile==Profile::Autonomous{Scope::Autonomous}else{
            let (school,classroom,year,teacher)=rt.read(|db|db.query_row("SELECT school_id,classroom_id,year_id,teacher_membership_id FROM lab_sessions WHERE session_id=?1",
                [&session.bytes()[..]],|r|Ok((r.get::<_,Vec<u8>>(0)?,r.get::<_,Vec<u8>>(1)?,r.get::<_,Vec<u8>>(2)?,r.get::<_,Vec<u8>>(3)?)))).unwrap();
            Scope::Classroom{role:if profile==Profile::Student{SchoolRole::Student}else{SchoolRole::Teacher},
                school:id(school),classroom:id(classroom),year:id(year),teacher:id(teacher)}
        };
        let key=SessionKey{session,scope};
        let group=id(std::fs::read(factory.installation.root.join("dc05-group.bin")).unwrap());
        let invalid_group=id(std::fs::read(factory.installation.root.join("dc05-invalid-group.bin")).unwrap());
        let group_key=GroupKey{session:key,group};
        let invalid_key=GroupKey{session:key,group:invalid_group};
        let lost_key=GroupKey{session:key,group:id(std::fs::read(factory.installation.root.join("dc05-lost-receipt-group.bin")).unwrap())};
        let zero=Version::new(0).unwrap();
        let one=Version::new(1).unwrap();
        let intent=FreezeIntent{key:group_key,expected:zero,at:20};
        let lost_intent=FreezeIntent{key:lost_key,expected:zero,at:30};
        {
            let other=if profile==Profile::Autonomous{Profile::Student}else{Profile::Autonomous};
            assert!(matches!(SqliteSessionStore::new(&rt,other),Err(StoreError::WrongProfile)));
            let store=SqliteSessionStore::new(&rt,profile).unwrap();
            assert_eq!(store.read_version(key),Ok(Some(SessionVersion{key,version:zero})));
            let missing=SessionKey{session:Id::new([0x99;16]).unwrap(),scope};
            assert_eq!(store.read_version(missing),Ok(None));
            assert_eq!(store.advance_version(missing,zero).unwrap().observe(WAIT),WriteState::Conflict);
            assert!(matches!(store.advance_version(key,Version::new(i64::MAX).unwrap()),Err(StoreError::VersionExhausted)));
            if let Scope::Classroom{role,school,classroom,year,teacher}=scope{
                let wrong=Id::new([0x98;16]).unwrap();
                for bad in [
                    Scope::Classroom{role,school:wrong,classroom,year,teacher},
                    Scope::Classroom{role,school,classroom:wrong,year,teacher},
                    Scope::Classroom{role,school,classroom,year:wrong,teacher},
                    Scope::Classroom{role,school,classroom,year,teacher:wrong},
                ]{
                    let bad=SessionKey{session,scope:bad};
                    assert_eq!(store.read_version(bad),Ok(None));
                    assert_eq!(store.advance_version(bad,zero).unwrap().observe(WAIT),WriteState::Conflict);
                }
                let wrong_role=if role==SchoolRole::Student{SchoolRole::Teacher}else{SchoolRole::Student};
                let bad=SessionKey{session,scope:Scope::Classroom{role:wrong_role,school,classroom,year,teacher}};
                assert_eq!(store.read_version(bad),Err(StoreError::WrongProfile));
                assert!(matches!(store.advance_version(bad,zero),Err(StoreError::WrongProfile)));
            }
            // Gate a real writer, cancel a queued CAS through the driver-free port.
            let (signal,started)=std::sync::mpsc::channel();
            let (release,gate)=std::sync::mpsc::channel();
            let blocker=rt.submit(1,move|_|{
                signal.send(()).unwrap();gate.recv().unwrap();Ok(())
            }).unwrap();
            started.recv_timeout(WAIT).unwrap();
            let mut cancelled=store.advance_version(key,zero).unwrap();
            assert_eq!(cancelled.observe(Duration::ZERO),WriteState::Pending);
            assert_eq!(cancelled.cancel_pending(),CancelRequest::Accepted);
            assert_eq!(cancelled.cancel_pending(),CancelRequest::AlreadyAccepted);
            release.send(()).unwrap();
            assert_eq!(blocker.wait(WAIT),Ok(()));
            assert_eq!(cancelled.observe(WAIT),WriteState::Cancelled);
            assert_eq!(cancelled.observe(Duration::ZERO),WriteState::Cancelled);
            assert_eq!(store.read_version(key),Ok(Some(SessionVersion{key,version:zero})));
            let mut first=store.advance_version(key,zero).unwrap();
            let mut stale=store.advance_version(key,zero).unwrap();
            assert_eq!(first.observe(WAIT),WriteState::Committed(one));
            assert_eq!(first.cancel_pending(),CancelRequest::TooLate);
            assert_eq!(first.observe(Duration::ZERO),WriteState::Committed(one));
            assert_eq!(stale.observe(WAIT),WriteState::Conflict);
            assert_eq!(stale.observe(Duration::ZERO),WriteState::Conflict);
            assert_eq!(store.read_version(key),Ok(Some(SessionVersion{key,version:one})));
            let before=GroupSnapshot{key:group_key,membership_version:zero,member_count:2,frozen_at:None};
            assert_eq!(store.read_group(group_key),Ok(Some(before)));
            assert_eq!(store.reconcile_freeze(intent),Ok(FreezeEvidence::NotObserved));
            assert_eq!(store.reconcile_freeze(FreezeIntent{key:GroupKey{session:missing,group},..intent}),Ok(FreezeEvidence::NotVisible));
            assert_eq!(store.read_group(GroupKey{session:missing,group}),Ok(None));
            assert_eq!(store.read_group(GroupKey{session:key,group:Id::new([0x99;16]).unwrap()}),Ok(None));
            if let Scope::Classroom{role,school,classroom,year,teacher}=scope{
                let wrong=Id::new([0x98;16]).unwrap();
                for bad_scope in [
                    Scope::Classroom{role,school:wrong,classroom,year,teacher},
                    Scope::Classroom{role,school,classroom:wrong,year,teacher},
                    Scope::Classroom{role,school,classroom,year:wrong,teacher},
                    Scope::Classroom{role,school,classroom,year,teacher:wrong},
                ] {
                    let bad=GroupKey{session:SessionKey{session,scope:bad_scope},group};
                    assert_eq!(store.read_group(bad),Ok(None));
                    assert_eq!(store.reconcile_freeze(FreezeIntent{key:bad,..intent}),Ok(FreezeEvidence::NotVisible));
                    if profile==Profile::Teacher{
                        assert_eq!(store.freeze_group(bad,zero,20).unwrap().observe(WAIT),WriteState::Conflict);
                    }
                }
            }
            if profile==Profile::Student{
                assert!(matches!(store.freeze_group(group_key,zero,20),Err(StoreError::UnsupportedOperation)));
                assert_eq!(store.read_group(group_key),Ok(Some(before)));
            }else{
                assert!(matches!(store.freeze_group(group_key,zero,-1),Err(StoreError::InvalidTime)));
                assert!(matches!(store.freeze_group(group_key,Version::new(i64::MAX).unwrap(),20),Err(StoreError::VersionExhausted)));
                assert_eq!(store.freeze_group(GroupKey{session:missing,group},zero,20).unwrap().observe(WAIT),WriteState::Conflict);
                if profile==Profile::Teacher{
                    assert_eq!(store.freeze_group(invalid_key,zero,20).unwrap().observe(WAIT),WriteState::RolledBack);
                    assert_eq!(store.read_group(invalid_key),Ok(Some(GroupSnapshot{key:invalid_key,membership_version:zero,member_count:0,frozen_at:None})));
                }
                let mut first=store.freeze_group(group_key,zero,20).unwrap();
                let mut second=store.freeze_group(group_key,zero,21).unwrap();
                assert_eq!(first.observe(WAIT),WriteState::Committed(one));
                assert_eq!(first.observe(Duration::ZERO),WriteState::Committed(one));
                assert_eq!(second.observe(WAIT),WriteState::Conflict);
                assert_eq!(store.freeze_group(group_key,one,22).unwrap().observe(WAIT),WriteState::Conflict);
                assert_eq!(store.read_group(group_key),Ok(Some(GroupSnapshot{key:group_key,membership_version:one,member_count:2,frozen_at:Some(20)})));
                assert_eq!(store.reconcile_freeze(intent),Ok(FreezeEvidence::MatchingEffect));
                assert_eq!(store.reconcile_freeze(FreezeIntent{at:21,..intent}),Ok(FreezeEvidence::DifferentState));
                assert_eq!(store.reconcile_freeze(lost_intent),Ok(FreezeEvidence::NotObserved));
                // No receipt observation by the first caller. A competing
                // identical command sees conflict, yet its effect also matches.
                drop(store.freeze_group(lost_key,zero,30).unwrap());
                let mut competitor=store.freeze_group(lost_key,zero,30).unwrap();
                assert_eq!(competitor.observe(WAIT),WriteState::Conflict);
                assert_eq!(store.reconcile_freeze(lost_intent),Ok(FreezeEvidence::MatchingEffect));
            }
        }
        assert!(rt.close(WAIT));
        // New owner/runtime, no live ticket or cached receipt retained.
        {
            let mut reopened=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
            {
                let store=SqliteSessionStore::new(&reopened,profile).unwrap();
                let expected=if profile==Profile::Student{FreezeEvidence::NotObserved}else{FreezeEvidence::MatchingEffect};
                assert_eq!(store.reconcile_freeze(intent),Ok(expected));
                assert_eq!(store.reconcile_freeze(lost_intent),Ok(expected));
                assert_eq!(store.reconcile_freeze(FreezeIntent{at:31,..lost_intent}),Ok(if profile==Profile::Student{FreezeEvidence::NotObserved}else{FreezeEvidence::DifferentState}));
            }
            assert!(reopened.close(WAIT));
        }
        let _owner=crate::runtime::Owner::acquire(&factory.installation.root).unwrap();
        let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        assert_eq!(db.query_row("SELECT lock_version FROM lab_sessions WHERE session_id=?1",[&session.bytes()[..]],|r|r.get::<_,i64>(0)).unwrap(),1);
        let persisted=db.query_row("SELECT membership_version,frozen_at FROM session_groups WHERE group_id=?1",[&group.bytes()[..]],|r|Ok((r.get::<_,i64>(0)?,r.get::<_,Option<i64>>(1)?))).unwrap();
        assert_eq!(persisted,if profile==Profile::Student{(0,None)}else{(1,Some(20))});
        assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
        assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
    }
    #[test] #[ignore="requires generated DB06 adapter fixtures"] fn dc05_real_a_wal(){exercise(Profile::Autonomous,Journal::Wal,b'A',"wal")}
    #[test] #[ignore="requires generated DB06 adapter fixtures"] fn dc05_real_a_delete(){exercise(Profile::Autonomous,Journal::Delete,b'A',"delete")}
    #[test] #[ignore="requires generated DB06 adapter fixtures"] fn dc05_real_s_wal(){exercise(Profile::Student,Journal::Wal,b'S',"wal")}
    #[test] #[ignore="requires generated DB06 adapter fixtures"] fn dc05_real_s_delete(){exercise(Profile::Student,Journal::Delete,b'S',"delete")}
    #[test] #[ignore="requires generated DB06 adapter fixtures"] fn dc05_real_t_wal(){exercise(Profile::Teacher,Journal::Wal,b'T',"wal")}
    #[test] #[ignore="requires generated DB06 adapter fixtures"] fn dc05_real_t_delete(){exercise(Profile::Teacher,Journal::Delete,b'T',"delete")}
}

#[cfg(test)]
#[path="command_ledger_db06.rs"]
mod command_ledger_db06;
