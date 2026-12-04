//! Guest-only qualification, invoked by the isolated QEMU lab, never normal CI.
use crate::{admission::{Factory,Installation,Journal,Role,Evidence,tests::Fixture},
    runtime::{Runtime,Owner,tests::provision}};
use rusqlite::{Connection,OpenFlags};
use std::{fs,io::Write,path::PathBuf,time::Duration,thread};
const WAIT:Duration=Duration::from_secs(60);
fn settings()->(PathBuf,Journal){
    let root=PathBuf::from(std::env::var_os("VL_VM_ROOT").expect("lab root"));
    assert_eq!(root,PathBuf::from("/work"));
    assert_eq!(std::env::var("VL_VM_LAB").as_deref(),Ok("1"));
    unsafe extern "C" {fn geteuid()->u32;fn getuid()->u32;}
    assert_eq!(unsafe{geteuid()},1000);
    assert_eq!(unsafe{getuid()},1000);
    let journal=match std::env::var("VL_VM_JOURNAL").unwrap().as_str(){
        "wal"=>Journal::Wal,"delete"=>Journal::Delete,_=>panic!("invalid journal")
    };
    (root,journal)
}
fn committed()->bool{
    match std::env::var("VL_VM_BOUNDARY").unwrap().as_str(){
        "before"=>false,"after"=>true,_=>panic!("invalid boundary")
    }
}
fn runtime(factory:Factory)->Runtime{Runtime::new(factory,3,1024*1024,WAIT,1,WAIT).unwrap()}
#[test]
#[ignore="QEMU guest only: seed and host kill"]
fn seed(){
    let(root,journal)=settings();
    let f=Fixture{root:root.join("install")};
    let reference=Fixture{root:root.join("reference")};
    fs::create_dir(&f.root).unwrap();fs::create_dir(&reference.root).unwrap();
    let mut factory=f.factory(journal);
    let known=reference.factory(journal);
    factory.approved=known.approved.clone();
    provision(&f);
    let rt=runtime(factory);
    let ticket=rt.submit(1,|db|db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(1,X'01'); COMMIT;")).unwrap();
    ticket.wait(WAIT).unwrap();
    // Persist initial directory and reference; subsequent uncommitted write is
    // deliberately not followed by a guest sync or a clean shutdown.
    unsafe extern "C"{fn sync();}
    unsafe{sync();}
    let after=committed();
    let required_sync=journal.synchronous();
    let ticket=rt.submit_estimated(1,128*1024,move|db|{
        let actual:i64=db.pragma_query_value(None,"synchronous",|r|r.get(0))?;
        assert_eq!(actual,required_sync);
        println!("VL_VM_SYNC_MODE {actual}");
        db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(2,zeroblob(65536));")?;
        // Force eligible dirty pages out of the SQLite cache before the crash.
        let rc=unsafe{libsqlite3_sys::sqlite3_db_cacheflush(db.handle())};
        if rc!=libsqlite3_sys::SQLITE_OK{return Err(rusqlite::Error::SqliteFailure(libsqlite3_sys::Error::new(rc),None))}
        if after{db.execute_batch("COMMIT")?;}
        assert_eq!(db.is_autocommit(),after);
        println!("VL_VM_BOUNDARY_READY");
        std::io::stdout().flush().unwrap();
        loop{thread::sleep(Duration::from_secs(1));}
        #[allow(unreachable_code)] Ok(())
    }).unwrap();
    let _=ticket.wait(Duration::from_secs(120));
    panic!("host did not stop QEMU");
}
#[test]
#[ignore="QEMU guest only: recover same disk after host kill"]
fn recover(){
    let(root,journal)=settings();
    let reference=Connection::open_with_flags(root.join("reference/db.sqlite"),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    let approved=Evidence::read(&reference).unwrap();drop(reference);
    let factory=Factory{installation:Installation{root:root.join("install"),relative:"db.sqlite".into(),application_id:123,version:1,journal},approved};
    let mut rt=runtime(factory.clone());
    let ids=rt.read(|db|{
        let mut stmt=db.prepare("SELECT id FROM items ORDER BY id")?;
        let rows=stmt.query_map([],|r|r.get::<_,i64>(0))?;
        rows.collect::<rusqlite::Result<Vec<_>>>()
    }).unwrap();
    let expected=if committed(){vec![1,2]}else{vec![1]};
    assert_eq!(ids,expected);
    rt.submit(1,|db|db.execute("INSERT INTO items VALUES(3,X'03')",[])).unwrap().wait(WAIT).unwrap();
    assert!(rt.close(WAIT));
    let _guard=Owner::acquire(&factory.installation.root).unwrap();
    let db=factory.open(Role::Reader).unwrap();
    // Read-only authorizer excludes these diagnostic PRAGMAs; open a separate
    // diagnostic connection under exclusive ownership after dropping the lease.
    drop(db);
    let raw=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    assert_eq!(raw.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
    assert!(raw.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
    assert_eq!(raw.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0)).unwrap(),if committed(){3}else{2});
    println!("VL_VM_RECOVERY_OK");
}

/// Dedicated 32 MiB ext4 guest disk, never host storage. Actual allocation
/// failures from guest kernel, after the runtime's advisory admission checks.
#[test]
#[ignore="QEMU guest only: actual ext4 ENOSPC"]
fn enospc(){
    use crate::scheduler::WriteError;
    use std::{os::fd::AsRawFd,fs::OpenOptions};
    let(root,journal)=settings();
    let f=Fixture{root:root.join("install")};
    let reference=Fixture{root:root.join("reference")};
    fs::create_dir(&f.root).unwrap();fs::create_dir(&reference.root).unwrap();
    let mut factory=f.factory(journal);
    factory.approved=reference.factory(journal).approved;
    provision(&f);
    let mut rt=runtime(factory.clone());
    let available=rt.pressure().unwrap().available;
    assert!(available>20*1024*1024 && available<=32*1024*1024,"unexpected disk capacity {available}");
    rt.submit(1,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap().wait(WAIT).unwrap();
    let filler=f.root.join("filler");
    let target=filler.clone();
    let result=rt.submit_estimated(1,1024*1024,move|db|{
        db.execute_batch("BEGIN IMMEDIATE")?;
        assert!(!db.is_autocommit());
        let file=OpenOptions::new().create_new(true).write(true).open(target).unwrap();
        // Allocate real ext4 extents, not a sparse set_len or a simulated return.
        // POSIX returns errno directly. Qualified Linux x86_64 GNU guest only.
        unsafe extern "C"{fn posix_fallocate(fd:i32,offset:i64,len:i64)->i32;}
        let mut offset=0i64;
        for chunk in [1024*1024i64,4096]{
            loop{
                assert!(offset+chunk<=33*1024*1024,"unexpected allocation beyond bounded disk");
                let rc=unsafe{posix_fallocate(file.as_raw_fd(),offset,chunk)};
                if rc==28{break}
                assert_eq!(rc,0,"unexpected allocation failure");
                offset+=chunk;
            }
        }
        file.sync_all().unwrap();drop(file);
        println!("VL_VM_KERNEL_ENOSPC allocated={offset}");
        // No cache shortcut: a large blob must allocate more pages at commit.
        db.execute_batch("INSERT INTO items VALUES(2,zeroblob(2097152)); COMMIT;")
    }).unwrap().wait(WAIT);
    println!("VL_VM_SQLITE_OUTCOME {result:?}");
    assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==libsqlite3_sys::SQLITE_FULL || code&255==libsqlite3_sys::SQLITE_IOERR),"{result:?}");
    fs::remove_file(filler).unwrap();
    assert!(rt.close(WAIT));
    let mut rt=runtime(factory.clone());
    assert_eq!(rt.read(|db|db.query_row("SELECT group_concat(id) FROM items",[],|r|r.get::<_,String>(0))),Ok("1".into()));
    rt.submit(1,|db|db.execute("INSERT INTO items VALUES(3,X'03')",[])).unwrap().wait(WAIT).unwrap();
    assert!(rt.close(WAIT));
    let _guard=Owner::acquire(&factory.installation.root).unwrap();
    let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
    assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
    assert_eq!(db.query_row("SELECT group_concat(id) FROM items",[],|r|r.get::<_,String>(0)).unwrap(),"1,3");
    println!("VL_VM_RECOVERY_OK");
}

/// Test-only physical block-layer failure inside the disposable guest.
/// A privileged lab controller changes the device mapping only after BEGIN.
#[test]
#[ignore="QEMU guest only: block error during transaction"]
fn eio(){
    use crate::scheduler::WriteError;
    let(root,journal)=settings();
    let f=Fixture{root:root.join("install")};
    let reference=Fixture{root:root.join("reference")};
    fs::create_dir(&f.root).unwrap();fs::create_dir(&reference.root).unwrap();
    let mut factory=f.factory(journal);
    factory.approved=reference.factory(journal).approved;
    provision(&f);
    let rt=runtime(factory);
    rt.submit(1,|db|db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(1,X'01'); COMMIT;")).unwrap().wait(WAIT).unwrap();
    unsafe extern "C"{fn sync();}
    unsafe{sync();}
    let result=rt.submit_estimated(1,2*1024*1024,|db|{
        db.execute_batch("BEGIN IMMEDIATE")?;
        assert!(!db.is_autocommit());
        fs::write("/tmp/vl-eio-request",b"1").unwrap();
        let start=std::time::Instant::now();
        while fs::read("/tmp/vl-eio-armed").ok().as_deref()!=Some(b"1"){
            assert!(start.elapsed()<Duration::from_secs(30),"block controller did not arm");
            thread::sleep(Duration::from_millis(20));
        }
        db.execute_batch("INSERT INTO items VALUES(2,zeroblob(1048576)); COMMIT;")
    }).unwrap().wait(WAIT);
    println!("VL_VM_BLOCK_SQLITE_OUTCOME {result:?}");
    assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==libsqlite3_sys::SQLITE_IOERR),"{result:?}");
    fs::write("/tmp/vl-eio-observed",b"1").unwrap();
    // Controller emits final marker after inspecting kernel evidence; host kills
    // this guest before clean shutdown or any further write to the failed disk.
    loop{thread::sleep(Duration::from_secs(1));}
}
