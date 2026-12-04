//! Test-only recovery exercises. Do not expose a restore API or mutate a live DB.
use crate::{admission::{Factory,Journal,Role,tests::Fixture,Evidence,Installation},
    runtime::{Runtime,Owner,RuntimeError,tests::provision}};
use rusqlite::{Connection,OpenFlags};
use libsqlite3_sys as sys;
use std::{fs,path::{Path,PathBuf},process::{Child,Command,Stdio},time::{Duration,Instant},thread,io::Write};

const WAIT:Duration=Duration::from_secs(12);
fn runtime(factory:Factory)->Runtime{Runtime::new(factory,3,1024*1024,WAIT,1,WAIT).unwrap()}
fn read_count(rt:&Runtime)->i64 {rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get(0))).unwrap()}
fn check(db:&Connection) {
    assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
    assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
}
fn backup(source:&Connection,destination:&Connection)->Result<(),i32>{
    // SAFETY: two distinct locally owned connections, no concurrent accesses.
    // The destination is exclusively borrowed by this operation. Finish exactly once.
    unsafe{
        let b=sys::sqlite3_backup_init(destination.handle(),c"main".as_ptr(),source.handle(),c"main".as_ptr());
        if b.is_null(){return Err(sys::sqlite3_extended_errcode(destination.handle()))}
        let step=sys::sqlite3_backup_step(b,-1);
        let finish=sys::sqlite3_backup_finish(b);
        if step!=sys::SQLITE_DONE{return Err(step)}
        if finish!=sys::SQLITE_OK{return Err(finish)}
        Ok(())
    }
}
#[test]
fn guarded_restore_on_both_journals(){
    for journal in [Journal::Wal,Journal::Delete] {
        let f=Fixture::new();let factory=f.factory(journal);provision(&f);
        let mut rt=runtime(factory.clone());
        rt.submit(1,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap().wait(WAIT).unwrap();
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Busy)));
        assert!(rt.close(WAIT));
        let snapshot=f.root.join("snapshot.sqlite");
        {
            let _guard=Owner::acquire(&f.root).unwrap();
            let source=factory.open(Role::Writer).unwrap();
            let destination=Connection::open(&snapshot).unwrap();
            backup(&source,&destination).unwrap();check(&destination);
            assert_eq!(Evidence::read(&destination).unwrap(),factory.approved);
        }
        let mut rt=runtime(factory.clone());
        rt.submit(1,|db|db.execute("INSERT INTO items VALUES(2,X'02')",[])).unwrap().wait(WAIT).unwrap();
        assert_eq!(read_count(&rt),2);
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Busy)));
        assert!(rt.close(WAIT));
        {
            let _guard=Owner::acquire(&f.root).unwrap();
            let source=Connection::open_with_flags(&snapshot,OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
            check(&source);assert_eq!(Evidence::read(&source).unwrap(),factory.approved);
            // Use raw destination only inside exclusive maintenance, not runtime SQL.
            let destination=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
            destination.pragma_update(None,"synchronous",2).unwrap();
            backup(&source,&destination).unwrap();check(&destination);
            let mode:String=destination.pragma_query_value(None,"journal_mode",|r|r.get(0)).unwrap();
            assert_eq!(mode,match journal{Journal::Wal=>"wal",Journal::Delete=>"delete"});
            assert!(matches!(Runtime::new(factory.clone(),2,1024,WAIT,1,WAIT),Err(RuntimeError::Busy)));
        }
        let mut rt=runtime(factory.clone());
        assert_eq!(read_count(&rt),1);assert!(rt.close(WAIT));
        assert_eq!(fs::read(f.root.join(".virtual-learn-owner.lock")).unwrap(),b"0");
    }
}
struct ChildGuard(Child);
impl Drop for ChildGuard{fn drop(&mut self){let _=self.0.kill();let _=self.0.wait();}}
fn child_factory(root:&Path,journal:Journal)->Factory{
    let reference=Connection::open_with_flags(root.join("reference.sqlite"),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    let approved=Evidence::read(&reference).unwrap();drop(reference);
    Factory{installation:Installation{root:root.to_path_buf(),relative:"db.sqlite".into(),application_id:123,version:1,journal},approved}
}
#[test]
#[ignore="child only: invoked by process_kill_recovery"]
fn crash_child(){
    let root=PathBuf::from(std::env::var_os("VL_DC03_CRASH_ROOT").expect("fixture root"));
    let journal=match std::env::var("VL_DC03_CRASH_JOURNAL").unwrap().as_str(){"wal"=>Journal::Wal,"delete"=>Journal::Delete,_=>panic!("invalid journal")};
    let committed=std::env::var("VL_DC03_CRASH_PHASE").unwrap()=="committed";
    let rt=runtime(child_factory(&root,journal));
    let ticket=rt.submit_estimated(1,128*1024,move|db|{
        db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(2,zeroblob(65536));")?;
        if committed {db.execute_batch("COMMIT")?;}
        // Publish a marker only after the actual SQLite boundary. Keep connection alive.
        let mut ready=fs::OpenOptions::new().create_new(true).write(true).open(root.join("ready")).unwrap();
        ready.write_all(b"1").unwrap();ready.sync_all().unwrap();drop(ready);
        loop{thread::sleep(Duration::from_secs(1));}
        #[allow(unreachable_code)] Ok(())
    }).unwrap();
    // Parent forcibly terminates this process; never exit normally before signal.
    let _=ticket.wait(Duration::from_secs(120));
    panic!("parent did not terminate fixture child");
}
#[test]
fn process_kill_recovery(){
    for (journal,mode) in [(Journal::Wal,"wal"),(Journal::Delete,"delete")]{
        for (committed,phase) in [(false,"uncommitted"),(true,"committed")]{
            let f=Fixture::new();let factory=f.factory(journal);provision(&f);
            {
                let db=factory.open(Role::Writer).unwrap();
                db.execute("INSERT INTO items VALUES(1,X'01')",[]).unwrap();
                let reference=Connection::open(f.root.join("reference.sqlite")).unwrap();
                backup(&db,&reference).unwrap();
            }
            let child=Command::new(std::env::current_exe().unwrap())
                .args(["--exact","recovery_tests::crash_child","--ignored","--nocapture"])
                .env("VL_DC03_CRASH_ROOT",&f.root).env("VL_DC03_CRASH_JOURNAL",mode)
                .env("VL_DC03_CRASH_PHASE",phase).stdout(Stdio::null()).stderr(Stdio::inherit()).spawn().unwrap();
            let mut child=ChildGuard(child);
            let start=Instant::now();
            while fs::read(f.root.join("ready")).ok().as_deref()!=Some(b"1"){
                assert!(child.0.try_wait().unwrap().is_none(),"child exited before boundary");
                assert!(start.elapsed()<WAIT,"child readiness timeout");
                thread::sleep(Duration::from_millis(10));
            }
            assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Busy)));
            child.0.kill().unwrap();assert!(!child.0.wait().unwrap().success());
            // Reopen for recovery under the stable marker; let SQLite recover its own journals.
            // A hot rollback journal may require RW access before readers.
            {
                let _guard=Owner::acquire(&f.root).unwrap();
                let db=factory.open(Role::Writer).unwrap();drop(db);
                let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();check(&db);
            }
            let mut rt=runtime(factory);
            assert_eq!(read_count(&rt),if committed{2}else{1},"{mode}/{phase}");
            rt.submit(1,|db|db.execute("INSERT INTO items VALUES(3,X'03')",[])).unwrap().wait(WAIT).unwrap();
            assert!(rt.close(WAIT));
            assert_eq!(fs::read(f.root.join(".virtual-learn-owner.lock")).unwrap(),b"0");
        }
    }
}
