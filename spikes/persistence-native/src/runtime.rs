//! DC-03 Rust candidate: ownership, bounded readers, deadline and passive checkpoint.
use crate::{admission::{Factory, Role, Journal},scheduler::{Writer, Ticket, WriteError, Stats},pressure::{Policy,Pressure}};
use rusqlite::Connection;
use libsqlite3_sys as sys;
use std::{fs::{self, File, OpenOptions, TryLockError},path::Path,
    sync::atomic::{AtomicUsize,Ordering},time::{Duration,Instant}};

#[cfg(unix)]
fn effective_uid()->u32 {
    unsafe extern "C" { fn geteuid()->u32; }
    // SAFETY: POSIX geteuid takes no parameters and returns the effective UID.
    unsafe { geteuid() }
}


#[cfg(unix)]
fn validate_parents(root:&Path)->Result<()> {
    use std::os::unix::fs::MetadataExt;
    let uid=effective_uid();
    let mut child=root;
    for parent in root.ancestors().skip(1) {
        if parent.as_os_str().is_empty(){continue}
        let p=safe_metadata(parent)?;
        let c=safe_metadata(child)?;
        // Trust only root/current UID. Sticky shared directories (e.g. /tmp)
        // protect entries owned by root/current UID from other unprivileged UIDs.
        if !p.is_dir()||!(p.uid()==0||p.uid()==uid)||!(c.uid()==0||c.uid()==uid)
            || (p.mode()&0o022!=0 && p.mode()&0o1000==0) {return Err(RuntimeError::Security)}
        child=parent;
    }
    Ok(())
}

const MARKER:&str=".virtual-learn-owner.lock";
#[derive(Debug,PartialEq,Eq)]
pub(crate) enum RuntimeError { Busy, Closed, Invalid, Path, Lock, Security, Admission, Deadline, Sql, Unfinished, Write(WriteError) }
type Result<T>=std::result::Result<T,RuntimeError>;
impl From<WriteError> for RuntimeError { fn from(e:WriteError)->Self{Self::Write(e)} }

fn safe_metadata(path:&Path)->Result<fs::Metadata>{
    let m=fs::symlink_metadata(path).map_err(|_|RuntimeError::Path)?;
    if m.file_type().is_symlink(){return Err(RuntimeError::Path)}
    #[cfg(windows)] {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes()&0x400!=0 {return Err(RuntimeError::Path)}
    }
    Ok(m)
}

/// Trusted, pre-provisioned installation only; no creation or deletion of marker.
pub(crate) struct Owner { _file:File, #[cfg(windows)] _root:File, #[cfg(windows)] _parents:Vec<File> }
impl Owner {
    pub(crate) fn acquire(root:&Path)->Result<Self>{
        if !root.is_absolute(){return Err(RuntimeError::Path)}
        for p in root.ancestors(){if !p.as_os_str().is_empty(){safe_metadata(p)?;}}
        #[cfg(unix)] validate_parents(root)?;
        #[cfg(windows)] let parents=crate::windows_security::pin_parents(root)?;
        let root_meta=safe_metadata(root)?;
        if !root_meta.is_dir(){return Err(RuntimeError::Path)}
        #[cfg(windows)] let root_handle=crate::windows_security::pin_root(root)?;
        let marker=root.join(MARKER);
        let before=safe_metadata(&marker)?;
        if !before.is_file() || before.len()!=1 {return Err(RuntimeError::Path)}
        #[cfg(unix)] {
            use std::os::unix::fs::MetadataExt;
            if root_meta.mode()&0o077!=0 || before.mode()&0o077!=0 || before.nlink()!=1
                || root_meta.uid()!=before.uid() || root_meta.uid()!=effective_uid(){return Err(RuntimeError::Path)}
        }
        let mut options=OpenOptions::new();options.read(true).write(true);
        #[cfg(windows)] crate::windows_security::marker_options(&mut options);
        #[cfg(all(target_os="linux",target_arch="x86_64"))] {use std::os::unix::fs::OpenOptionsExt; options.custom_flags(0x20000|0x800);}
        let file=options.open(&marker).map_err(|_|RuntimeError::Lock)?;
        match file.try_lock(){
            Ok(())=>{},
            Err(TryLockError::WouldBlock)=>return Err(RuntimeError::Busy),
            Err(TryLockError::Error(_))=>return Err(RuntimeError::Lock),
        }
        let after=safe_metadata(&marker)?;
        let held=file.metadata().map_err(|_|RuntimeError::Lock)?;
        if !after.is_file()||after.len()!=1||!held.is_file()||held.len()!=1{return Err(RuntimeError::Path)}
        #[cfg(unix)] {
            use std::os::unix::fs::MetadataExt;
            if before.dev()!=held.dev()||before.ino()!=held.ino()||after.dev()!=held.dev()
                ||after.ino()!=held.ino()||held.nlink()!=1||held.uid()!=effective_uid()||held.mode()&0o077!=0{return Err(RuntimeError::Path)}
        }
        #[cfg(windows)] crate::windows_security::check_marker(&root_handle,&file,&marker)?;
        Ok(Self{_file:file,#[cfg(windows)] _root:root_handle,#[cfg(windows)] _parents:parents})
    }
}
struct ReaderPermit<'a>(&'a AtomicUsize);
impl Drop for ReaderPermit<'_>{fn drop(&mut self){self.0.fetch_sub(1,Ordering::AcqRel);}}
struct ReadClock { start:Instant, budget:Duration }
unsafe extern "C" fn interrupt(ctx:*mut std::ffi::c_void)->i32{
    // SAFETY: context belongs to a Box<ReadClock> alive until handler cleared.
    let clock=unsafe{&*(ctx.cast::<ReadClock>())};
    i32::from(clock.start.elapsed()>=clock.budget)
}
struct Progress<'a>{db:&'a Connection,clock:Box<ReadClock>}
impl<'a> Progress<'a>{
    fn new(db:&'a Connection,start:Instant,budget:Duration)->Self{
        let mut clock=Box::new(ReadClock{start,budget});
        // SAFETY: owned stable box, connection local to reader; Drop uninstalls first.
        unsafe{sys::sqlite3_progress_handler(db.handle(),100,Some(interrupt),(&mut *clock as *mut ReadClock).cast())};
        Self{db,clock}
    }
    fn expired(&self)->bool{self.clock.start.elapsed()>=self.clock.budget}
}
impl Drop for Progress<'_>{fn drop(&mut self){unsafe{sys::sqlite3_progress_handler(self.db.handle(),0,None,std::ptr::null_mut())};}}

#[derive(Debug,PartialEq,Eq)]
pub(crate) enum Checkpoint { NotWal, Unavailable, Frames{busy:bool,log:i32,copied:i32} }
pub(crate) struct Runtime {
    // Drop order matters: writer drains before owner is released.
    writer:Writer, owner:Option<Owner>, factory:Factory,
    readers:AtomicUsize, max_readers:usize, read_budget:Duration, accepting:bool, pressure:Policy,
}
impl Runtime{
    pub(crate) fn new(factory:Factory,max_jobs:usize,max_bytes:usize,max_age:Duration,
        max_readers:usize,read_budget:Duration)->Result<Self>{
        // Candidate defaults only; not a ratified product quota.
        let policy=Policy::new(16*1024*1024,32*1024*1024,Duration::from_secs(30))?;
        Self::with_policy(factory,max_jobs,max_bytes,max_age,max_readers,read_budget,policy)
    }
    pub(crate) fn with_policy(factory:Factory,max_jobs:usize,max_bytes:usize,max_age:Duration,
        max_readers:usize,read_budget:Duration,pressure:Policy)->Result<Self>{
        if max_readers==0||read_budget.is_zero(){return Err(RuntimeError::Invalid)}
        let owner=Owner::acquire(&factory.installation.root)?;
        // Recover hot journals and validate identity under exclusive ownership,
        // before any read-only lease can see the installation.
        let db=factory.open(Role::Writer).map_err(|e|match e{
            crate::admission::AdmissionError::Sql(rusqlite::Error::SqliteFailure(code,_))=>RuntimeError::Write(WriteError::NativeSql(code.extended_code)),
            _=>RuntimeError::Admission
        })?;
        db.close().map_err(|_|RuntimeError::Sql)?;
        let writer=Writer::new(factory.clone(),max_jobs,max_bytes,max_age)?;
        Ok(Self{writer,owner:Some(owner),factory,readers:AtomicUsize::new(0),max_readers,read_budget,accepting:true,pressure})
    }
    pub(crate) fn submit<T,F>(&self,bytes:usize,op:F)->Result<Ticket<T>>
    where T:Send+'static,F:FnOnce(&Connection)->rusqlite::Result<T>+Send+'static{
        if !self.accepting{return Err(RuntimeError::Closed)}
        self.submit_estimated(bytes,u64::try_from(bytes).map_err(|_|RuntimeError::Invalid)?,op)
    }
    pub(crate) fn submit_estimated<T,F>(&self,bytes:usize,estimated_growth:u64,op:F)->Result<Ticket<T>>
    where T:Send+'static,F:FnOnce(&Connection)->rusqlite::Result<T>+Send+'static{
        if !self.accepting{return Err(RuntimeError::Closed)}
        let pressure=self.pressure.clone();
        Ok(self.writer.submit_guarded(bytes,move|factory|{
            let path=factory.installation.path().map_err(|_|WriteError::Admission)?;
            pressure.admit(&path,estimated_growth)
        },op)?)
    }
    pub(crate) fn stats(&self)->Stats{self.writer.stats()}
    pub(crate) fn pressure(&self)->Result<Pressure>{
        let path=self.factory.installation.path().map_err(|_|RuntimeError::Path)?;
        Ok(self.pressure.snapshot(&path)?)
    }
    pub(crate) fn maintenance_tick(&self)->Result<Option<Ticket<Checkpoint>>>{
        if !self.accepting{return Err(RuntimeError::Closed)}
        if !matches!(self.factory.installation.journal,Journal::Wal){return Ok(None)}
        let path=self.factory.installation.path().map_err(|_|RuntimeError::Path)?;
        if !self.pressure.due(&path)?{return Ok(None)}
        match self.checkpoint(){
            Ok(ticket)=>Ok(Some(ticket)),
            Err(RuntimeError::Write(WriteError::Busy))=>Ok(None),
            Err(e)=>Err(e)
        }
    }
    pub(crate) fn read<T,F>(&self,op:F)->Result<T> where T:'static,F:FnOnce(&Connection)->rusqlite::Result<T>{
        if !self.accepting{return Err(RuntimeError::Closed)}
        self.readers.fetch_update(Ordering::AcqRel,Ordering::Acquire,|n|(n<self.max_readers).then(||n+1)).map_err(|_|RuntimeError::Busy)?;
        let _permit=ReaderPermit(&self.readers);
        let start=Instant::now();
        let db=self.factory.open(Role::Reader).map_err(|_|RuntimeError::Admission)?;
        if start.elapsed()>=self.read_budget{return Err(RuntimeError::Deadline)}
        let progress=Progress::new(&db,start,self.read_budget);
        let result=op(&db);
        let expired=progress.expired();
        drop(progress);
        if !db.is_autocommit(){db.execute_batch("ROLLBACK").map_err(|_|RuntimeError::Sql)?;return Err(RuntimeError::Unfinished)}
        if expired{return Err(RuntimeError::Deadline)}
        let value=result.map_err(|_|RuntimeError::Sql)?;
        db.close().map_err(|_|RuntimeError::Sql)?;
        Ok(value)
    }
    pub(crate) fn checkpoint(&self)->Result<Ticket<Checkpoint>>{
        if !self.accepting{return Err(RuntimeError::Closed)}
        let wal=matches!(self.factory.installation.journal,Journal::Wal);
        Ok(self.writer.submit_idle(move|db|{
            if !wal{return Ok(Checkpoint::NotWal)}
            let(mut log,mut copied)=(-1,-1);
            // Narrow native operation; no general PRAGMA or authorizer bypass exposed.
            let rc=unsafe{sys::sqlite3_wal_checkpoint_v2(db.handle(),c"main".as_ptr(),sys::SQLITE_CHECKPOINT_PASSIVE,&mut log,&mut copied)};
            if rc!=sys::SQLITE_OK&&rc!=sys::SQLITE_BUSY{return Err(rusqlite::Error::SqliteFailure(sys::Error::new(rc),None))}
            if log<0||copied<0{return Ok(Checkpoint::Unavailable)}
            if copied>log{return Err(rusqlite::Error::InvalidQuery)}
            Ok(Checkpoint::Frames{busy:rc==sys::SQLITE_BUSY,log,copied})
        })?)
    }
    pub(crate) fn close(&mut self,timeout:Duration)->bool{
        self.accepting=false;
        // A live read borrows self, so safe Rust excludes concurrent &mut close.
        if self.readers.load(Ordering::Acquire)!=0||!self.writer.close(timeout){return false}
        self.owner.take();true
    }
}
#[cfg(test)]
pub(crate) mod tests{
    use super::*;
    use crate::admission::{tests::Fixture,Journal};
    use std::{sync::mpsc,thread};
    const WAIT:Duration=Duration::from_secs(8);
    pub(crate) fn provision(f:&Fixture){
        #[cfg(windows)] crate::windows_security::tests::provision_root(&f.root);
        fs::write(f.root.join(MARKER),b"0").unwrap();
        #[cfg(unix)] {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&f.root,fs::Permissions::from_mode(0o700)).unwrap();
            fs::set_permissions(f.root.join(MARKER),fs::Permissions::from_mode(0o600)).unwrap();
        }
    }
    fn make(f:&Fixture,j:Journal)->Runtime{
        let factory=f.factory(j);provision(f);
        Runtime::new(factory,3,1024,WAIT,1,Duration::from_secs(1)).unwrap()
    }
    #[test]fn stable_exclusive_owner_and_drain(){
        let f=Fixture::new();let mut rt=make(&f,Journal::Wal);
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Busy)));
        let(s,started)=mpsc::channel();let(release,g)=mpsc::channel();
        let a=rt.submit(1,move|_|{s.send(()).unwrap();g.recv_timeout(WAIT).unwrap();Ok(())}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        assert!(!rt.close(Duration::ZERO));
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Busy)));
        release.send(()).unwrap();assert_eq!(a.wait(WAIT),Ok(()));
        assert!(rt.close(WAIT));let owner=Owner::acquire(&f.root).unwrap();drop(owner);
        assert_eq!(fs::read(f.root.join(MARKER)).unwrap(),b"0");
    }
    #[test]fn readers_bounded_and_deadline(){
        let f=Fixture::new();let mut rt=make(&f,Journal::Wal);
        thread::scope(|s|{
            let(tx,rx)=mpsc::channel();let(release,gate)=mpsc::channel();
            let r=&rt;
            let reader=s.spawn(move||r.read(|_|{tx.send(()).unwrap();gate.recv_timeout(WAIT).unwrap();Ok(())}));
            rx.recv_timeout(WAIT).unwrap();
            assert!(matches!(rt.read(|_|Ok(())),Err(RuntimeError::Busy)));
            release.send(()).unwrap();assert!(reader.join().unwrap().is_ok());
        });
        let result=rt.read(|db|db.query_row("WITH RECURSIVE seq(x) AS (VALUES(0) UNION ALL SELECT x+1 FROM seq WHERE x<100000000) SELECT sum(x) FROM seq",[],|r|r.get::<_,i64>(0)));
        assert_eq!(result,Err(RuntimeError::Deadline));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))),Ok(0));
        assert!(rt.close(WAIT));
    }
    #[test]fn passive_checkpoint_and_delete_unchanged(){
        for j in [Journal::Wal,Journal::Delete]{
            let f=Fixture::new();let mut rt=make(&f,j);
            // Pin a connection so WAL lifetime spans multiple writer leases.
            let pin=rt.factory.open(Role::Reader).unwrap();
            rt.submit(32,|db|db.execute("INSERT INTO items VALUES(1,zeroblob(4096))",[])).unwrap().wait(WAIT).unwrap();
            let report=rt.checkpoint().unwrap().wait(WAIT).unwrap();
            match j{Journal::Delete=>assert_eq!(report,Checkpoint::NotWal),Journal::Wal=>assert!(matches!(report,Checkpoint::Frames{log,copied,..} if log>=copied&&copied>=0))}
            drop(pin);assert!(rt.close(WAIT));
        }
    }
    #[test]fn missing_marker_refused(){
        // Isolate the marker contract from root admission: on Windows a newly
        // created fixture may inherit ACLs that must be refused before the
        // marker is inspected. Use the same private fixture as other tests.
        let f=Fixture::new();provision(&f);
        let marker=f.root.join(MARKER);
        drop(Owner::acquire(&f.root).expect("valid provisioned fixture"));
        fs::remove_file(&marker).unwrap();
        let absent=Owner::acquire(&f.root);
        assert!(matches!(&absent,Err(RuntimeError::Path)),"absent marker: {:?}",absent.as_ref().err());
        assert!(!marker.exists(),"admission must not create a marker");
        provision(&f);fs::write(&marker,b"").unwrap();
        let empty=Owner::acquire(&f.root);
        assert!(matches!(&empty,Err(RuntimeError::Path)),"empty marker: {:?}",empty.as_ref().err());
        assert_eq!(fs::metadata(&marker).unwrap().len(),0);
        provision(&f);
        drop(Owner::acquire(&f.root).expect("valid marker restored"));
    }
    #[test]fn timeout_does_not_discard_ticket(){
        let f=Fixture::new();let mut rt=make(&f,Journal::Delete);
        let(s,started)=mpsc::channel();let(release,g)=mpsc::channel();
        let a=rt.submit(1,move|db|{s.send(()).unwrap();g.recv_timeout(WAIT).unwrap();db.execute("INSERT INTO items VALUES(1,X'01')",[])}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        assert_eq!(a.wait(Duration::ZERO),Err(WriteError::WaitTimeout));
        assert!(matches!(rt.checkpoint(),Err(RuntimeError::Write(WriteError::Busy))));
        release.send(()).unwrap();assert_eq!(a.wait(WAIT),Ok(1));assert!(rt.close(WAIT));
    }

    #[test]fn python_byte_lock_interoperates(){
        let f=Fixture::new();provision(&f);
        let script=r#"import os,sys
with open(sys.argv[1],'r+b') as f:
    try:
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        sys.exit(42)
"#;
        let check=||std::process::Command::new("python").args(["-c",script]).arg(f.root.join(MARKER)).status().unwrap().code();
        let owner=Owner::acquire(&f.root).unwrap();
        assert_eq!(check(),Some(42));drop(owner);
        assert_eq!(check(),Some(0));
    }
    #[test]fn pinned_wal_snapshot_recovers(){
        let f=Fixture::new();let mut rt=make(&f,Journal::Wal);
        let pin=rt.factory.open(Role::Reader).unwrap();
        let keeper=rt.factory.open(Role::Reader).unwrap();
        pin.execute_batch("BEGIN").unwrap();
        assert_eq!(pin.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0)).unwrap(),0);
        for id in 1..=12{
            rt.submit(32,move|db|db.execute("INSERT INTO items VALUES(?1,zeroblob(4096))",[id])).unwrap().wait(WAIT).unwrap();
        }
        let blocked=rt.checkpoint().unwrap().wait(WAIT).unwrap();
        assert!(matches!(blocked,Checkpoint::Frames{log,copied,..} if log>copied&&copied>=0),"{blocked:?}");
        assert_eq!(pin.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0)).unwrap(),0);
        pin.execute_batch("ROLLBACK").unwrap();drop(pin);
        let recovered=rt.checkpoint().unwrap().wait(WAIT).unwrap();
        assert!(matches!(recovered,Checkpoint::Frames{log,copied,..} if log==copied&&log>0),"{recovered:?}");
        drop(keeper);
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))),Ok(12));
        assert!(rt.close(WAIT));
    }

    #[test]fn pressure_refuses_queued_write_and_recovers(){
        use std::sync::{Arc,atomic::AtomicU64};
        let f=Fixture::new();let factory=f.factory(Journal::Wal);provision(&f);
        let free=Arc::new(AtomicU64::new(1000));let value=free.clone();
        let policy=Policy::new(100,50,Duration::from_secs(60)).unwrap().with_probe(move|_|Ok(value.load(Ordering::Acquire)));
        let mut rt=Runtime::with_policy(factory,3,1024,WAIT,1,WAIT,policy).unwrap();
        let(s,started)=mpsc::channel();let(release,g)=mpsc::channel();
        let first=rt.submit(1,move|_|{s.send(()).unwrap();g.recv_timeout(WAIT).unwrap();Ok(())}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        let queued=rt.submit_estimated(1,20,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap();
        free.store(119,Ordering::Release);release.send(()).unwrap();
        assert_eq!(first.wait(WAIT),Ok(()));assert_eq!(queued.wait(WAIT),Err(WriteError::DiskPressure));
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))),Ok(0));
        free.store(99,Ordering::Release);
        let maintenance=rt.maintenance_tick().unwrap().expect("low-space maintenance");
        maintenance.wait(WAIT).unwrap();assert!(rt.maintenance_tick().unwrap().is_none());
        free.store(1000,Ordering::Release);
        assert_eq!(rt.submit_estimated(1,20,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap().wait(WAIT),Ok(1));
        let stats=rt.stats();assert_eq!(stats.completed,4);
        assert!(stats.samples.iter().any(|s|s.outcome==Some(WriteError::DiskPressure)));
        assert!(rt.close(WAIT));
    }
    #[test]fn sqlite_full_preserved_and_transaction_rolled_back(){
        let f=Fixture::new();let mut rt=make(&f,Journal::Delete);
        // Fixture-only page ceiling forces actual SQLITE_FULL without filling host storage.
        let result=rt.submit(1,|db|{
            let count:i64=db.query_row("PRAGMA page_count",[],|r|r.get(0)).or_else(|_|{
                // Read-only authorizer does not expose page_count; fixture may temporarily remove it.
                unsafe{sys::sqlite3_set_authorizer(db.handle(),None,std::ptr::null_mut());}
                db.query_row("PRAGMA page_count",[],|r|r.get(0))
            })?;
            db.pragma_update(None,"max_page_count",count)?;
            db.execute_batch("BEGIN IMMEDIATE; INSERT INTO items VALUES(1,zeroblob(1000000)); COMMIT;")
        }).unwrap().wait(WAIT);
        assert!(matches!(result,Err(WriteError::NativeSql(code)) if code&255==sys::SQLITE_FULL),"{result:?}");
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))),Ok(0));
        assert!(rt.close(WAIT));
    }
    #[test]fn samples_stay_bounded(){
        let f=Fixture::new();let mut rt=make(&f,Journal::Delete);
        for _ in 0..140 {rt.submit(1,|_|Ok(())).unwrap().wait(WAIT).unwrap();}
        let stats=rt.stats();assert_eq!(stats.completed,140);assert_eq!(stats.samples.len(),128);
        assert_eq!(stats.pending,0);assert_eq!(stats.bytes,0);
        assert!(rt.close(WAIT));
    }

    #[cfg(unix)]
    #[test]fn untrusted_writable_parent_refused(){
        use std::os::unix::fs::PermissionsExt;
        let f=Fixture::new();
        let root=f.root.join("installation");
        fs::create_dir(&root).unwrap();
        fs::set_permissions(&root,fs::Permissions::from_mode(0o700)).unwrap();
        let marker=root.join(MARKER);fs::write(&marker,b"0").unwrap();
        fs::set_permissions(marker,fs::Permissions::from_mode(0o600)).unwrap();
        fs::set_permissions(&f.root,fs::Permissions::from_mode(0o777)).unwrap();
        assert!(matches!(Owner::acquire(&root),Err(RuntimeError::Security)));
        fs::set_permissions(&f.root,fs::Permissions::from_mode(0o1777)).unwrap();
        drop(Owner::acquire(&root).unwrap());
    }
}

#[cfg(test)]
#[path="maintenance_interop.rs"]
mod maintenance_interop;
