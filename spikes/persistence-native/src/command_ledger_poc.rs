//! Isolated test-only local-command ledger. Not a DB06 migration or product API.
//! Uses the qualified writer and transaction boundary, and DC03 recovery harness.
use super::{backup,check,child_factory,runtime,ChildGuard,WAIT};
use crate::{admission::{Factory,Journal,tests::Fixture},runtime::{Owner,RuntimeError,tests::provision},
    persistence_port::{Id,Version},transaction::{self,Decision,Observation,Outcome,TransactionTicket}};
use rusqlite::{Connection,Transaction,OptionalExtension,params};
use std::{fs,io::Write,path::{Path,PathBuf},process::{Command,Stdio},thread,time::{Duration,Instant}};

const SCHEMA:&str=r#"
CREATE TABLE poc_groups(
 scope BLOB NOT NULL CHECK(length(scope)=16 AND scope<>zeroblob(16)),
 subject BLOB NOT NULL CHECK(length(subject)=16 AND subject<>zeroblob(16)),
 group_id BLOB NOT NULL CHECK(length(group_id)=16 AND group_id<>zeroblob(16)),
 version INTEGER NOT NULL CHECK(version>=0),
 frozen_at INTEGER CHECK(frozen_at>=0),
 PRIMARY KEY(scope,subject,group_id)
) STRICT;
CREATE TABLE poc_command_results(
 scope BLOB NOT NULL, subject BLOB NOT NULL,
 command_id BLOB NOT NULL CHECK(length(command_id)=16 AND command_id<>zeroblob(16)),
 group_id BLOB NOT NULL,
 op INTEGER NOT NULL CHECK(op=1), -- freeze v1 only
 expected INTEGER NOT NULL CHECK(expected>=0 AND expected<9223372036854775807),
 requested_at INTEGER NOT NULL CHECK(requested_at>=0),
 outcome INTEGER NOT NULL CHECK(outcome IN(0,1)),
 resulting_version INTEGER,
 CHECK((outcome=0 AND resulting_version IS NULL) OR
       (outcome=1 AND resulting_version IS NOT NULL AND resulting_version=expected+1)),
 PRIMARY KEY(scope,subject,command_id),
 FOREIGN KEY(scope,subject,group_id) REFERENCES poc_groups(scope,subject,group_id)
) STRICT;
CREATE TRIGGER poc_result_no_update BEFORE UPDATE ON poc_command_results
 BEGIN SELECT RAISE(ABORT,'immutable command result'); END;
CREATE TRIGGER poc_result_no_delete BEFORE DELETE ON poc_command_results
 BEGIN SELECT RAISE(ABORT,'retain command result'); END;
CREATE TRIGGER poc_group_frozen BEFORE UPDATE ON poc_groups WHEN OLD.frozen_at IS NOT NULL
 BEGIN SELECT RAISE(ABORT,'frozen group'); END;
"#;

// These are synthetic trusted fixture context fields, not external authorization.
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
struct Context{scope:Id,subject:Id}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
struct FreezeCommand{ctx:Context,id:Id,group:Id,expected:Version,at:i64}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum DurableResult{Applied(Version),Conflict}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum Lookup{Recorded(DurableResult),NotRecorded,PayloadMismatch}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
enum Reply{Recorded(DurableResult),PayloadMismatch,NotVisible}
#[derive(Clone,Copy)]
enum Fault{None,BeforeCommit,PauseBeforeCommit}

fn id(n:u8)->Id{Id::new([n;16]).unwrap()}
fn cmd(n:u8)->FreezeCommand{
    FreezeCommand{ctx:Context{scope:id(1),subject:id(2)},id:id(n),group:id(3),
        expected:Version::new(0).unwrap(),at:20}
}
fn lookup(db:&Connection,c:FreezeCommand)->rusqlite::Result<Lookup>{
    let row=db.query_row("SELECT group_id,op,expected,requested_at,outcome,resulting_version FROM poc_command_results WHERE scope=?1 AND subject=?2 AND command_id=?3",
        params![&c.ctx.scope.bytes()[..],&c.ctx.subject.bytes()[..],&c.id.bytes()[..]],
        |r|Ok((r.get::<_,Vec<u8>>(0)?,r.get::<_,i64>(1)?,r.get::<_,i64>(2)?,r.get::<_,i64>(3)?,r.get::<_,i64>(4)?,r.get::<_,Option<i64>>(5)?))).optional()?;
    let Some((group,op,expected,at,outcome,version))=row else{return Ok(Lookup::NotRecorded)};
    // Exact equality of bounded canonical typed fields; no digest dependency.
    if group.as_slice()!=&c.group.bytes()[..]||op!=1||expected!=c.expected.value()||at!=c.at{
        return Ok(Lookup::PayloadMismatch)
    }
    let result=match (outcome,version){
        (0,None)=>DurableResult::Conflict,
        (1,Some(v)) if c.expected.next().is_some_and(|next|next.value()==v)=>DurableResult::Applied(Version::new(v).ok_or(rusqlite::Error::InvalidQuery)?),
        _=>return Err(rusqlite::Error::InvalidQuery),
    };
    Ok(Lookup::Recorded(result))
}
fn ready(root:&Path){
    let mut f=fs::OpenOptions::new().create_new(true).write(true).open(root.join("ledger-ready")).unwrap();
    f.write_all(b"1").unwrap();f.sync_all().unwrap();
}
fn execute(tx:&Transaction<'_>,c:FreezeCommand,fault:Fault,root:&Path)->rusqlite::Result<Decision<Reply>>{
    let next=c.expected.next().ok_or(rusqlite::Error::InvalidQuery)?;
    if c.at<0{return Err(rusqlite::Error::InvalidQuery)}
    match lookup(tx,c)?{
        Lookup::Recorded(result)=>return Ok(Decision::Commit(Reply::Recorded(result))),
        Lookup::PayloadMismatch=>return Ok(Decision::Commit(Reply::PayloadMismatch)),
        Lookup::NotRecorded=>{}
    }
    let exists=tx.query_row("SELECT 1 FROM poc_groups WHERE scope=?1 AND subject=?2 AND group_id=?3",
        params![&c.ctx.scope.bytes()[..],&c.ctx.subject.bytes()[..],&c.group.bytes()[..]],|r|r.get::<_,i64>(0)).optional()?;
    if exists.is_none(){return Ok(Decision::Commit(Reply::NotVisible))}
    let affected=tx.execute("UPDATE poc_groups SET version=?4,frozen_at=?5 WHERE scope=?1 AND subject=?2 AND group_id=?3 AND version=?6 AND frozen_at IS NULL",
        params![&c.ctx.scope.bytes()[..],&c.ctx.subject.bytes()[..],&c.group.bytes()[..],next.value(),c.at,c.expected.value()])?;
    let (result,code,version)=match affected{
        0=>(DurableResult::Conflict,0,None),
        1=>(DurableResult::Applied(next),1,Some(next.value())),
        _=>return Err(rusqlite::Error::InvalidQuery),
    };
    tx.execute("INSERT INTO poc_command_results(scope,subject,command_id,group_id,op,expected,requested_at,outcome,resulting_version) VALUES(?1,?2,?3,?4,1,?5,?6,?7,?8)",
        params![&c.ctx.scope.bytes()[..],&c.ctx.subject.bytes()[..],&c.id.bytes()[..],&c.group.bytes()[..],c.expected.value(),c.at,code,version])?;
    match fault{
        Fault::BeforeCommit=>return Err(rusqlite::Error::InvalidQuery),
        Fault::PauseBeforeCommit=>{
            ready(root);
            loop{thread::sleep(Duration::from_secs(1))}
        }
        Fault::None=>{}
    }
    Ok(Decision::Commit(Reply::Recorded(result)))
}
fn submit(rt:&crate::runtime::Runtime,c:FreezeCommand,fault:Fault,root:PathBuf)->TransactionTicket<Reply>{
    transaction::submit(rt,256,move|tx|execute(tx,c,fault,&root)).unwrap()
}
fn fixture(f:&Fixture,journal:Journal)->Factory{
    let mut factory=f.factory(journal);
    // Explicit isolated provisioning before admission; never mutate production schema.
    let db=Connection::open(f.root.join("db.sqlite")).unwrap();
    db.execute_batch("PRAGMA foreign_keys=ON; PRAGMA recursive_triggers=ON;").unwrap();
    db.execute_batch(SCHEMA).unwrap();
    let c=cmd(4);
    db.execute("INSERT INTO poc_groups VALUES(?1,?2,?3,0,NULL)",
        params![&c.ctx.scope.bytes()[..],&c.ctx.subject.bytes()[..],&c.group.bytes()[..]]).unwrap();
    factory.approved=crate::admission::Evidence::read(&db).unwrap();
    let reference=Connection::open(f.root.join("reference.sqlite")).unwrap();
    backup(&db,&reference).unwrap();check(&reference);
    drop(reference);drop(db);provision(f);
    factory
}
fn state(rt:&crate::runtime::Runtime)->(i64,Option<i64>,i64){
    rt.read(|db|db.query_row("SELECT version,frozen_at,(SELECT count(*) FROM poc_command_results) FROM poc_groups",[],
        |r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))).unwrap()
}
fn result(rt:&crate::runtime::Runtime,c:FreezeCommand)->Lookup{rt.read(|db|lookup(db,c)).unwrap()}
fn applied()->DurableResult{DurableResult::Applied(Version::new(1).unwrap())}
fn exercise(journal:Journal){
    let f=Fixture::new();let factory=fixture(&f,journal);let mut rt=runtime(factory.clone());
    let c=cmd(4);
    assert_eq!(result(&rt,c),Lookup::NotRecorded);
    assert!(matches!(submit(&rt,c,Fault::BeforeCommit,f.root.clone()).wait(WAIT),
        Observation::Finished(Outcome::RolledBack{..})));
    assert_eq!(state(&rt),(0,None,0));assert_eq!(result(&rt,c),Lookup::NotRecorded);
    let first=submit(&rt,c,Fault::None,f.root.clone());
    let duplicate=submit(&rt,c,Fault::None,f.root.clone());
    let competing=submit(&rt,cmd(5),Fault::None,f.root.clone());
    assert_eq!(first.wait(WAIT),Observation::Finished(Outcome::Committed(Reply::Recorded(applied()))));
    assert_eq!(duplicate.wait(WAIT),Observation::Finished(Outcome::Committed(Reply::Recorded(applied()))));
    assert_eq!(competing.wait(WAIT),Observation::Finished(Outcome::Committed(Reply::Recorded(DurableResult::Conflict))));
    assert_eq!(state(&rt),(1,Some(20),2));
    assert_eq!(result(&rt,cmd(5)),Lookup::Recorded(DurableResult::Conflict));
    let changed=FreezeCommand{at:21,..c};
    assert_eq!(result(&rt,changed),Lookup::PayloadMismatch);
    assert_eq!(submit(&rt,changed,Fault::None,f.root.clone()).wait(WAIT),
        Observation::Finished(Outcome::Committed(Reply::PayloadMismatch)));
    for ctx in [Context{scope:id(7),..c.ctx},Context{subject:id(8),..c.ctx}]{
        let outside=FreezeCommand{ctx,..c};
        assert_eq!(result(&rt,outside),Lookup::NotRecorded);
        assert_eq!(submit(&rt,outside,Fault::None,f.root.clone()).wait(WAIT),
            Observation::Finished(Outcome::Committed(Reply::NotVisible)));
    }
    // Existing guard triggers must also refuse replacement, not merely UPDATE.
    for sql in ["UPDATE poc_command_results SET requested_at=21","DELETE FROM poc_command_results",
        "INSERT OR REPLACE INTO poc_command_results SELECT * FROM poc_command_results"]{
        assert!(rt.submit(1,move|db|db.execute(sql,[])).unwrap().wait(WAIT).is_err());
    }
    assert_eq!(state(&rt),(1,Some(20),2));assert!(rt.close(WAIT));
    let mut reopened=runtime(factory);
    assert_eq!(result(&reopened,c),Lookup::Recorded(applied()));
    assert_eq!(result(&reopened,cmd(5)),Lookup::Recorded(DurableResult::Conflict));
    assert_eq!(state(&reopened),(1,Some(20),2));assert!(reopened.close(WAIT));
}
#[test]fn dc05_ledger_wal(){exercise(Journal::Wal)}
#[test]fn dc05_ledger_delete(){exercise(Journal::Delete)}

#[test]
#[ignore="child only: invoked by isolated ledger process-kill recovery"]
fn ledger_crash_child(){
    let root=PathBuf::from(std::env::var_os("VL_DC05_LEDGER_ROOT").expect("fixture root"));
    let journal=match std::env::var("VL_DC05_LEDGER_JOURNAL").unwrap().as_str(){
        "wal"=>Journal::Wal,"delete"=>Journal::Delete,_=>panic!("invalid journal")};
    let committed=std::env::var("VL_DC05_LEDGER_PHASE").unwrap()=="committed";
    let rt=runtime(child_factory(&root,journal));
    let ticket=submit(&rt,cmd(4),if committed{Fault::None}else{Fault::PauseBeforeCommit},root.clone());
    if committed {
        assert_eq!(ticket.wait(WAIT),Observation::Finished(Outcome::Committed(Reply::Recorded(applied()))));
        // No result delivered to the parent; only a test synchronization marker.
        ready(&root);
    }
    loop{thread::sleep(Duration::from_secs(1))}
}
fn crash(journal:Journal,mode:&str){
    for (committed,phase) in [(false,"uncommitted"),(true,"committed")]{
        let f=Fixture::new();let factory=fixture(&f,journal);
        let child=Command::new(std::env::current_exe().unwrap())
            .args(["--exact","recovery_tests::command_ledger_poc::ledger_crash_child","--ignored","--nocapture"])
            .env("VL_DC05_LEDGER_ROOT",&f.root).env("VL_DC05_LEDGER_JOURNAL",mode)
            .env("VL_DC05_LEDGER_PHASE",phase).stdout(Stdio::null()).stderr(Stdio::inherit()).spawn().unwrap();
        let mut child=ChildGuard(child);
        let start=Instant::now();
        while fs::read(f.root.join("ledger-ready")).ok().as_deref()!=Some(b"1"){
            assert!(child.0.try_wait().unwrap().is_none(),"child exited before boundary");
            assert!(start.elapsed()<WAIT,"child readiness timeout");
            thread::sleep(Duration::from_millis(10));
        }
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Busy)));
        child.0.kill().unwrap();assert!(!child.0.wait().unwrap().success());
        let mut rt=runtime(factory.clone());
        assert_eq!(state(&rt),if committed{(1,Some(20),1)}else{(0,None,0)});
        assert_eq!(result(&rt,cmd(4)),if committed{Lookup::Recorded(applied())}else{Lookup::NotRecorded});
        // Only observe after interruption; do not automatically resubmit.
        assert!(rt.close(WAIT));
        let _owner=Owner::acquire(&f.root).unwrap();
        let db=Connection::open_with_flags(factory.installation.path().unwrap(),rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        check(&db);
    }
}
#[test]fn dc05_ledger_crash_wal(){crash(Journal::Wal,"wal")}
#[test]fn dc05_ledger_crash_delete(){crash(Journal::Delete,"delete")}
