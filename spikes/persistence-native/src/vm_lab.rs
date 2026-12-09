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
    let f=std::mem::ManuallyDrop::new(Fixture{root:root.join("install")});
    let reference=std::mem::ManuallyDrop::new(Fixture{root:root.join("reference")});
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
            assert!(start.elapsed()<Duration::from_secs(45),"block controller did not arm");
            thread::sleep(Duration::from_millis(20));
        }
        db.execute_batch("INSERT INTO items VALUES(2,zeroblob(1048576)); COMMIT;")
    }).unwrap().wait(WAIT);
    println!("VL_VM_BLOCK_SQLITE_OUTCOME {result:?}");
    assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==libsqlite3_sys::SQLITE_IOERR || code&255==libsqlite3_sys::SQLITE_READONLY),"{result:?}");
    // READONLY is a legitimate refusal after ext4 remounts on a block error;
    // controller independently requires kernel evidence before host kill.
    fs::write("/tmp/vl-eio-observed",b"1").unwrap();
    // Controller emits final marker after inspecting kernel evidence; host kills
    // this guest before clean shutdown or any further write to the failed disk.
    loop{thread::sleep(Duration::from_secs(1));}
}

/// Test-only corruption/restore on closed synthetic databases. Never repairs
/// a live installation or guesses missing data.
#[test]
#[ignore="QEMU guest only: closed database corruption and explicit restore"]
fn corruption(){
    use std::{io::{Seek,SeekFrom},fs::{File,OpenOptions}};
    let(root,journal)=settings();
    for kind in ["header","payload"]{
        let f=Fixture{root:root.join(format!("install-{kind}"))};
        let reference=Fixture{root:root.join(format!("reference-{kind}"))};
        fs::create_dir(&f.root).unwrap();fs::create_dir(&reference.root).unwrap();
        let mut factory=f.factory(journal);
        factory.approved=reference.factory(journal).approved;
        provision(&f);
        let mut rt=runtime(factory.clone());
        let payload=b"vl-lab-expected-payload-4b280c5f";
        rt.submit(64,move|db|db.execute("INSERT INTO items VALUES(1,?1)",[&payload[..]])).unwrap().wait(WAIT).unwrap();
        assert!(rt.close(WAIT));
        let path=factory.installation.path().unwrap();
        let snapshot=reference.root.join("snapshot.sqlite");
        let quarantine=f.root.join("quarantined.sqlite");
        let candidate=f.root.join("restore.sqlite");
        {
            let _guard=Owner::acquire(&f.root).unwrap();
            // Last connection closed; a clean, self-contained file is required.
            assert!(!f.root.join("db.sqlite-wal").exists());
            assert!(!f.root.join("db.sqlite-journal").exists());
            fs::copy(&path,&snapshot).unwrap();
            File::open(&snapshot).unwrap().sync_all().unwrap();
            let clean=fs::read(&snapshot).unwrap();
            let offset=if kind=="header"{0}else{
                let matches:Vec<_>=clean.windows(payload.len()).enumerate()
                    .filter_map(|(i,b)|(b==payload).then_some(i)).collect();
                assert_eq!(matches.len(),1);matches[0]
            };
            let mut file=OpenOptions::new().write(true).open(&path).unwrap();
            file.seek(SeekFrom::Start(offset as u64)).unwrap();
            file.write_all(&[clean[offset]^0xff]).unwrap();
            file.sync_all().unwrap();drop(file);
            assert_ne!(fs::read(&path).unwrap(),clean);
            println!("VL_VM_CORRUPTION_INJECTED {kind}");
        }
        let corrupt=fs::read(&path).unwrap();
        if kind=="header"{
            // Structural damage must fail admission, not silently create a new DB.
            assert!(Runtime::new(factory.clone(),3,1024*1024,WAIT,1,WAIT).is_err());
            assert_eq!(fs::read(&path).unwrap(),corrupt);
        }else{
            // SQLite integrity_check alone does not detect arbitrary changed BLOBs.
            // Compare against a separately retained known value; no general
            // application-level checksum mechanism is claimed by this test.
            let mut rt=runtime(factory.clone());
            assert_ne!(rt.read(|db|db.query_row("SELECT payload FROM items WHERE id=1",[],|r|r.get::<_,Vec<u8>>(0))).unwrap(),payload.to_vec());
            assert!(rt.close(WAIT));
            let _guard=Owner::acquire(&f.root).unwrap();
            let raw=Connection::open_with_flags(&path,OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
            assert_eq!(raw.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
        }
        {
            let _guard=Owner::acquire(&f.root).unwrap();
            fs::copy(&path,&quarantine).unwrap();
            File::open(&quarantine).unwrap().sync_all().unwrap();
            assert_eq!(fs::read(&quarantine).unwrap(),corrupt);
            fs::copy(&snapshot,&candidate).unwrap();
            assert_eq!(fs::read(&candidate).unwrap(),fs::read(&snapshot).unwrap());
            File::open(&candidate).unwrap().sync_all().unwrap();
            let mut staged=factory.clone();
            staged.installation.relative="restore.sqlite".into();
            // A read-only WAL connection can leave sidecars behind. Use an admitted
            // RW connection under exclusive maintenance; never unlink sidecars.
            let admitted=staged.open(Role::Writer).unwrap();
            assert_eq!(admitted.query_row("SELECT payload FROM items WHERE id=1",[],|r|r.get::<_,Vec<u8>>(0)).unwrap(),payload.to_vec());
            admitted.close().unwrap();
            let raw=Connection::open_with_flags(&candidate,OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
            assert_eq!(raw.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
            assert!(raw.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
            raw.close().unwrap();
            for name in ["db.sqlite","restore.sqlite"] {
                for suffix in ["-wal","-shm","-journal"] {
                    assert!(!f.root.join(format!("{name}{suffix}")).exists(),"sidecar {name}{suffix} remains; refuse publication");
                }
            }
            // Atomic rename on guest ext4; preserve the separately synced
            // quarantine before publication, and sync parent for durability.
            File::open(&f.root).unwrap().sync_all().unwrap();
            fs::rename(&candidate,&path).unwrap();
            assert!(!candidate.exists());
            assert_eq!(fs::read(&path).unwrap(),fs::read(&snapshot).unwrap(),"published snapshot bytes differ");
            File::open(&f.root).unwrap().sync_all().unwrap();
        }
        let mut rt=runtime(factory.clone());
        assert_eq!(rt.read(|db|db.query_row("SELECT payload FROM items WHERE id=1",[],|r|r.get::<_,Vec<u8>>(0))).unwrap(),payload.to_vec());
        rt.submit(1,|db|db.execute("INSERT INTO items VALUES(3,X'03')",[])).unwrap().wait(WAIT).unwrap();
        assert!(rt.close(WAIT));
        assert_eq!(fs::read(&quarantine).unwrap(),corrupt);
        let _guard=Owner::acquire(&f.root).unwrap();
        let db=Connection::open_with_flags(&path,OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
        assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
        assert_eq!(db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0)).unwrap(),2);
        println!("VL_VM_CORRUPTION_RESTORE_PASS {kind}");
    }
    println!("VL_VM_RECOVERY_OK");
}


// Actual DB06 profiles, independently generated from the pinned migration runner.
// All operations below are test-only, on separate disposable guest disks.
mod db06_lab {
    use super::*;
    use crate::scheduler::WriteError;
    use std::{fs::{File,OpenOptions,Permissions},os::{fd::AsRawFd,unix::fs::PermissionsExt},io::{Seek,SeekFrom}};
    const BASE:[u8;32]=[0xf1;32];
    const NEXT:[u8;32]=[0xf2;32];
    const PAYLOAD:&str=r#"{"lab":"vl-db06-payload-7b6f2a"}"#;
    const INSERT_MANY:&str="WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<50000) INSERT INTO asset_objects SELECT CAST(printf('%032d',i) AS BLOB),i,1 FROM n;";
    fn profile()->u8{
        match std::env::var("VL_VM_PROFILE").unwrap().as_str(){
            "A"=>b'A',"S"=>b'S',"T"=>b'T',_=>panic!("invalid profile")
        }
    }
    fn factory(root:&std::path::Path,journal:Journal,create:bool)->Factory{
        let profile=profile();
        let mode=match journal{Journal::Wal=>"wal",Journal::Delete=>"delete"};
        let source=PathBuf::from("/db06").join(format!("{}-{mode}",char::from(profile)));
        if create{
            fs::create_dir(root).unwrap();
            fs::set_permissions(root,Permissions::from_mode(0o700)).unwrap();
            fs::copy(source.join("candidate.sqlite"),root.join("candidate.sqlite")).unwrap();
            fs::set_permissions(root.join("candidate.sqlite"),Permissions::from_mode(0o600)).unwrap();
            fs::write(root.join(".virtual-learn-owner.lock"),b"0").unwrap();
            fs::set_permissions(root.join(".virtual-learn-owner.lock"),Permissions::from_mode(0o600)).unwrap();
        }
        // Immutable reference shipped in root-owned initramfs, independently
        // generated and checked after all host connections closed. No mutable
        // production database is opened with immutable=1.
        let reference=Connection::open_with_flags(format!("file:/db06/{}-{mode}/reference.sqlite?immutable=1",char::from(profile)),OpenFlags::SQLITE_OPEN_READ_ONLY|OpenFlags::SQLITE_OPEN_URI).unwrap();
        let approved=Evidence::read(&reference).unwrap();
        drop(reference);
        Factory{installation:Installation{root:root.into(),relative:"candidate.sqlite".into(),application_id:i32::from_be_bytes([b'V',b'L',0,profile]),version:9,journal},approved}
    }
    // Test-only variant, selected by an enumerated guest flag. The runtime
    // owner must already be held; the handle must close before Runtime.
    fn fault_keeper(f:&Factory,journal:Journal)->Option<Connection>{
        match std::env::var("VL_VM_KEEPER").as_deref(){
            Ok("on")=>{
                assert!(matches!(journal,Journal::Wal));
                let db=f.open(Role::Writer).unwrap();
                assert!(db.is_autocommit());
                println!("\nVL_FAULT_KEEPER_ACTIVE {}",char::from(profile()));
                Some(db)
            },
            Ok("off")|Err(std::env::VarError::NotPresent)=>None,
            _=>panic!("invalid keeper selector")
        }
    }
    fn seed_asset(rt:&Runtime){
        assert_eq!(rt.read(|db|db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1",[&[b'p';16][..]],|r|r.get::<_,String>(0))),Ok("{}".into()));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(0));
        assert_eq!(rt.submit(32,|db|db.execute("INSERT INTO asset_objects VALUES(?1,12,1)",[&BASE[..]])).unwrap().wait(WAIT),Ok(1));
    }
    fn assets(rt:&Runtime,expected:&[[u8;32]]){
        let rows=rt.read(|db|{
            let mut s=db.prepare("SELECT sha256 FROM asset_objects ORDER BY sha256")?;
            let rows=s.query_map([],|r|r.get::<_,Vec<u8>>(0))?;
            rows.collect::<rusqlite::Result<Vec<_>>>()
        }).unwrap();
        assert_eq!(rows,expected.iter().map(|b|b.to_vec()).collect::<Vec<_>>());
        assert_eq!(rt.read(|db|db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1",[&[b'p';16][..]],|r|r.get::<_,String>(0))),Ok("{}".into()));
    }
    fn check_closed(factory:&Factory){
        let _owner=Owner::acquire(&factory.installation.root).unwrap();
        let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
        assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
        assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
        db.close().unwrap();
    }
    fn continue_write(rt:&Runtime){
        assets(rt,&[BASE]);
        assert_eq!(rt.submit(32,|db|db.execute("INSERT INTO asset_objects VALUES(?1,13,2)",[&NEXT[..]])).unwrap().wait(WAIT),Ok(1));
        assets(rt,&[BASE,NEXT]);
    }
    #[test] #[ignore="actual DB06 guest fixtures only"]
    fn enospc(){
        let(root,journal)=settings();
        let f=factory(&root.join("profile"),journal,true);
        let mut rt=runtime(f.clone());
        let keeper=fault_keeper(&f,journal);seed_asset(&rt);
        if keeper.is_some(){assert!(rt.pressure().unwrap().wal_bytes>0);}
        let available=rt.pressure().unwrap().available;
        assert!(available>18*1024*1024&&available<=32*1024*1024);
        let filler=f.installation.root.join("filler");
        let target=filler.clone();
        let result=rt.submit_estimated(1,1024*1024,move|db|{
            db.execute_batch("BEGIN IMMEDIATE")?;
            let file=OpenOptions::new().create_new(true).write(true).open(target).unwrap();
            unsafe extern "C"{fn posix_fallocate(fd:i32,offset:i64,len:i64)->i32;}
            let mut offset=0i64;
            for chunk in [1024*1024i64,4096]{
                loop{
                    assert!(offset+chunk<=33*1024*1024);
                    let rc=unsafe{posix_fallocate(file.as_raw_fd(),offset,chunk)};
                    if rc==28{break}
                    assert_eq!(rc,0);offset+=chunk;
                }
            }
            file.sync_all().unwrap();drop(file);
            println!("VL_VM_DB06_KERNEL_ENOSPC allocated={offset}");
            db.execute_batch(INSERT_MANY)?;
            db.execute_batch("COMMIT")
        }).unwrap().wait(WAIT);
        println!("VL_VM_DB06_SQLITE_OUTCOME {result:?}");
        assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==libsqlite3_sys::SQLITE_FULL || code&255==libsqlite3_sys::SQLITE_IOERR));
        fs::remove_file(filler).unwrap();
        if let Some(db)=keeper {assert!(db.is_autocommit());db.close().unwrap();}
        assert!(rt.close(WAIT));
        let mut rt=runtime(f.clone());continue_write(&rt);assert!(rt.close(WAIT));check_closed(&f);
        println!("VL_VM_RECOVERY_OK");
    }
    #[test] #[ignore="actual DB06 guest block-fault fixture only"]
    fn eio(){
        let(root,journal)=settings();
        let f=factory(&root.join("profile"),journal,true);
        let rt=runtime(f.clone());
        let keeper=fault_keeper(&f,journal);seed_asset(&rt);
        if keeper.is_some(){assert!(rt.pressure().unwrap().wal_bytes>0);}
        unsafe extern "C"{fn sync();}
        unsafe{sync();}
        let result=rt.submit_estimated(1,1024*1024,|db|{
            db.execute_batch("BEGIN IMMEDIATE")?;
            fs::write("/tmp/vl-eio-request",b"1").unwrap();
            let start=std::time::Instant::now();
            while fs::read("/tmp/vl-eio-armed").ok().as_deref()!=Some(b"1"){
                assert!(start.elapsed()<Duration::from_secs(45));thread::sleep(Duration::from_millis(20));
            }
            db.execute_batch(INSERT_MANY)?;
            db.execute_batch("COMMIT")
        }).unwrap().wait(WAIT);
        println!("VL_VM_DB06_BLOCK_OUTCOME {result:?}");
        assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==libsqlite3_sys::SQLITE_IOERR || code&255==libsqlite3_sys::SQLITE_READONLY));
        if let Some(ref db)=keeper{assert!(db.is_autocommit());}
        fs::write("/tmp/vl-eio-observed",b"1").unwrap();
        // Keep both handles alive until the host stops the disposable guest.
        loop{std::hint::black_box(&keeper);thread::sleep(Duration::from_secs(1));}
    }
    #[test] #[ignore="actual DB06 guest restart only"]
    fn recover(){
        let(root,journal)=settings();
        let f=factory(&root.join("profile"),journal,false);
        let mut rt=runtime(f.clone());continue_write(&rt);assert!(rt.close(WAIT));check_closed(&f);
        println!("VL_VM_RECOVERY_OK");
    }
    fn payload(rt:&Runtime)->String{
        rt.read(|db|db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1",[&[b'q';16][..]],|r|r.get(0))).unwrap()
    }
    fn no_sidecars(root:&std::path::Path,name:&str){
        for suffix in ["-wal","-shm","-journal"]{
            assert!(!root.join(format!("{name}{suffix}")).exists(),"sidecar {name}{suffix} remains");
        }
    }
    #[test] #[ignore="actual DB06 guest corruption fixtures only"]
    fn corruption(){
        let(root,journal)=settings();
        for kind in ["header","payload"]{
            let f=factory(&root.join(kind),journal,true);
            let dir=&f.installation.root;
            let path=f.installation.path().unwrap();
            let mut rt=runtime(f.clone());seed_asset(&rt);
            assert_eq!(rt.submit(128,|db|db.execute("INSERT INTO policy_versions VALUES(?1,1,'lab',?2,?3,?4,1)",rusqlite::params![&[b'q';16][..],&[b's';16][..],PAYLOAD,&[b'd';32][..]])).unwrap().wait(WAIT),Ok(1));
            assert_eq!(payload(&rt),PAYLOAD);assert!(rt.close(WAIT));
            // The final read-only lease can leave empty WAL/SHM sidecars.
            // Close a maintenance RW connection after drain, under Owner,
            // so SQLite itself finalizes them before a standalone snapshot.
            check_closed(&f);
            let original;
            let damaged;
            {
                let _guard=Owner::acquire(dir).unwrap();
                no_sidecars(dir,"candidate.sqlite");
                original=fs::read(&path).unwrap();
                let snapshot=dir.join("snapshot.sqlite");
                fs::write(&snapshot,&original).unwrap();File::open(&snapshot).unwrap().sync_all().unwrap();
                let offset=if kind=="header"{0}else{
                    let marker=b"vl-db06-payload-7b6f2a";
                    let hits:Vec<_>=original.windows(marker.len()).enumerate().filter_map(|(i,b)|(b==marker).then_some(i)).collect();
                    assert_eq!(hits.len(),1);hits[0]
                };
                let mut file=OpenOptions::new().write(true).open(&path).unwrap();
                file.seek(SeekFrom::Start(offset as u64)).unwrap();
                file.write_all(&[if kind=="header"{original[offset]^0xff}else{b'X'}]).unwrap();
                file.sync_all().unwrap();drop(file);
                damaged=fs::read(&path).unwrap();assert_ne!(original,damaged);
            }
            if kind=="header"{
                assert!(Runtime::new(f.clone(),3,1024*1024,WAIT,1,WAIT).is_err());
                assert_eq!(fs::read(&path).unwrap(),damaged);
            }else{
                let mut rt=runtime(f.clone());
                assert_ne!(payload(&rt),PAYLOAD);assert!(rt.close(WAIT));
                check_closed(&f); // structurally valid but incorrect application content
            }
            {
                let _guard=Owner::acquire(dir).unwrap();
                assert_eq!(fs::read(dir.join("snapshot.sqlite")).unwrap(),original);
                let quarantine=dir.join("quarantine.sqlite");fs::write(&quarantine,&damaged).unwrap();
                File::open(&quarantine).unwrap().sync_all().unwrap();
                let stage=dir.join("restore.sqlite");fs::write(&stage,&original).unwrap();
                File::open(&stage).unwrap().sync_all().unwrap();
                let mut staged=f.clone();staged.installation.relative="restore.sqlite".into();
                let db=staged.open(Role::Writer).unwrap();
                assert_eq!(db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1",[&[b'q';16][..]],|r|r.get::<_,String>(0)).unwrap(),PAYLOAD);
                db.close().unwrap();
                let raw=Connection::open_with_flags(&stage,OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
                assert_eq!(raw.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
                assert!(raw.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
                raw.close().unwrap();no_sidecars(dir,"restore.sqlite");no_sidecars(dir,"candidate.sqlite");
                assert_eq!(fs::read(&stage).unwrap(),original);
                File::open(dir).unwrap().sync_all().unwrap();
                fs::rename(&stage,&path).unwrap();File::open(dir).unwrap().sync_all().unwrap();
                assert_eq!(fs::read(&path).unwrap(),original);
            }
            let mut rt=runtime(f.clone());assert_eq!(payload(&rt),PAYLOAD);continue_write(&rt);assert!(rt.close(WAIT));
            check_closed(&f);assert_eq!(fs::read(dir.join("quarantine.sqlite")).unwrap(),damaged);
            println!("VL_VM_DB06_CORRUPTION_PASS {kind}");
        }
        println!("VL_VM_RECOVERY_OK");
    }

    // Explicit atomic business group, never merge independent scheduler tickets.
    // Qualification only: existing DB06 migrated fixture, real native Runtime.
    fn batch_keys(i:u8)->([u8;32],[u8;16]){
        let mut hash=[0x66;32];hash[31]=i;
        let mut id=[0x55;16];id[15]=i;
        (hash,id)
    }
    fn batch_insert(db:&Connection,i:u8)->rusqlite::Result<()>{
        let(hash,id)=batch_keys(i);
        db.execute("INSERT INTO asset_objects VALUES(?1,4096,1)",[&hash[..]])?;
        let payload=format!("{{\"batch\":{i}}}");
        db.execute("INSERT INTO policy_versions VALUES(?1,1,'batch-contract',?2,?3,?4,1)",
            rusqlite::params![&id[..],&[b's';16][..],payload,&[b'd';32][..]])?;
        Ok(())
    }
    fn verify_batch(rt:&Runtime,size:u8){
        let mut expected=(1..=size).map(|i|batch_keys(i).0).collect::<Vec<_>>();
        expected.push(BASE);expected.sort();
        assets(rt,&expected);
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM policy_versions WHERE kind='batch-contract'",[],|r|r.get::<_,i64>(0))),Ok(i64::from(size)));
        for i in 1..=size{
            let(_,id)=batch_keys(i);
            assert_eq!(rt.read(|db|db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1",[&id[..]],|r|r.get::<_,String>(0))),Ok(format!("{{\"batch\":{i}}}")));
        }
    }
    #[test] #[ignore="actual DB06 guest explicit batch contract only"]
    fn batch_contract(){
        let(root,journal)=settings();assert!(matches!(journal,Journal::Wal));
        for size in [1u8,4,8]{
            let f=factory(&root.join(format!("batch-contract-{size}")),journal,true);
            let mut rt=runtime(f.clone());seed_asset(&rt);
            // Pin a real read snapshot before the writer starts. The old snapshot
            // must remain unchanged after the ticket acknowledges COMMIT.
            rt.read(|reader|{
                reader.execute_batch("BEGIN")?;
                assert_eq!(reader.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))?,1);
                assert_eq!(reader.query_row("SELECT count(*) FROM policy_versions WHERE kind='batch-contract'",[],|r|r.get::<_,i64>(0))?,0);
                let ticket=rt.submit_estimated(usize::from(size)*8192, u64::from(size)*128*1024,move|db|{
                    db.execute_batch("BEGIN IMMEDIATE")?;
                    for i in 1..=size{batch_insert(db,i)?;}
                    db.execute_batch("COMMIT")
                }).unwrap();
                assert_eq!(ticket.wait(WAIT),Ok(()));
                assert_eq!(reader.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))?,1);
                assert_eq!(reader.query_row("SELECT count(*) FROM policy_versions WHERE kind='batch-contract'",[],|r|r.get::<_,i64>(0))?,0);
                reader.execute_batch("COMMIT")?;
                Ok(())
            }).unwrap();
            verify_batch(&rt,size);
            // A second explicit group first writes new rows, then fails on a
            // duplicate seed. Existing scheduler rolls back the open transaction.
            let bad=rt.submit_estimated(8192,128*1024,move|db|{
                db.execute_batch("BEGIN IMMEDIATE")?;
                batch_insert(db,99)?;
                db.execute("INSERT INTO asset_objects VALUES(?1,4096,1)",[&BASE[..]])?;
                db.execute_batch("COMMIT")
            }).unwrap().wait(WAIT);
            assert!(matches!(bad,Err(WriteError::NativeSql(code)) if code&255==libsqlite3_sys::SQLITE_CONSTRAINT),"{bad:?}");
            verify_batch(&rt,size);
            assert!(rt.close(WAIT));check_closed(&f);
            let mut reopened=runtime(f.clone());verify_batch(&reopened,size);
            // A new successful write after recovery confirms the runtime remains usable.
            reopened.submit_estimated(8192,128*1024,move|db|{
                db.execute_batch("BEGIN IMMEDIATE")?;
                batch_insert(db,size+1)?;
                db.execute_batch("COMMIT")
            }).unwrap().wait(WAIT).unwrap();
            verify_batch(&reopened,size+1);
            assert!(reopened.close(WAIT));check_closed(&f);
            println!("\nVL_BATCH_CONTRACT_PASS {} {size}",char::from(profile()));
        }
        println!("VL_VM_RECOVERY_OK");
    }

    // Open-loop qualification of explicitly atomic groups, not transparent
    // merging of independent jobs. All member arrival deadlines are fixed.
    fn load_offset(i:usize,pattern:&str)->u64{
        let i=i as u64;
        match pattern{
            "paced"=>i*50_000,
            "burst"=>i/24*1_000_000+i%24*2_000,
            "overload"=>i*500,
            "mixed"=>[0,1_000_000,3_000_000][(i/32) as usize]+i%32*if i/32==1{50_000}else{2_000},
            _=>panic!("invalid load pattern")
        }
    }
    fn load_payload(i:u8)->String{
        format!("{{\"member\":{i},\"data\":\"{}\"}}","x".repeat(4096))
    }
    fn load_insert(db:&Connection,i:u8)->rusqlite::Result<()>{
        let(hash,id)=batch_keys(i);
        db.execute("INSERT INTO asset_objects VALUES(?1,4096,1)",[&hash[..]])?;
        db.execute("INSERT INTO policy_versions VALUES(?1,1,'batch-load',?2,?3,?4,1)",
            rusqlite::params![&id[..],&[b's';16][..],load_payload(i),&[b'd';32][..]])?;
        Ok(())
    }
    fn load_verify(rt:&Runtime,ids:&[u8]){
        let mut hashes=ids.iter().map(|&i|batch_keys(i).0).collect::<Vec<_>>();
        hashes.push(BASE);hashes.sort();
        assets(rt,&hashes);
        let mut expected=ids.iter().map(|&i|(batch_keys(i).1.to_vec(),load_payload(i))).collect::<Vec<_>>();
        expected.sort_by(|a,b|a.0.cmp(&b.0));
        let found=rt.read(|db|{
            let mut stmt=db.prepare("SELECT policy_id,settings FROM policy_versions WHERE kind='batch-load' ORDER BY policy_id")?;
            let rows=stmt.query_map([],|r|Ok((r.get::<_,Vec<u8>>(0)?,r.get::<_,String>(1)?)))?;
            rows.collect::<rusqlite::Result<Vec<_>>>()
        }).unwrap();
        assert_eq!(found,expected);
    }
    struct LoadRow{ id:u8,due:u64,ready:u64,dispatch:u128,commit:u128,decision:u128,status:&'static str }
    #[test] #[ignore="actual DB06 guest open-loop load only"]
    fn batch_load(){
        use crate::{runtime::RuntimeError,scheduler::Ticket};
        use std::{sync::mpsc,time::Instant};
        type Group=(Vec<(u8,u64)>,u64,Instant,std::result::Result<Ticket<Instant>,Instant>);
        let(root,journal)=settings();assert!(matches!(journal,Journal::Wal));
        let pattern=std::env::var("VL_VM_LOAD").unwrap();
        // P02 only: preserve the historical unpaired trace schema.
        let variant=match std::env::var("VL_VM_VARIANT").as_deref(){
            Ok("fresh")=>Some("fresh"),
            Ok("keeper")=>Some("keeper"),
            Err(std::env::VarError::NotPresent)=>None,
            _=>panic!("invalid load variant")
        };
        assert!(["paced","burst","overload","mixed"].contains(&pattern.as_str()));
        assert!((1..96).all(|i|load_offset(i-1,&pattern)<=load_offset(i,&pattern)));
        let repeat=std::env::var("VL_VM_REPEAT").unwrap().parse::<usize>().unwrap();
        assert!((1..=3).contains(&repeat));
        let mut sizes=[1usize,4,8];sizes.rotate_left(repeat-1);
        for size in sizes{
            let suffix=variant.map_or(String::new(),|v|format!("-{v}"));
            let f=factory(&root.join(format!("batch-load-{pattern}-{repeat}-{size}{suffix}")),journal,true);
            let mut rt=runtime(f.clone());
            let keeper=if variant==Some("keeper"){
                let db=f.open(Role::Writer).unwrap();
                assert!(db.is_autocommit());
                Some(db)
            }else{None};
            seed_asset(&rt);
            for first in [201u8,205,209,213]{
                rt.submit_estimated(4*8192,4*128*1024,move|db|{
                    db.execute_batch("BEGIN IMMEDIATE")?;
                    for i in first..first+4{load_insert(db,i)?;}
                    db.execute_batch("COMMIT")
                }).unwrap().wait(WAIT).unwrap();
            }
            let start=Instant::now()+Duration::from_millis(100);
            let mut rows=thread::scope(|scope|{
                let mut handles=Vec::new();
                for producer in 0..4{
                    let runtime=&rt;
                    let pattern=pattern.as_str();
                    handles.push(scope.spawn(move||{
                        // Each producer owns a separate completion observer.
                        // Channel has at most 24 finite groups; no ACK gates arrivals.
                        let(tx,rx)=mpsc::channel::<Group>();
                        thread::scope(|local|{
                            let collector=local.spawn(move||{
                                let mut observed=Vec::new();
                                for(members,ready,dispatch,ticket)in rx{
                                    let(commit,decision,status)=match ticket{
                                        Ok(ticket)=>{
                                            let commit=ticket.wait(WAIT).expect("admitted ticket must commit");
                                            (commit.duration_since(start).as_micros(),Instant::now(),"ok")
                                        }
                                        Err(refused_at)=>(0,refused_at,"busy")
                                    };
                                    for(id,due)in members{
                                        observed.push(LoadRow{id,due,ready,dispatch:dispatch.duration_since(start).as_micros(),
                                            commit,decision:decision.duration_since(start).as_micros(),status});
                                    }
                                }
                                observed
                            });
                            for k in (0..24).step_by(size){
                                let members=(k..k+size).map(|j|{
                                    let i=producer+4*j;
                                    ((i+1) as u8,load_offset(i,pattern))
                                }).collect::<Vec<_>>();
                                let ready=members.last().unwrap().1;
                                let deadline=start+Duration::from_micros(ready);
                                loop{
                                    let now=Instant::now();
                                    if now>=deadline{break;}
                                    thread::sleep(deadline.duration_since(now));
                                }
                                let ids=members.iter().map(|x|x.0).collect::<Vec<_>>();
                                let dispatch=Instant::now();
                                let ticket=match runtime.submit_estimated(size*8192,(size as u64)*128*1024,move|db|{
                                    db.execute_batch("BEGIN IMMEDIATE")?;
                                    for id in ids{load_insert(db,id)?;}
                                    db.execute_batch("COMMIT")?;
                                    Ok(Instant::now())
                                }){
                                    Ok(ticket)=>Ok(ticket),
                                    Err(RuntimeError::Write(WriteError::Busy))=>Err(Instant::now()),
                                    Err(e)=>panic!("unexpected admission failure: {e:?}")
                                };
                                tx.send((members,ready,dispatch,ticket)).unwrap();
                            }
                            drop(tx);
                            collector.join().unwrap()
                        })
                    }));
                }
                handles.into_iter().flat_map(|h|h.join().unwrap()).collect::<Vec<_>>()
            });
            rows.sort_by_key(|r|r.id);
            assert_eq!(rows.iter().map(|r|r.id).collect::<Vec<_>>(),(1u8..=96).collect::<Vec<_>>());
            let mut ids=(201u8..=216).collect::<Vec<_>>();
            ids.extend(rows.iter().filter(|r|r.status=="ok").map(|r|r.id));
            let stats=rt.stats();
            assert_eq!(stats.pending,0);assert_eq!(stats.bytes,0);
            let confirmed=rows.iter().filter(|r|r.status=="ok").count();
            assert_eq!(confirmed%size,0);
            assert_eq!(stats.completed,5+(confirmed/size) as u64);
            assert_eq!(stats.refused,((96-confirmed)/size) as u64);
            load_verify(&rt,&ids);
            if let Some(db)=keeper {
                assert!(db.is_autocommit());
                assert!(rt.pressure().unwrap().wal_bytes>0);
                db.close().unwrap();
            }
            assert!(rt.close(WAIT));check_closed(&f);
            let mut reopened=runtime(f.clone());load_verify(&reopened,&ids);
            assert!(reopened.close(WAIT));check_closed(&f);
            let label=match variant {
                Some(v)=>format!("{} {pattern} {repeat} {size} {v}",char::from(profile())),
                None=>format!("{} {pattern} {repeat} {size}",char::from(profile()))
            };
            for r in rows{
                println!("\nVL_BATCH_LOAD_ROW {label} {} {} {} {} {} {} {}",
                    r.id,r.due,r.ready,r.dispatch,r.commit,r.decision,r.status);
            }
            println!("\nVL_BATCH_LOAD_PASS {label}");
        }
        println!("VL_VM_RECOVERY_OK");
    }

    /// Wave 03 baseline: each invocation is a fresh process and database copy.
    /// Measurements concern the persistence workload, not end-to-end UI.
    #[test] #[ignore="actual DB06 guest benchmark only"]
    fn benchmark(){
        use std::time::Instant;
        let(root,journal)=settings();
        let repetition:u32=std::env::var("VL_VM_REPEAT").unwrap().parse().unwrap();
        assert!((1..=3).contains(&repetition));
        let variant=std::env::var("VL_VM_VARIANT").unwrap_or_else(|_|"baseline".into());
        assert!(["baseline","fresh","keeper"].contains(&variant.as_str()));
        if variant!="baseline"{assert!(matches!(journal,Journal::Wal));}
        let f=factory(&root.join(format!("bench-{variant}-{repetition}")),journal,true);
        let mode=match journal{Journal::Wal=>"wal",Journal::Delete=>"delete"};
        let resource=std::env::var("VL_VM_RESOURCE").unwrap();
        let label=if variant=="baseline"{resource}else{format!("{resource}-{variant}")};
        let profile=char::from(profile());
        let initial=Instant::now();
        let mut rt=runtime(f.clone());
        // Experiment only: one idle admitted RW handle, no transaction and no work callbacks.
        // Runtime still holds the owner; all operations retain fresh admission.
        let keeper=if variant=="keeper"{Some(f.open(Role::Writer).unwrap())}else{None};
        println!("\nVL_BENCH_STARTUP {label} {profile} {mode} {repetition} {}",initial.elapsed().as_micros());
        let payload=format!("{{\"data\":\"{}\"}}","x".repeat(4096));
        let warmup=4u32;
        let measured=24u32;
        let mut transaction_timings=Vec::with_capacity((warmup+measured) as usize);
        // Fixed deterministic transaction: one DB06 asset metadata row and
        // one 4 KiB policy revision in the same commit, with unique keys.
        for i in 1..=warmup+measured{
            let mut id=[0x55u8;16];id[12..].copy_from_slice(&i.to_be_bytes());
            let mut hash=[0x66u8;32];hash[28..].copy_from_slice(&i.to_be_bytes());
            let json=payload.clone();
            let start=Instant::now();
            let ticket=rt.submit_estimated(json.len()+64,128*1024,move|db|{
                let begin=Instant::now();
                db.execute_batch("BEGIN IMMEDIATE")?;
                let begin=begin.elapsed();
                let sql=Instant::now();
                db.execute("INSERT INTO asset_objects VALUES(?1,4096,1)",[&hash[..]])?;
                db.execute("INSERT INTO policy_versions VALUES(?1,1,'benchmark',?2,?3,?4,1)",rusqlite::params![&id[..],&[b's';16][..],json,&[b'd';32][..]])?;
                let sql=sql.elapsed();
                let commit=Instant::now();
                db.execute_batch("COMMIT")?;
                Ok([begin,sql,commit.elapsed()])
            }).unwrap();
            transaction_timings.push(ticket.wait(WAIT).unwrap());
            println!("VL_BENCH_SAMPLE {label} {profile} {mode} {repetition} {i} {}",start.elapsed().as_micros());
        }
        let stats=rt.stats();
        assert_eq!(stats.completed,u64::from(warmup+measured));
        assert_eq!(stats.samples.len(),(warmup+measured) as usize);
        assert_eq!(stats.refused,0);assert_eq!(stats.pending,0);assert_eq!(stats.bytes,0);
        for (i,s) in stats.samples.iter().enumerate(){
            assert!(s.outcome.is_none());
            println!("VL_BENCH_WORKER {label} {profile} {mode} {repetition} {} {} {}",i+1,s.queue.as_micros(),s.service.as_micros());
            println!("VL_BENCH_PHASE {label} {profile} {mode} {repetition} {} {} {} {}",i+1,s.admission.as_micros(),s.operation.as_micros(),s.finish.as_micros());
            let [begin,sql,commit]=transaction_timings[i];
            assert!(begin+sql+commit<=s.operation);
            println!("VL_BENCH_TX {label} {profile} {mode} {repetition} {} {} {} {}",i+1,begin.as_micros(),sql.as_micros(),commit.as_micros());
        }
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(i64::from(warmup+measured)));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM policy_versions WHERE kind='benchmark'",[],|r|r.get::<_,i64>(0))),Ok(i64::from(warmup+measured)));
        // Record total process peak RSS and current PSS separately from SQLite's
        // allocator high-water mark. No addition of overlapping metrics.
        fn field(path:&str,name:&str)->u64{
            fs::read_to_string(path).unwrap().lines().find_map(|line|{
                line.strip_prefix(name).and_then(|v|v.split_whitespace().next()).map(|v|v.parse().unwrap())
            }).expect("required Linux memory metric")
        }
        let hwm=field("/proc/self/status","VmHWM:");
        let pss=field("/proc/self/smaps_rollup","Pss:");
        let mut current=0i64;let mut high=0i64;
        let rc=unsafe{libsqlite3_sys::sqlite3_status64(libsqlite3_sys::SQLITE_STATUS_MEMORY_USED,&mut current,&mut high,0)};
        assert_eq!(rc,libsqlite3_sys::SQLITE_OK);assert!(high>0&&high>=current);
        println!("VL_BENCH_MEMORY {label} {profile} {mode} {repetition} {hwm} {pss} {high}");
        let wal=rt.pressure().unwrap().wal_bytes;
        let shutdown=Instant::now();
        if let Some(db)=keeper {assert!(db.is_autocommit());db.close().unwrap();}
        assert!(rt.close(WAIT));
        println!("VL_BENCH_FINAL {label} {profile} {mode} {repetition} {} {wal}",shutdown.elapsed().as_micros());
        check_closed(&f);
        println!("VL_BENCH_CASE_PASS {label} {profile} {mode} {repetition}");
        println!("VL_VM_RECOVERY_OK");
    }

    /// Bounded mixed workload under reader and queue contention. Test-only.
    #[test] #[ignore="actual DB06 guest contention only"]
    fn contention(){
        use crate::runtime::RuntimeError;
        use std::{sync::mpsc,time::Instant};
        let(root,journal)=settings();
        let f=factory(&root.join("contention"),journal,true);
        let mode=match journal{Journal::Wal=>"wal",Journal::Delete=>"delete"};
        let label=std::env::var("VL_VM_RESOURCE").unwrap();
        let p=char::from(profile());
        let mut rt=runtime(f.clone());seed_asset(&rt);
        // Keep a real read snapshot open across a competing write attempt.
        thread::scope(|scope|{
            let (ready,ready_rx)=mpsc::channel();
            let (release,release_rx)=mpsc::channel();
            let view=&rt;
            let reader=scope.spawn(move||view.read(|db|{
                db.execute_batch("BEGIN")?;
                let before:i64=db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get(0))?;
                ready.send(()).unwrap();release_rx.recv_timeout(WAIT).unwrap();
                let after:i64=db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get(0))?;
                assert_eq!(before,1);assert_eq!(after,before);
                db.execute_batch("COMMIT")?;Ok(())
            }));
            ready_rx.recv_timeout(WAIT).unwrap();
            assert_eq!(rt.read(|_|Ok(())),Err(RuntimeError::Busy));
            let (started,started_rx)=mpsc::channel();
            let write=rt.submit(32,move|db|{
                db.execute_batch("BEGIN IMMEDIATE")?;
                db.execute("INSERT INTO asset_objects VALUES(?1,13,2)",[&NEXT[..]])?;
                started.send(()).unwrap();
                db.execute_batch("COMMIT")
            }).unwrap();
            started_rx.recv_timeout(WAIT).unwrap();
            if mode=="wal" {
                assert_eq!(write.wait(WAIT),Ok(()));
                release.send(()).unwrap();
            }else{
                assert_eq!(write.wait(Duration::from_millis(100)),Err(WriteError::WaitTimeout));
                release.send(()).unwrap();
                assert_eq!(write.wait(WAIT),Ok(()));
            }
            assert_eq!(reader.join().unwrap(),Ok(()));
        });
        assets(&rt,&[BASE,NEXT]);
        // In every round an active callback is held with a bounded gate while
        // exactly two additional jobs are accepted. A fourth must be refused.
        // No retries or synthetic successful ACKs for the refused operation.
        const ROUNDS:u32=16;
        let mut elapsed=Vec::new();
        for round in 0..ROUNDS{
            let (started,started_rx)=mpsc::channel();
            let (release,release_rx)=mpsc::channel();
            let blocker=rt.submit(1,move|_|{
                started.send(()).unwrap();release_rx.recv_timeout(WAIT).unwrap();Ok(())
            }).unwrap();
            started_rx.recv_timeout(WAIT).unwrap();
            let mut jobs=Vec::new();
            for index in 0..2u32{
                let i=round*2+index+1;
                let mut id=[0x55u8;16];id[12..].copy_from_slice(&i.to_be_bytes());
                let mut hash=[0x66u8;32];hash[28..].copy_from_slice(&i.to_be_bytes());
                let json=format!("{{\"data\":\"{}\"}}","x".repeat(4096));
                let start=Instant::now();
                let ticket=rt.submit_estimated(json.len()+64,128*1024,move|db|{
                    db.execute_batch("BEGIN IMMEDIATE")?;
                    db.execute("INSERT INTO asset_objects VALUES(?1,4096,1)",[&hash[..]])?;
                    db.execute("INSERT INTO policy_versions VALUES(?1,1,'contention',?2,?3,?4,1)",rusqlite::params![&id[..],&[b's';16][..],json,&[b'd';32][..]])?;
                    db.execute_batch("COMMIT")
                }).unwrap();
                jobs.push((ticket,start));
            }
            let stats=rt.stats();assert_eq!(stats.pending,3);
            assert!(stats.bytes<=1024*1024);
            assert!(matches!(rt.submit::<(),_>(1,|_|panic!("refused callback executed")),Err(RuntimeError::Write(WriteError::Busy))));
            assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(i64::from(2+round*2)));
            release.send(()).unwrap();assert_eq!(blocker.wait(WAIT),Ok(()));
            for (ticket,start) in jobs{
                assert_eq!(ticket.wait(WAIT),Ok(()));
                elapsed.push(start.elapsed().as_micros());
            }
            assert_eq!(rt.stats().pending,0);
        }
        let stats=rt.stats();
        assert_eq!(stats.refused,u64::from(ROUNDS));
        assert_eq!(stats.completed,u64::from(2+3*ROUNDS));
        assert_eq!(stats.bytes,0);assert!(stats.samples.iter().all(|s|s.outcome.is_none()));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(i64::from(2+ROUNDS*2)));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM policy_versions WHERE kind='contention'",[],|r|r.get::<_,i64>(0))),Ok(i64::from(ROUNDS*2)));
        assert!(rt.close(WAIT));check_closed(&f);
        let mut rt=runtime(f.clone());
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(i64::from(2+ROUNDS*2)));
        assert!(rt.close(WAIT));check_closed(&f);
        // Exact per-operation samples; second ticket includes deliberate queue time.
        println!();
        for (i,t) in elapsed.iter().enumerate(){println!("VL_CONTENTION_SAMPLE {label} {p} {mode} {} {t}",i+1);}
        println!("VL_CONTENTION_PASS {label} {p} {mode} {ROUNDS} {}",elapsed.len());
        println!("VL_VM_RECOVERY_OK");
    }

    // Exercise the experimental idle handle without adopting it in Runtime.
    // 256 paced commits over at least 64 seconds; actual DB06, disposable guest.
    #[test] #[ignore="actual DB06 guest endurance only"]
    fn endurance(){
        use crate::runtime::Checkpoint;
        use std::{sync::mpsc,time::Instant};
        let(root,journal)=settings();assert!(matches!(journal,Journal::Wal));
        let f=factory(&root.join("endurance"),journal,true);
        let mut rt=runtime(f.clone());seed_asset(&rt);
        let keeper=f.open(Role::Writer).unwrap();
        assert!(keeper.is_autocommit());
        let label=std::env::var("VL_VM_RESOURCE").unwrap();
        let p=char::from(profile());
        let epochs:u32=match std::env::var("VL_VM_SOAK").as_deref(){
            Ok("long")=>40,
            Ok("short")|Err(std::env::VarError::NotPresent)=>8,
            _=>panic!("invalid soak selector")
        };
        const WRITES:u32=32;
        let cadence=Duration::from_millis(250);
        let start=Instant::now();
        let mut latencies=Vec::new();
        let mut peak_wal=0u64;
        let mut peak_rss=0u64;
        for epoch in 0..epochs{
            thread::scope(|scope|{
                let (ready,ready_rx)=mpsc::channel();
                let (release,release_rx)=mpsc::channel();
                let view=&rt;
                let reader=scope.spawn(move||view.read(|db|{
                    db.execute_batch("BEGIN")?;
                    let expected=i64::from(1+epoch*WRITES);
                    assert_eq!(db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))?,expected);
                    ready.send(()).unwrap();
                    release_rx.recv_timeout(Duration::from_secs(40)).unwrap();
                    assert_eq!(db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))?,expected);
                    db.execute_batch("COMMIT")?;Ok(())
                }));
                ready_rx.recv_timeout(WAIT).unwrap();
                for j in 0..WRITES{
                    let i=epoch*WRITES+j+1;
                    let mut id=[0x55u8;16];id[12..].copy_from_slice(&i.to_be_bytes());
                    let mut hash=[0x66u8;32];hash[28..].copy_from_slice(&i.to_be_bytes());
                    let json=format!("{{\"data\":\"{}\"}}","x".repeat(16384));
                    let tick=Instant::now();
                    let ticket=rt.submit_estimated(json.len()+64,128*1024,move|db|{
                        db.execute_batch("BEGIN IMMEDIATE")?;
                        db.execute("INSERT INTO asset_objects VALUES(?1,16384,1)",[&hash[..]])?;
                        db.execute("INSERT INTO policy_versions VALUES(?1,1,'endurance',?2,?3,?4,1)",rusqlite::params![&id[..],&[b's';16][..],json,&[b'd';32][..]])?;
                        db.execute_batch("COMMIT")
                    }).unwrap();
                    assert_eq!(ticket.wait(WAIT),Ok(()));
                    latencies.push(tick.elapsed().as_micros());
                    let pressure=rt.pressure().unwrap();
                    peak_wal=peak_wal.max(pressure.wal_bytes);
                    assert!(pressure.wal_bytes<16*1024*1024);
                    assert!(pressure.available>=16*1024*1024);
                    let stats=rt.stats();assert_eq!(stats.pending,0);assert_eq!(stats.bytes,0);
                    assert!(stats.samples.len()<=128);
                    if let Some(left)=cadence.checked_sub(tick.elapsed()){thread::sleep(left);}
                }
                let blocked=rt.checkpoint().unwrap().wait(WAIT).unwrap();
                let (log,copied)=match blocked{Checkpoint::Frames{log,copied,..}=>(log,copied),x=>panic!("expected frames {x:?}")};
                assert!(log>copied&&copied>=0,"reader must pin frames {log}/{copied}");
                release.send(()).unwrap();assert_eq!(reader.join().unwrap(),Ok(()));
                let free=rt.checkpoint().unwrap().wait(WAIT).unwrap();
                let (all,done)=match free{Checkpoint::Frames{log,copied,..}=>(log,copied),x=>panic!("expected frames {x:?}")};
                assert!(all>0&&all==done,"checkpoint incomplete {all}/{done}");
                assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(i64::from(1+(epoch+1)*WRITES)));
                let rss:u64=fs::read_to_string("/proc/self/status").unwrap().lines().find_map(|s|s.strip_prefix("VmHWM:")).unwrap().split_whitespace().next().unwrap().parse().unwrap();
                peak_rss=peak_rss.max(rss);assert!(rss<32*1024);
                println!("VL_ENDURANCE_EPOCH {label} {p} {} {log} {copied} {all} {done} {} {rss}",epoch+1,rt.pressure().unwrap().wal_bytes);
            });
        }
        let seconds=start.elapsed().as_millis();assert!(seconds>=u128::from(epochs)*8000);
        let stats=rt.stats();
        assert_eq!(stats.completed,1+u64::from(epochs*(WRITES+2)));
        assert_eq!(stats.refused,0);assert_eq!(stats.samples.len(),128);
        assert!(stats.samples.iter().all(|s|s.outcome.is_none()));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM policy_versions WHERE kind='endurance'",[],|r|r.get::<_,i64>(0))),Ok(i64::from(epochs*WRITES)));
        assert!(keeper.is_autocommit());keeper.close().unwrap();
        assert!(rt.close(WAIT));check_closed(&f);
        let mut reopened=runtime(f.clone());
        assert_eq!(reopened.read(|db|db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))),Ok(i64::from(1+epochs*WRITES)));
        assert_eq!(reopened.submit(32,|db|db.execute("INSERT INTO asset_objects VALUES(?1,13,2)",[&NEXT[..]])).unwrap().wait(WAIT),Ok(1));
        assert!(reopened.close(WAIT));check_closed(&f);
        for (i,t) in latencies.iter().enumerate(){println!("VL_ENDURANCE_SAMPLE {label} {p} {} {t}",i+1);}
        println!("VL_ENDURANCE_PASS {label} {p} {} {seconds} {peak_wal} {peak_rss}",epochs*WRITES);
        println!("VL_VM_RECOVERY_OK");
    }

    #[test] #[ignore="actual DB06 guest WAL keeper crash boundary only"]
    fn keeper_seed(){
        let(root,journal)=settings();assert!(matches!(journal,Journal::Wal));
        let f=factory(&root.join("keeper-crash"),journal,true);
        let rt=runtime(f.clone());
        let keeper=f.open(Role::Writer).unwrap();
        seed_asset(&rt);
        assert!(rt.pressure().unwrap().wal_bytes>0);
        // Persist only the initial installation and seed, never sync globally
        // after the transaction under test.
        unsafe extern "C"{fn sync();}
        unsafe{sync();}
        let after=committed();
        let ticket=rt.submit_estimated(65536,256*1024,move|db|{
            assert_eq!(db.pragma_query_value(None,"synchronous",|r|r.get::<_,i64>(0))?,2);
            db.execute_batch("BEGIN IMMEDIATE")?;
            db.execute("INSERT INTO asset_objects VALUES(?1,65536,2)",[&NEXT[..]])?;
            let payload=format!("{{\"data\":\"{}\"}}","z".repeat(65536));
            db.execute("INSERT INTO policy_versions VALUES(?1,1,'keeper-crash',?2,?3,?4,1)",rusqlite::params![&[b'k';16][..],&[b's';16][..],payload,&[b'd';32][..]])?;
            let rc=unsafe{libsqlite3_sys::sqlite3_db_cacheflush(db.handle())};
            if rc!=libsqlite3_sys::SQLITE_OK{return Err(rusqlite::Error::SqliteFailure(libsqlite3_sys::Error::new(rc),None))}
            if after{db.execute_batch("COMMIT")?;return Ok(())}
            assert!(!db.is_autocommit());
            println!("\nVL_VM_BOUNDARY_READY");std::io::stdout().flush().unwrap();
            thread::sleep(Duration::from_secs(60));panic!("host did not stop guest");
        }).unwrap();
        assert_eq!(ticket.wait(WAIT),Ok(()));
        assert!(after);assert!(keeper.is_autocommit());assert!(rt.pressure().unwrap().wal_bytes>0);
        // After-COMMIT boundary is after the actual runtime ticket succeeded.
        println!("\nVL_VM_BOUNDARY_READY");std::io::stdout().flush().unwrap();
        thread::sleep(Duration::from_secs(60));panic!("host did not stop guest");
    }

    #[test] #[ignore="actual DB06 guest WAL keeper crash recovery only"]
    fn keeper_recover(){
        let(root,journal)=settings();assert!(matches!(journal,Journal::Wal));
        let f=factory(&root.join("keeper-crash"),journal,false);
        let mut rt=runtime(f.clone());
        let after=committed();
        if after{assets(&rt,&[BASE,NEXT]);}else{assets(&rt,&[BASE]);}
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM policy_versions WHERE kind='keeper-crash'",[],|r|r.get::<_,i64>(0))),Ok(i64::from(after)));
        if after{
            let payload=rt.read(|db|db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1",[&[b'k';16][..]],|r|r.get::<_,String>(0))).unwrap();
            assert_eq!(payload,format!("{{\"data\":\"{}\"}}","z".repeat(65536)));
        }
        let keeper=f.open(Role::Writer).unwrap();
        let third=[0xf3u8;32];
        assert_eq!(rt.submit(32,move|db|db.execute("INSERT INTO asset_objects VALUES(?1,1,3)",[&third[..]])).unwrap().wait(WAIT),Ok(1));
        if after{assets(&rt,&[BASE,NEXT,third]);}else{assets(&rt,&[BASE,third]);}
        keeper.close().unwrap();assert!(rt.close(WAIT));check_closed(&f);
        println!("\nVL_KEEPER_CRASH_PASS {} {}",char::from(profile()),if after{"after"}else{"before"});
        println!("VL_VM_RECOVERY_OK");
    }
}
