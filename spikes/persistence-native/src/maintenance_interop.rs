//! Test-only interoperability with the pinned Python DC03 maintenance wrapper.
use crate::{admission::{Evidence,Factory,Installation,Journal},runtime::{Runtime,Owner,RuntimeError},recovery_tests::{ChildGuard,check}};
use rusqlite::{Connection,OpenFlags};
use std::{fs,path::{Path,PathBuf},process::Command,sync::mpsc,thread,time::{Duration,Instant}};
const WAIT:Duration=Duration::from_secs(12);

fn factory(root:&Path,letter:u8,journal:Journal,version:i32)->Factory{
    let reference=Connection::open_with_flags(root.join(if version==1{"reference-v1.sqlite"}else{"reference.sqlite"}),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    let approved=Evidence::read(&reference).unwrap();
    Factory{installation:Installation{root:root.to_owned(),relative:"candidate.sqlite".into(),
        application_id:i32::from_be_bytes([b'V',b'L',0,letter]),version,journal},approved}
}
fn start(factory:&Factory)->Result<Runtime,RuntimeError>{
    Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT)
}
fn python(phase:&str,letter:u8,name:&str)->Command{
    let mut command=Command::new("python");
    command.args(["-B","-P","maintenance_interop.py",phase,&char::from(letter).to_string(),name]);
    command
}
fn await_boundary(child:&mut ChildGuard,root:&Path,name:&str){
    let start=Instant::now();
    while fs::read(root.join(format!("{name}.ready"))).ok().as_deref()!=Some(b"1"){
        assert!(child.0.try_wait().unwrap().is_none(),"maintenance child exited before {name}");
        assert!(start.elapsed()<WAIT,"maintenance boundary timed out: {name}");
        thread::sleep(Duration::from_millis(10));
    }
}
fn finish(child:&mut ChildGuard){
    let start=Instant::now();
    loop{
        if let Some(status)=child.0.try_wait().unwrap(){assert!(status.success(),"{status}");return}
        assert!(start.elapsed()<WAIT,"maintenance child did not exit");
        thread::sleep(Duration::from_millis(10));
    }
}
fn exercise(letter:u8,journal:Journal,name:&str){
    let root=PathBuf::from(std::env::var_os("VL_MAINTENANCE_FIXTURES").expect("explicit disposable fixtures"))
        .join(format!("{}-{name}",char::from(letter)));
    let old=factory(&root,letter,journal,1);
    let next=factory(&root,letter,journal,9);
    let mut rt=start(&old).unwrap();
    assert_eq!(rt.read(|db|db.pragma_query_value(None,"user_version",|r|r.get::<_,i32>(0))),Ok(1));
    let mut denied=ChildGuard(python("deny",letter,name).spawn().unwrap());
    finish(&mut denied);
    assert!(!root.join("backups").exists());
    let (signal,started)=mpsc::channel();let (release,gate)=mpsc::channel();
    let blocker=rt.submit(1,move|_|{signal.send(()).unwrap();gate.recv_timeout(WAIT).unwrap();Ok(())}).unwrap();
    started.recv_timeout(WAIT).unwrap();
    assert!(!rt.close(Duration::ZERO));
    let mut denied=ChildGuard(python("deny",letter,name).spawn().unwrap());
    finish(&mut denied);
    assert!(!root.join("backups").exists());
    release.send(()).unwrap();assert_eq!(blocker.wait(WAIT),Ok(()));
    assert!(rt.close(WAIT));
    let mut child=ChildGuard(python("migrate",letter,name).spawn().unwrap());
    for boundary in ["before","after"]{
        await_boundary(&mut child,&root,boundary);
        assert!(matches!(Owner::acquire(&root),Err(RuntimeError::Busy)));
        assert!(matches!(start(&old),Err(RuntimeError::Busy)));
        assert!(matches!(start(&next),Err(RuntimeError::Busy)));
        fs::write(root.join(format!("{boundary}.release")),b"1").unwrap();
    }
    finish(&mut child);
    assert!(matches!(start(&old),Err(RuntimeError::Admission)));
    let mut rt=start(&next).unwrap();
    assert_eq!(rt.read(|db|db.pragma_query_value(None,"user_version",|r|r.get::<_,i32>(0))),Ok(9));
    assert_eq!(rt.read(|db|db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1 AND version=1",[&[b'p';16][..]],|r|r.get::<_,String>(0))),Ok("{}".to_owned()));
    assert_eq!(rt.submit(32,|db|db.execute("INSERT INTO asset_objects VALUES(?1,12,1)",[&[0xabu8;32][..]])).unwrap().wait(WAIT),Ok(1));
    assert_eq!(rt.read(|db|db.query_row("SELECT byte_size FROM asset_objects WHERE sha256=?1",[&[0xabu8;32][..]],|r|r.get::<_,i64>(0))),Ok(12));
    assert!(rt.close(WAIT));
    {
        let _owner=Owner::acquire(&root).unwrap();
        let db=Connection::open_with_flags(next.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        check(&db);
        assert_eq!(Evidence::read(&db).unwrap(),next.approved);
        assert_eq!(db.pragma_query_value(None,"journal_mode",|r|r.get::<_,String>(0)).unwrap(),name);
    }
    assert_eq!(fs::read(root.join(".virtual-learn-owner.lock")).unwrap(),b"0");
}
#[test] #[ignore="requires independent real maintenance fixtures"] fn dc03_maintenance_real_a_wal(){exercise(b'A',Journal::Wal,"wal")}
#[test] #[ignore="requires independent real maintenance fixtures"] fn dc03_maintenance_real_a_delete(){exercise(b'A',Journal::Delete,"delete")}
#[test] #[ignore="requires independent real maintenance fixtures"] fn dc03_maintenance_real_s_wal(){exercise(b'S',Journal::Wal,"wal")}
#[test] #[ignore="requires independent real maintenance fixtures"] fn dc03_maintenance_real_s_delete(){exercise(b'S',Journal::Delete,"delete")}
#[test] #[ignore="requires independent real maintenance fixtures"] fn dc03_maintenance_real_t_wal(){exercise(b'T',Journal::Wal,"wal")}
#[test] #[ignore="requires independent real maintenance fixtures"] fn dc03_maintenance_real_t_delete(){exercise(b'T',Journal::Delete,"delete")}

fn storage_python(phase:&str,letter:u8,name:&str)->ChildGuard{
    let mut command=Command::new("python");
    command.args(["-B","-P","storage_owner_interop.py",phase,&char::from(letter).to_string(),name]);
    ChildGuard(command.spawn().unwrap())
}
fn storage_exercise(letter:u8,journal:Journal,name:&str){
    let root=PathBuf::from(std::env::var_os("VL_STORAGE_FIXTURES").expect("explicit disposable Storage fixtures"))
        .join(format!("{}-{name}",char::from(letter)));
    let approved=factory(&root,letter,journal,9);
    finish(&mut storage_python("prepare",letter,name));
    let mut rt=start(&approved).unwrap();
    let state=|runtime:&Runtime|runtime.read(|db|{
        let policies=db.query_row("SELECT count(*) FROM policy_versions",[],|r|r.get::<_,i64>(0))?;
        let packs=db.query_row("SELECT count(*) FROM installed_packs",[],|r|r.get::<_,i64>(0))?;
        let assets=db.query_row("SELECT count(*) FROM asset_objects",[],|r|r.get::<_,i64>(0))?;
        Ok((policies,packs,assets))
    }).unwrap();
    assert_eq!(state(&rt),(1,0,0));
    finish(&mut storage_python("deny",letter,name));
    assert_eq!(state(&rt),(1,0,0));
    let (signal,started)=mpsc::channel();let (release,gate)=mpsc::channel();
    let blocker=rt.submit(1,move|_|{signal.send(()).unwrap();gate.recv_timeout(Duration::from_secs(30)).unwrap();Ok(())}).unwrap();
    started.recv_timeout(WAIT).unwrap();
    assert!(!rt.close(Duration::ZERO));
    finish(&mut storage_python("deny",letter,name));
    release.send(()).unwrap();assert_eq!(blocker.wait(WAIT),Ok(()));
    assert!(rt.close(WAIT));
    let mut child=storage_python("positive",letter,name);
    let began=Instant::now();
    while fs::read(root.join("storage.ready")).ok().as_deref()!=Some(b"1"){
        assert!(child.0.try_wait().unwrap().is_none(),"Storage child exited before ready");
        assert!(began.elapsed()<WAIT,"Storage ready timeout");
        thread::sleep(Duration::from_millis(10));
    }
    assert!(matches!(Owner::acquire(&root),Err(RuntimeError::Busy)));
    assert!(matches!(start(&approved),Err(RuntimeError::Busy)));
    fs::write(root.join("storage.release"),b"1").unwrap();
    finish(&mut child);
    let mut rt=start(&approved).unwrap();
    assert_eq!(state(&rt),(2,1,1));
    assert_eq!(rt.read(|db|db.query_row("SELECT state FROM installed_packs",[],|r|r.get::<_,String>(0))),Ok("active".into()));
    assert!(rt.close(WAIT));
    {
        let _owner=Owner::acquire(&root).unwrap();
        let db=Connection::open_with_flags(approved.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        check(&db);
        assert_eq!(Evidence::read(&db).unwrap(),approved.approved);
    }
    assert_eq!(fs::read(root.join(".virtual-learn-owner.lock")).unwrap(),b"0");
}
#[test] #[ignore="requires independent composed Storage fixtures"] fn dc03_storage_owner_a_wal(){storage_exercise(b'A',Journal::Wal,"wal")}
#[test] #[ignore="requires independent composed Storage fixtures"] fn dc03_storage_owner_a_delete(){storage_exercise(b'A',Journal::Delete,"delete")}
#[test] #[ignore="requires independent composed Storage fixtures"] fn dc03_storage_owner_s_wal(){storage_exercise(b'S',Journal::Wal,"wal")}
#[test] #[ignore="requires independent composed Storage fixtures"] fn dc03_storage_owner_s_delete(){storage_exercise(b'S',Journal::Delete,"delete")}
#[test] #[ignore="requires independent composed Storage fixtures"] fn dc03_storage_owner_t_wal(){storage_exercise(b'T',Journal::Wal,"wal")}
#[test] #[ignore="requires independent composed Storage fixtures"] fn dc03_storage_owner_t_delete(){storage_exercise(b'T',Journal::Delete,"delete")}
