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
    let journal=match std::env::var("VL_VM_JOURNAL").unwrap().as_str(){
        "wal"=>Journal::Wal,"delete"=>Journal::Delete,_=>panic!("invalid journal")
    };
    (root,journal)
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
    let ticket=rt.submit_estimated(1,128*1024,|db|{
        db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(2,zeroblob(65536));")?;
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
    assert_eq!(ids,vec![1]);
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
    assert_eq!(raw.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0)).unwrap(),2);
    println!("VL_VM_RECOVERY_OK");
}
