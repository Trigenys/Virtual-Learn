//! Test-only recovery exercises. Do not expose a restore API or mutate a live DB.
use crate::{admission::{Factory,Journal,Role,tests::Fixture,Evidence,Installation},
    runtime::{Runtime,Owner,RuntimeError,tests::provision}};
use rusqlite::{Connection,OpenFlags};
use libsqlite3_sys as sys;
use std::{fs,path::{Path,PathBuf},process::{Child,Command,Stdio},time::{Duration,Instant},thread,io::Write};

const WAIT:Duration=Duration::from_secs(12);
fn runtime(factory:Factory)->Runtime{Runtime::new(factory,3,1024*1024,WAIT,1,WAIT).unwrap()}
fn read_count(rt:&Runtime)->i64 {rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get(0))).unwrap()}
pub(crate) fn check(db:&Connection) {
    assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
    assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
}
pub(crate) fn backup(source:&Connection,destination:&Connection)->Result<(),i32>{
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
            destination.pragma_update(None,"synchronous",journal.synchronous()).unwrap();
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
pub(crate) struct ChildGuard(pub(crate) Child);
impl Drop for ChildGuard{fn drop(&mut self){let _=self.0.kill();let _=self.0.wait();}}
/// Test-only process recovery synchronization; caller supplies disposable fixture root.
pub(crate) fn kill_after_marker(child:Child,root:&Path,marker:&str){
    let mut child=ChildGuard(child);
    let start=Instant::now();
    while fs::read(root.join(marker)).ok().as_deref()!=Some(b"1"){
        assert!(child.0.try_wait().unwrap().is_none(),"child exited before boundary");
        assert!(start.elapsed()<WAIT,"child readiness timeout");
        thread::sleep(Duration::from_millis(10));
    }
    assert!(matches!(Owner::acquire(root),Err(RuntimeError::Busy)));
    child.0.kill().unwrap();
    assert!(!child.0.wait().unwrap().success());
}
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
            kill_after_marker(child,&f.root,"ready");
            // Reopen for recovery under the stable marker; let SQLite recover its own journals.
            // A hot rollback journal may require RW access before readers.
            let mut rt=runtime(factory.clone());
            assert_eq!(read_count(&rt),if committed{2}else{1},"{mode}/{phase}");
            rt.submit(1,|db|db.execute("INSERT INTO items VALUES(3,X'03')",[])).unwrap().wait(WAIT).unwrap();
            assert!(rt.close(WAIT));
            {
                let _guard=Owner::acquire(&f.root).unwrap();
                let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();check(&db);
            }
            assert_eq!(fs::read(f.root.join(".virtual-learn-owner.lock")).unwrap(),b"0");
        }
    }
}

// Test-only VFS method injection on the private connection's specific file.
// No global VFS registration, no mutation of the shared native method table.
// The private replacement lives until SQLite closes that file.
mod io_fault {
    use super::*;
    use std::{ffi::c_void,ptr,sync::{Arc,atomic::{AtomicBool,Ordering}}};
    use crate::scheduler::WriteError;
    #[derive(Clone,Copy,PartialEq,Eq,Debug)]
    enum Fault { Write, Sync }
    #[repr(C)]
    struct Hook {
        methods:sys::sqlite3_io_methods,
        original:*const sys::sqlite3_io_methods,
        fault:Fault,
        fired:Arc<AtomicBool>,
    }
    unsafe extern "C" fn close(file:*mut sys::sqlite3_file)->i32{
        // SAFETY: installed only by install, methods is the first field.
        unsafe {
            let hook=Box::from_raw((*file).pMethods.cast_mut().cast::<Hook>());
            (*file).pMethods=hook.original;
            ((*hook.original).xClose.unwrap())(file)
        }
    }
    unsafe extern "C" fn write(file:*mut sys::sqlite3_file,buf:*const c_void,n:i32,offset:i64)->i32{
        unsafe {
            let hook=&*(*file).pMethods.cast::<Hook>();
            if hook.fault==Fault::Write && !hook.fired.swap(true,Ordering::AcqRel){
                return sys::SQLITE_IOERR_WRITE;
            }
            ((*hook.original).xWrite.unwrap())(file,buf,n,offset)
        }
    }
    unsafe extern "C" fn sync(file:*mut sys::sqlite3_file,flags:i32)->i32{
        unsafe {
            let hook=&*(*file).pMethods.cast::<Hook>();
            if hook.fault==Fault::Sync && !hook.fired.swap(true,Ordering::AcqRel){
                return sys::SQLITE_IOERR_FSYNC;
            }
            ((*hook.original).xSync.unwrap())(file,flags)
        }
    }
    fn install(db:&Connection,journal:Journal,fault:Fault,fired:Arc<AtomicBool>)->rusqlite::Result<()>{
        let opcode=match journal {Journal::Wal=>sys::SQLITE_FCNTL_JOURNAL_POINTER,Journal::Delete=>sys::SQLITE_FCNTL_FILE_POINTER};
        let mut file: *mut sys::sqlite3_file=ptr::null_mut();
        // SAFETY: only called on a fixture's owned connection on its writer thread.
        // The SQLite file is already open; the method table is replaced per file,
        // with original close restored before freeing our private copy.
        unsafe{
            let rc=sys::sqlite3_file_control(db.handle(),c"main".as_ptr(),opcode,(&mut file as *mut *mut sys::sqlite3_file).cast());
            if rc!=sys::SQLITE_OK||file.is_null(){return Err(rusqlite::Error::InvalidQuery)}
            let original=(*file).pMethods;
            if original.is_null() || (*original).xClose.is_none() || (*original).xWrite.is_none() || (*original).xSync.is_none(){
                return Err(rusqlite::Error::InvalidQuery)
            }
            let mut hook=Box::new(Hook{methods:ptr::read(original),original,fault,fired});
            hook.methods.xClose=Some(close);hook.methods.xWrite=Some(write);hook.methods.xSync=Some(sync);
            (*file).pMethods=Box::into_raw(hook).cast::<sys::sqlite3_io_methods>();
        }
        Ok(())
    }
    #[test]fn injected_write_and_sync_failures(){
        for journal in [Journal::Wal,Journal::Delete] {
            for fault in [Fault::Write,Fault::Sync] {
                let f=Fixture::new();let factory=f.factory(journal);provision(&f);
                let mut rt=runtime(factory.clone());
                rt.submit(1,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap().wait(WAIT).unwrap();
                let fired=Arc::new(AtomicBool::new(false));let observed=fired.clone();
                let result=rt.submit_estimated(1,128*1024,move|db|{
                    db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(2,zeroblob(8192)); INSERT INTO items VALUES(3,zeroblob(8192));")?;
                    install(db,journal,fault,observed)?;
                    db.execute_batch("COMMIT")
                }).unwrap().wait(WAIT);
                assert!(fired.load(Ordering::Acquire),"fault not reached: {journal:?}/{fault:?}: {result:?}");
                let expected=match fault {Fault::Write=>sys::SQLITE_IOERR_WRITE,Fault::Sync=>sys::SQLITE_IOERR_FSYNC};
                assert_eq!(result,Err(WriteError::NativeSql(expected)),"{journal:?}/{fault:?}");
                assert!(rt.close(WAIT));
                let mut rt=runtime(factory.clone());
                // Failed commit may be ambiguous. Never retry; verify all-or-none.
                let ids=rt.read(|db|{
                    let mut s=db.prepare("SELECT id FROM items ORDER BY id")?;
                    let rows=s.query_map([],|r|r.get::<_,i64>(0))?;
                    rows.collect::<rusqlite::Result<Vec<_>>>()
                }).unwrap();
                assert!(ids==vec![1]||ids==vec![1,2,3],"{journal:?}/{fault:?}: {ids:?}");
                rt.submit(1,|db|db.execute("INSERT INTO items VALUES(4,X'04')",[])).unwrap().wait(WAIT).unwrap();
                assert!(rt.close(WAIT));
                let _guard=Owner::acquire(&f.root).unwrap();
                let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
                check(&db);
            }
        }
    }
}

/// Dedicated mount only, verified by the CI wrapper. No arbitrary host volume is filled.
#[cfg(target_os="linux")]
#[test]
#[ignore="requires dedicated bounded tmpfs mount from qualification workflow"]
fn actual_enospc_on_bounded_volume(){
    use crate::{pressure::Policy,scheduler::WriteError};
    use std::{io::ErrorKind,fs::OpenOptions};
    let root=PathBuf::from(std::env::var_os("VL_DC03_ENOSPC_ROOT").expect("dedicated test mount"));
    assert!(root.is_absolute() && root.is_dir());
    let mount=Command::new("findmnt").args(["-n","-o","FSTYPE","--mountpoint"]).arg(&root).output().unwrap();
    assert!(mount.status.success() && String::from_utf8_lossy(&mount.stdout).trim()=="tmpfs");
    for (name,journal) in [("wal",Journal::Wal),("delete",Journal::Delete)]{
        let dir=root.join(name);fs::create_dir(&dir).unwrap();
        let f=Fixture{root:dir};
        let factory=f.factory(journal);provision(&f);
        let policy=Policy::new(1,1024*1024,Duration::from_secs(30)).unwrap();
        let mut rt=Runtime::with_policy(factory.clone(),2,1024,WAIT,1,WAIT,policy).unwrap();
        let available=rt.pressure().unwrap().available;
        assert!(available>8*1024*1024 && available<=32*1024*1024,"bounded volume expected: {available}");
        rt.submit(1,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap().wait(WAIT).unwrap();
        let filler=f.root.join("filler");
        let target=filler.clone();
        let result=rt.submit_estimated(1,1,move|db|{
            db.execute_batch("BEGIN IMMEDIATE")?;
            // Actual ENOSPC after both advisory checks and transaction start.
            let mut file=OpenOptions::new().create_new(true).write(true).open(target).unwrap();
            let block=[0xa5u8;65536];
            let mut total=0usize;
            loop {
                match file.write(&block){
                    Ok(n) if n>0=>{total+=n;assert!(total<=32*1024*1024)},
                    Err(e) if e.kind()==ErrorKind::Interrupted=>continue,
                    Err(e)=>{assert_eq!(e.raw_os_error(),Some(28));break},
                    _=>panic!("filler did not progress"),
                }
            }
            // Real OS shortage, not an injected SQLite return value.
            drop(file);
            db.execute_batch("INSERT INTO items VALUES(2,zeroblob(1048576)); COMMIT;")
        }).unwrap().wait(WAIT);
        assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==sys::SQLITE_FULL || code&255==sys::SQLITE_IOERR),"{journal:?}: {result:?}");
        fs::remove_file(filler).unwrap();
        assert_eq!(read_count(&rt),1);
        rt.submit(1,|db|db.execute("INSERT INTO items VALUES(3,X'03')",[])).unwrap().wait(WAIT).unwrap();
        assert!(rt.close(WAIT));
        let _guard=Owner::acquire(&f.root).unwrap();
        let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();check(&db);
        println!("actual kernel ENOSPC and SQLite recovery PASS: {journal:?}");
    }
}

// Isolated DC05 ledger qualification; reuse this test-only recovery harness.
#[path="command_ledger_poc.rs"]
mod command_ledger_poc;
