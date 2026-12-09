//! Test-only integration of local command identity with real DB06 group schema.
//! The disposable fixture extension is not a migration or public API.
use super::*;
use crate::admission::{Evidence,Factory,Installation,Journal,Role};
use crate::recovery_tests::{backup,check,kill_after_marker};
use crate::runtime::Owner;
use rusqlite::{Connection,OpenFlags,Transaction};
use std::{path::{Path,PathBuf},io::Write,process::{Command as ProcessCommand,Stdio},thread};
const WAIT:Duration=Duration::from_secs(12);
const EXTENSION:&str=r#"
CREATE TABLE poc_local_commands(
 scope BLOB NOT NULL CHECK(length(scope)=81),
 subject BLOB NOT NULL CHECK(length(subject)=16 AND subject<>zeroblob(16)),
 command_id BLOB NOT NULL CHECK(length(command_id)=16 AND command_id<>zeroblob(16)),
 session_id BLOB NOT NULL,
 group_id BLOB NOT NULL,
 op INTEGER NOT NULL CHECK(op=1),
 expected INTEGER NOT NULL CHECK(expected>=0 AND expected<9223372036854775807),
 requested_at INTEGER NOT NULL CHECK(requested_at>=0),
 outcome INTEGER NOT NULL CHECK(outcome IN(0,1)),
 resulting_version INTEGER,
 CHECK((outcome=0 AND resulting_version IS NULL) OR
       (outcome=1 AND resulting_version IS NOT NULL AND resulting_version=expected+1)),
 PRIMARY KEY(scope,subject,command_id),
 FOREIGN KEY(session_id,group_id) REFERENCES session_groups(session_id,group_id)
) STRICT;
CREATE TRIGGER poc_local_no_update BEFORE UPDATE ON poc_local_commands
 BEGIN SELECT RAISE(ABORT,'immutable result'); END;
CREATE TRIGGER poc_local_no_delete BEFORE DELETE ON poc_local_commands
 BEGIN SELECT RAISE(ABORT,'retain result'); END;
"#;
#[derive(Clone,Copy)]
struct Command{intent:FreezeIntent,subject:Id,id:Id}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum ResultState{Applied(Version),Conflict,PayloadMismatch,NotVisible,NotRecorded}
fn id(n:u8)->Id{Id::new([n;16]).unwrap()}
fn read_id(path:PathBuf)->Id{Id::new(std::fs::read(path).unwrap().try_into().unwrap()).unwrap()}
fn namespace(key:SessionKey)->[u8;81]{
    let mut out=[0;81];
    out[0]=match key.scope.profile(){Profile::Autonomous=>b'A',Profile::Student=>b'S',Profile::Teacher=>b'T'};
    out[1..17].copy_from_slice(&key.session.bytes());
    if let Scope::Classroom{school,classroom,year,teacher,..}=key.scope{
        for (i,v) in [school,classroom,year,teacher].into_iter().enumerate(){
            out[17+i*16..33+i*16].copy_from_slice(&v.bytes());
        }
    }
    out
}
fn visible(db:&Connection,key:GroupKey)->rusqlite::Result<bool>{
    let (mode,school,classroom,year,teacher)=bindings(key.session.scope);
    Ok(db.query_row("SELECT 1 FROM session_groups g JOIN lab_sessions s ON s.session_id=g.session_id WHERE s.session_id=?1 AND s.mode=?2 AND s.school_id IS ?3 AND s.classroom_id IS ?4 AND s.year_id IS ?5 AND s.teacher_membership_id IS ?6 AND g.group_id=?7",
        params![&key.session.session.bytes()[..],mode,school.as_ref().map(|x|&x[..]),classroom.as_ref().map(|x|&x[..]),year.as_ref().map(|x|&x[..]),teacher.as_ref().map(|x|&x[..]),&key.group.bytes()[..]],|r|r.get::<_,i64>(0)).optional()?.is_some())
}
fn lookup(db:&Connection,c:Command)->rusqlite::Result<ResultState>{
    let k=c.intent.key;
    // Visibility precedes receipt disclosure; absence and scope mismatch coalesce.
    if !visible(db,k)?{return Ok(ResultState::NotVisible)}
    let row=db.query_row("SELECT session_id,group_id,op,expected,requested_at,outcome,resulting_version FROM poc_local_commands WHERE scope=?1 AND subject=?2 AND command_id=?3",
        params![&namespace(k.session)[..],&c.subject.bytes()[..],&c.id.bytes()[..]],
        |r|Ok((r.get::<_,Vec<u8>>(0)?,r.get::<_,Vec<u8>>(1)?,r.get::<_,i64>(2)?,r.get::<_,i64>(3)?,r.get::<_,i64>(4)?,r.get::<_,i64>(5)?,r.get::<_,Option<i64>>(6)?))).optional()?;
    let Some((session,group,op,expected,at,outcome,version))=row else{return Ok(ResultState::NotRecorded)};
    if session.as_slice()!=&k.session.session.bytes()[..]||group.as_slice()!=&k.group.bytes()[..]||op!=1||expected!=c.intent.expected.value()||at!=c.intent.at{
        return Ok(ResultState::PayloadMismatch)
    }
    match (outcome,version){
        (0,None)=>Ok(ResultState::Conflict),
        (1,Some(v)) if c.intent.expected.next().is_some_and(|n|n.value()==v)=>Ok(ResultState::Applied(Version::new(v).ok_or(rusqlite::Error::InvalidQuery)?)),
        _=>Err(rusqlite::Error::InvalidQuery),
    }
}
fn apply(tx:&Transaction<'_>,c:Command,fail:bool)->rusqlite::Result<Decision<ResultState>>{
    let k=c.intent.key;
    let next=c.intent.expected.next().ok_or(rusqlite::Error::InvalidQuery)?;
    if c.intent.at<0{return Err(rusqlite::Error::InvalidQuery)}
    match lookup(tx,c)?{
        ResultState::NotRecorded=>{},
        other=>return Ok(Decision::Commit(other)),
    }
    let affected=freeze_scoped(tx,k,c.intent.expected,next,c.intent.at)?;
    let (result,code,version)=match affected{
        0=>(ResultState::Conflict,0,None),
        1=>(ResultState::Applied(next),1,Some(next.value())),
        _=>return Err(rusqlite::Error::InvalidQuery),
    };
    tx.execute("INSERT INTO poc_local_commands VALUES(?1,?2,?3,?4,?5,1,?6,?7,?8,?9)",
        params![&namespace(k.session)[..],&c.subject.bytes()[..],&c.id.bytes()[..],&k.session.session.bytes()[..],&k.group.bytes()[..],c.intent.expected.value(),c.intent.at,code,version])?;
    if fail{return Err(rusqlite::Error::InvalidQuery)}
    Ok(Decision::Commit(result))
}
fn submit(store:&SqliteSessionStore<'_>,c:Command,fail:bool)->Result<TransactionTicket<ResultState>,StoreError>{
    store.check(c.intent.key.session)?;
    if store.profile==Profile::Student{return Err(StoreError::UnsupportedOperation)}
    if c.intent.at<0{return Err(StoreError::InvalidTime)}
    c.intent.expected.next().ok_or(StoreError::VersionExhausted)?;
    transaction::submit(store.runtime,256,move|tx|apply(tx,c,fail)).map_err(runtime_error)
}
fn observed(store:&SqliteSessionStore<'_>,c:Command)->Result<ResultState,StoreError>{
    store.check(c.intent.key.session)?;
    store.runtime.read(|db|lookup(db,c)).map_err(runtime_error)
}
// Known receipts must survive from outside the restored snapshot. The test
// harness retains them in memory; no production external witness is claimed.
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum Continuity{KnownReceiptPresent,HistoryDiverged}
fn compare_known_receipt(known:ResultState,observed:ResultState)->Continuity{
    if matches!(known,ResultState::Applied(_)|ResultState::Conflict)&&known==observed{
        Continuity::KnownReceiptPresent
    }else{
        Continuity::HistoryDiverged
    }
}
// Test-only continuity fence. Completeness/authenticity of this witness is
// assumed by the lab; equality of a subset is NOT production continuity proof.
#[derive(Clone,Copy)]
struct KnownReceipt{command:Command,result:ResultState}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum Fence{Unknown,Diverged}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum GuardedReply{Blocked(Fence),Result(ResultState)}
fn guarded_submit(store:&SqliteSessionStore<'_>,c:Command,witness:Option<Vec<KnownReceipt>>)
    ->Result<TransactionTicket<GuardedReply>,StoreError>{
    store.check(c.intent.key.session)?;
    if store.profile==Profile::Student{return Err(StoreError::UnsupportedOperation)}
    if c.intent.at<0{return Err(StoreError::InvalidTime)}
    c.intent.expected.next().ok_or(StoreError::VersionExhausted)?;
    // No new connection/queue or time-of-check/time-of-use gap. The fence
    // and effect/receipt are evaluated in the SAME DC04 writer transaction.
    transaction::submit(store.runtime,512,move|tx|{
        let Some(known)=witness else{return Ok(Decision::Commit(GuardedReply::Blocked(Fence::Unknown)))};
        if known.is_empty() || known.iter().any(|w|
            w.command.intent.key.session!=c.intent.key.session ||
            !matches!(w.result,ResultState::Applied(_)|ResultState::Conflict)){
            return Ok(Decision::Commit(GuardedReply::Blocked(Fence::Unknown)))
        }
        for w in known{
            if compare_known_receipt(w.result,lookup(tx,w.command)?)!=Continuity::KnownReceiptPresent{
                return Ok(Decision::Commit(GuardedReply::Blocked(Fence::Diverged)))
            }
        }
        match apply(tx,c,false)?{
            Decision::Commit(result)=>Ok(Decision::Commit(GuardedReply::Result(result))),
            Decision::Conflict=>Ok(Decision::Conflict),
        }
    }).map_err(runtime_error)
}
fn restore_campaign(factory:&Factory,profile:Profile,journal:Journal,earlier:Command,competing:Command){
    let snapshot=factory.installation.root.join("ledger-snapshot.sqlite");
    assert!(!snapshot.exists());
    let later=Command{intent:FreezeIntent{key:GroupKey{group:read_id(factory.installation.root.join("dc05-lost-receipt-group.bin")),..earlier.intent.key},at:30,..earlier.intent},id:id(0x58),..earlier};
    let one=Version::new(1).unwrap();
    let applied=ResultState::Applied(one);
    let base_count=if profile==Profile::Student{0}else{2};
    // Snapshot with exclusive ownership, identical admitted schema evidence.
    {
        let _owner=Owner::acquire(&factory.installation.root).unwrap();
        let source=factory.open(Role::Writer).unwrap();
        let dest=Connection::open(&snapshot).unwrap();
        backup(&source,&dest).unwrap();
        check(&dest);
        assert_eq!(Evidence::read(&dest).unwrap(),factory.approved);
        assert_eq!(lookup(&dest,later).unwrap(),ResultState::NotRecorded);
        assert_eq!(lookup(&dest,earlier).unwrap(),if profile==Profile::Student{ResultState::NotRecorded}else{applied});
        assert!(matches!(Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT),Err(RuntimeError::Busy)));
    }
    let mut rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
    let known_later={
        let store=SqliteSessionStore::new(&rt,profile).unwrap();
        assert_eq!(observed(&store,later),Ok(ResultState::NotRecorded));
        if profile==Profile::Student{
            assert!(matches!(submit(&store,later,false),Err(StoreError::UnsupportedOperation)));
            None
        }else{
            // Acknowledged command after the snapshot; witness stays outside it.
            let witness=vec![KnownReceipt{command:earlier,result:applied},
                KnownReceipt{command:competing,result:ResultState::Conflict}];
            assert_eq!(guarded_submit(&store,later,Some(witness.clone())).unwrap().wait(WAIT),
                Observation::Finished(Outcome::Committed(GuardedReply::Result(applied))));
            let mut complete=witness;
            complete.push(KnownReceipt{command:later,result:applied});
            assert_eq!(guarded_submit(&store,later,Some(complete)).unwrap().wait(WAIT),
                Observation::Finished(Outcome::Committed(GuardedReply::Result(applied))));
            assert_eq!(observed(&store,later),Ok(applied));
            assert_eq!(store.reconcile_freeze(later.intent),Ok(FreezeEvidence::MatchingEffect));
            Some(applied)
        }
    };
    assert_eq!(count(&rt),base_count+if known_later.is_some(){1}else{0});
    assert!(matches!(Owner::acquire(&factory.installation.root),Err(RuntimeError::Busy)));
    assert!(rt.close(WAIT));
    // Restore only the disposable candidate under exclusive maintenance.
    {
        let _owner=Owner::acquire(&factory.installation.root).unwrap();
        let source=Connection::open_with_flags(&snapshot,OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        check(&source);
        assert_eq!(Evidence::read(&source).unwrap(),factory.approved);
        let destination=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
        destination.pragma_update(None,"synchronous",journal.synchronous()).unwrap();
        backup(&source,&destination).unwrap();
        check(&destination);
        assert_eq!(Evidence::read(&destination).unwrap(),factory.approved);
        assert_eq!(destination.pragma_query_value(None,"journal_mode",|r|r.get::<_,String>(0)).unwrap(),match journal{Journal::Wal=>"wal",Journal::Delete=>"delete"});
        assert!(matches!(Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT),Err(RuntimeError::Busy)));
    }
    let mut rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
    {
        let store=SqliteSessionStore::new(&rt,profile).unwrap();
        assert_eq!(count(&rt),base_count);
        assert_eq!(observed(&store,later),Ok(ResultState::NotRecorded));
        assert_eq!(store.reconcile_freeze(later.intent),Ok(FreezeEvidence::NotObserved));
        if let Some(known)=known_later{
            assert_eq!(compare_known_receipt(known,observed(&store,later).unwrap()),Continuity::HistoryDiverged);
            assert_eq!(compare_known_receipt(applied,observed(&store,earlier).unwrap()),Continuity::KnownReceiptPresent);
            assert_eq!(compare_known_receipt(ResultState::Conflict,observed(&store,competing).unwrap()),Continuity::KnownReceiptPresent);
            assert_eq!(store.reconcile_freeze(earlier.intent),Ok(FreezeEvidence::MatchingEffect));
            // The test witness retains a result acknowledged after the snapshot.
            // Neither a duplicate, a lost command, nor a new command may mutate.
            let complete=vec![KnownReceipt{command:earlier,result:applied},
                KnownReceipt{command:competing,result:ResultState::Conflict},
                KnownReceipt{command:later,result:known}];
            let fresh=Command{id:id(0x59),..later};
            for command in [earlier,later,fresh]{
                assert_eq!(guarded_submit(&store,command,Some(complete.clone())).unwrap().wait(WAIT),
                    Observation::Finished(Outcome::Committed(GuardedReply::Blocked(Fence::Diverged))));
            }
            for witness in [None,Some(vec![]),Some(vec![KnownReceipt{command:earlier,result:ResultState::NotRecorded}])]{
                assert_eq!(guarded_submit(&store,fresh,witness).unwrap().wait(WAIT),
                    Observation::Finished(Outcome::Committed(GuardedReply::Blocked(Fence::Unknown))));
            }
            let wrong=KnownReceipt{command:earlier,result:ResultState::Conflict};
            assert_eq!(guarded_submit(&store,fresh,Some(vec![wrong])).unwrap().wait(WAIT),
                Observation::Finished(Outcome::Committed(GuardedReply::Blocked(Fence::Diverged))));
            assert_eq!(observed(&store,later),Ok(ResultState::NotRecorded));
            assert_eq!(observed(&store,fresh),Ok(ResultState::NotRecorded));
            assert_eq!(store.reconcile_freeze(later.intent),Ok(FreezeEvidence::NotObserved));
            assert_eq!(count(&rt),base_count);
            // No retention/garbage-collection bypass in this candidate.
            for sql in ["DELETE FROM poc_local_commands WHERE outcome=0",
                "DELETE FROM poc_local_commands WHERE outcome=1"]{
                assert!(rt.submit(1,move|db|db.execute(sql,[])).unwrap().wait(WAIT).is_err());
            }
            assert_eq!(count(&rt),base_count);
        }else{
            assert_eq!(observed(&store,earlier),Ok(ResultState::NotRecorded));
            assert_eq!(observed(&store,competing),Ok(ResultState::NotRecorded));
            assert_eq!(store.reconcile_freeze(earlier.intent),Ok(FreezeEvidence::NotObserved));
        }
        // No effect is reapplied after restore. Guarded probes are blocked before
        // mutation. A production recovery fence requires an independent witness.
    }
    assert!(rt.close(WAIT));
}
fn count(rt:&Runtime)->i64{rt.read(|db|db.query_row("SELECT count(*) FROM poc_local_commands",[],|r|r.get(0))).unwrap()}
fn extend_fixture(root:PathBuf,profile:Profile,journal:Journal)->Factory{
    let ref_path=root.join("reference.sqlite");
    let original=Evidence::read(&Connection::open_with_flags(&ref_path,OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap()).unwrap();
    let mut factory=Factory{installation:Installation{root,relative:"candidate.sqlite".into(),application_id:profile_id(profile),version:9,journal},approved:original};
    // Extend independent reference and candidate only before runtime admission.
    // The unextended canonical factory must reject the new schema.
    for path in [ref_path.clone(),factory.installation.path().unwrap()]{
        let db=Connection::open(path).unwrap();
        db.execute_batch("PRAGMA foreign_keys=ON; PRAGMA recursive_triggers=ON;").unwrap();
        assert_eq!(db.pragma_query_value(None,"user_version",|r|r.get::<_,i64>(0)).unwrap(),9);
        db.execute_batch(EXTENSION).unwrap();
        assert_eq!(db.pragma_query_value(None,"user_version",|r|r.get::<_,i64>(0)).unwrap(),9);
    }
    assert!(matches!(Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT),Err(RuntimeError::Admission)));
    factory.approved=Evidence::read(&Connection::open_with_flags(ref_path,OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap()).unwrap();
    factory
}
fn group_key(rt:&Runtime,factory:&Factory,profile:Profile,marker:&str)->GroupKey{
    let session=if profile==Profile::Autonomous{id(0x71)}else{read_id(factory.installation.root.join("dc04-session.bin"))};
    let scope=if profile==Profile::Autonomous{Scope::Autonomous}else{
        let (school,classroom,year,teacher)=rt.read(|db|db.query_row("SELECT school_id,classroom_id,year_id,teacher_membership_id FROM lab_sessions WHERE session_id=?1",
            [&session.bytes()[..]],|r|Ok((r.get::<_,Vec<u8>>(0)?,r.get::<_,Vec<u8>>(1)?,r.get::<_,Vec<u8>>(2)?,r.get::<_,Vec<u8>>(3)?)))).unwrap();
        let parse=|v:Vec<u8>|Id::new(v.try_into().unwrap()).unwrap();
        Scope::Classroom{role:if profile==Profile::Student{SchoolRole::Student}else{SchoolRole::Teacher},school:parse(school),classroom:parse(classroom),year:parse(year),teacher:parse(teacher)}
    };
    GroupKey{session:SessionKey{session,scope},group:read_id(factory.installation.root.join(marker))}
}
fn exercise(profile:Profile,journal:Journal,letter:u8,name:&str){
    let root=PathBuf::from(std::env::var_os("VL_DC05_LEDGER_FIXTURES").expect("independent fixtures"))
        .join(format!("{}-{name}",char::from(letter)));
    let factory=extend_fixture(root,profile,journal);
    let mut rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
    let key=group_key(&rt,&factory,profile,"dc05-group.bin");
    let session=key.session.session;
    let scope=key.session.scope;
    let zero=Version::new(0).unwrap();
    let one=Version::new(1).unwrap();
    // Subject is a synthetic authorized context fixture, never a caller-controlled production token.
    let c=Command{intent:FreezeIntent{key,expected:zero,at:20},subject:id(0x51),id:id(0x52)};
    let competing=Command{id:id(0x53),..c};
    {
        let store=SqliteSessionStore::new(&rt,profile).unwrap();
        assert_eq!(observed(&store,c),Ok(ResultState::NotRecorded));
        if profile==Profile::Student{
            assert!(matches!(submit(&store,c,false),Err(StoreError::UnsupportedOperation)));
        }else{
            assert!(matches!(submit(&store,c,true).unwrap().wait(WAIT),Observation::Finished(Outcome::RolledBack{..})));
            assert_eq!(count(&rt),0);
            assert_eq!(store.reconcile_freeze(c.intent),Ok(FreezeEvidence::NotObserved));
            let a=submit(&store,c,false).unwrap();
            let b=submit(&store,c,false).unwrap();
            let d=submit(&store,competing,false).unwrap();
            assert_eq!(a.wait(WAIT),Observation::Finished(Outcome::Committed(ResultState::Applied(one))));
            assert_eq!(b.wait(WAIT),Observation::Finished(Outcome::Committed(ResultState::Applied(one))));
            assert_eq!(d.wait(WAIT),Observation::Finished(Outcome::Committed(ResultState::Conflict)));
            assert_eq!(count(&rt),2);
            let changed=Command{intent:FreezeIntent{at:21,..c.intent},..c};
            assert_eq!(observed(&store,changed),Ok(ResultState::PayloadMismatch));
            assert_eq!(submit(&store,changed,false).unwrap().wait(WAIT),Observation::Finished(Outcome::Committed(ResultState::PayloadMismatch)));
            let other_subject=Command{subject:id(0x54),..c};
            assert_eq!(observed(&store,other_subject),Ok(ResultState::NotRecorded));
            let missing=Command{intent:FreezeIntent{key:GroupKey{group:id(0x55),..key},..c.intent},..c};
            assert_eq!(observed(&store,missing),Ok(ResultState::NotVisible));
            assert_eq!(submit(&store,missing,false).unwrap().wait(WAIT),Observation::Finished(Outcome::Committed(ResultState::NotVisible)));
            if let Scope::Classroom{role,school,classroom,year,teacher}=scope{
                for bad in [Scope::Classroom{role,school:id(0x56),classroom,year,teacher},
                    Scope::Classroom{role,school,classroom:id(0x56),year,teacher},
                    Scope::Classroom{role,school,classroom,year:id(0x56),teacher},
                    Scope::Classroom{role,school,classroom,year,teacher:id(0x56)}]{
                    let outside=Command{intent:FreezeIntent{key:GroupKey{session:SessionKey{session,scope:bad},..key},..c.intent},..c};
                    assert_eq!(observed(&store,outside),Ok(ResultState::NotVisible));
                    assert_eq!(submit(&store,outside,false).unwrap().wait(WAIT),Observation::Finished(Outcome::Committed(ResultState::NotVisible)));
                }
                let empty=Command{intent:FreezeIntent{key:GroupKey{group:read_id(factory.installation.root.join("dc05-invalid-group.bin")),..key},..c.intent},id:id(0x57),..c};
                assert!(matches!(submit(&store,empty,false).unwrap().wait(WAIT),Observation::Finished(Outcome::RolledBack{..})));
                assert_eq!(observed(&store,empty),Ok(ResultState::NotRecorded));
            }
            assert_eq!(store.reconcile_freeze(c.intent),Ok(FreezeEvidence::MatchingEffect));
            assert_eq!(count(&rt),2);
            for sql in ["UPDATE poc_local_commands SET requested_at=21","DELETE FROM poc_local_commands","INSERT OR REPLACE INTO poc_local_commands SELECT * FROM poc_local_commands"]{
                assert!(rt.submit(1,move|db|db.execute(sql,[])).unwrap().wait(WAIT).is_err());
            }
        }
    }
    assert!(rt.close(WAIT));
    let mut reopened=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
    {
        let store=SqliteSessionStore::new(&reopened,profile).unwrap();
        assert_eq!(observed(&store,c),Ok(if profile==Profile::Student{ResultState::NotRecorded}else{ResultState::Applied(one)}));
        assert_eq!(observed(&store,competing),Ok(if profile==Profile::Student{ResultState::NotRecorded}else{ResultState::Conflict}));
        assert_eq!(count(&reopened),if profile==Profile::Student{0}else{2});
        assert_eq!(store.reconcile_freeze(c.intent),Ok(if profile==Profile::Student{FreezeEvidence::NotObserved}else{FreezeEvidence::MatchingEffect}));
    }
    assert!(reopened.close(WAIT));
    restore_campaign(&factory,profile,journal,c,competing);
    let _owner=crate::runtime::Owner::acquire(&factory.installation.root).unwrap();
    let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
    assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
}
#[test] #[ignore="requires independent extended DB06 fixtures"] fn dc05_ledger_real_a_wal(){exercise(Profile::Autonomous,Journal::Wal,b'A',"wal")}
#[test] #[ignore="requires independent extended DB06 fixtures"] fn dc05_ledger_real_a_delete(){exercise(Profile::Autonomous,Journal::Delete,b'A',"delete")}
#[test] #[ignore="requires independent extended DB06 fixtures"] fn dc05_ledger_real_s_wal(){exercise(Profile::Student,Journal::Wal,b'S',"wal")}
#[test] #[ignore="requires independent extended DB06 fixtures"] fn dc05_ledger_real_s_delete(){exercise(Profile::Student,Journal::Delete,b'S',"delete")}
#[test] #[ignore="requires independent extended DB06 fixtures"] fn dc05_ledger_real_t_wal(){exercise(Profile::Teacher,Journal::Wal,b'T',"wal")}
#[test] #[ignore="requires independent extended DB06 fixtures"] fn dc05_ledger_real_t_delete(){exercise(Profile::Teacher,Journal::Delete,b'T',"delete")}

fn crash_factory(root:PathBuf,profile:Profile,journal:Journal)->Factory{
    let approved=Evidence::read(&Connection::open_with_flags(root.join("reference.sqlite"),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap()).unwrap();
    Factory{installation:Installation{root,relative:"candidate.sqlite".into(),application_id:profile_id(profile),version:9,journal},approved}
}
fn signal_boundary(root:&Path,marker:&str){
    let mut ready=std::fs::OpenOptions::new().create_new(true).write(true).open(root.join(marker)).unwrap();
    ready.write_all(b"1").unwrap();
    ready.sync_all().unwrap();
}
fn crash_command(rt:&Runtime,factory:&Factory,profile:Profile,committed:bool)->Command{
    let key=group_key(rt,factory,profile,if committed{"dc05-lost-receipt-group.bin"}else{"dc05-group.bin"});
    Command{intent:FreezeIntent{key,expected:Version::new(0).unwrap(),at:20},
        subject:id(0x61),id:id(if committed{0x63}else{0x62})}
}
#[test]
#[ignore="child only: disposable extended DB06 process recovery"]
fn ledger_db06_crash_child(){
    let root=PathBuf::from(std::env::var_os("VL_DC05_REAL_CRASH_ROOT").expect("fixture root"));
    let profile=match std::env::var("VL_DC05_REAL_CRASH_PROFILE").unwrap().as_str(){
        "A"=>Profile::Autonomous,"T"=>Profile::Teacher,_=>panic!("invalid profile")};
    let journal=match std::env::var("VL_DC05_REAL_CRASH_JOURNAL").unwrap().as_str(){
        "wal"=>Journal::Wal,"delete"=>Journal::Delete,_=>panic!("invalid journal")};
    let committed=match std::env::var("VL_DC05_REAL_CRASH_PHASE").unwrap().as_str(){
        "before"=>false,"after"=>true,_=>panic!("invalid phase")};
    let factory=crash_factory(root.clone(),profile,journal);
    let rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
    let c=crash_command(&rt,&factory,profile,committed);
    let store=SqliteSessionStore::new(&rt,profile).unwrap();
    let expected=ResultState::Applied(Version::new(1).unwrap());
    assert_eq!(observed(&store,c),Ok(ResultState::NotRecorded));
    if committed{
        let ticket=submit(&store,c,false).unwrap();
        assert_eq!(ticket.wait(WAIT),Observation::Finished(Outcome::Committed(expected)));
        // No domain reply reaches the parent; marker is synchronization only.
        signal_boundary(&root,"ledger-after-ready");
    }else{
        let ticket=transaction::submit(&rt,256,move|tx|{
            let decision=apply(tx,c,false)?;
            assert!(matches!(decision,Decision::Commit(v) if v==expected));
            // Both writes executed, but DC04 cannot commit while callback waits.
            signal_boundary(&root,"ledger-before-ready");
            loop{thread::sleep(Duration::from_secs(1))}
            #[allow(unreachable_code)]
            Ok(Decision::Commit(expected))
        }).unwrap();
        let _=ticket.wait(Duration::from_secs(120));
        panic!("parent did not terminate fixture child");
    }
    loop{thread::sleep(Duration::from_secs(1))}
}
fn crash_exercise(profile:Profile,journal:Journal,letter:u8,name:&str){
    let root=PathBuf::from(std::env::var_os("VL_DC05_CRASH_FIXTURES").expect("independent crash fixtures"))
        .join(format!("{}-{name}",char::from(letter)));
    let factory=extend_fixture(root,profile,journal);
    for committed in [false,true]{
        let phase=if committed{"after"}else{"before"};
        let marker=if committed{"ledger-after-ready"}else{"ledger-before-ready"};
        assert!(!factory.installation.root.join(marker).exists());
        let child=ProcessCommand::new(std::env::current_exe().unwrap())
            .args(["--exact","persistence_sqlite::command_ledger_db06::ledger_db06_crash_child","--ignored","--nocapture"])
            .env("VL_DC05_REAL_CRASH_ROOT",&factory.installation.root)
            .env("VL_DC05_REAL_CRASH_PROFILE",char::from(letter).to_string())
            .env("VL_DC05_REAL_CRASH_JOURNAL",name)
            .env("VL_DC05_REAL_CRASH_PHASE",phase)
            .stdout(Stdio::null()).stderr(Stdio::inherit()).spawn().unwrap();
        kill_after_marker(child,&factory.installation.root,marker);
        let mut rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
        {
            let store=SqliteSessionStore::new(&rt,profile).unwrap();
            let c=crash_command(&rt,&factory,profile,committed);
            let one=Version::new(1).unwrap();
            assert_eq!(observed(&store,c),Ok(if committed{ResultState::Applied(one)}else{ResultState::NotRecorded}));
            assert_eq!(store.reconcile_freeze(c.intent),Ok(if committed{FreezeEvidence::MatchingEffect}else{FreezeEvidence::NotObserved}));
            assert_eq!(count(&rt),if committed{1}else{0});
            let uncommitted=crash_command(&rt,&factory,profile,false);
            assert_eq!(observed(&store,uncommitted),Ok(ResultState::NotRecorded));
            assert_eq!(store.reconcile_freeze(uncommitted.intent),Ok(FreezeEvidence::NotObserved));
            // Observation only: no resubmission of either interrupted command.
        }
        assert!(rt.close(WAIT));
        let _owner=Owner::acquire(&factory.installation.root).unwrap();
        let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        check(&db);
        assert_eq!(Evidence::read(&db).unwrap(),factory.approved);
        // Windows locks the marker byte exclusively. Release the database and
        // owner after maintenance checks, before inspecting marker contents.
        drop(db);
        drop(_owner);
        assert_eq!(std::fs::read(factory.installation.root.join(".virtual-learn-owner.lock")).unwrap(),b"0");
    }
}
#[test] #[ignore="requires independent extended DB06 crash fixtures"] fn dc05_ledger_crash_real_a_wal(){crash_exercise(Profile::Autonomous,Journal::Wal,b'A',"wal")}
#[test] #[ignore="requires independent extended DB06 crash fixtures"] fn dc05_ledger_crash_real_a_delete(){crash_exercise(Profile::Autonomous,Journal::Delete,b'A',"delete")}
#[test] #[ignore="requires independent extended DB06 crash fixtures"] fn dc05_ledger_crash_real_t_wal(){crash_exercise(Profile::Teacher,Journal::Wal,b'T',"wal")}
#[test] #[ignore="requires independent extended DB06 crash fixtures"] fn dc05_ledger_crash_real_t_delete(){crash_exercise(Profile::Teacher,Journal::Delete,b'T',"delete")}
