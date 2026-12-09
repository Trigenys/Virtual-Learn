//! DC-03 native candidate: one bounded FIFO writer. Internal trusted operations only.
use crate::admission::{Factory, Role};
use rusqlite::Connection;
use std::{
    collections::VecDeque,
    panic::{catch_unwind, AssertUnwindSafe},
    sync::{Arc, Mutex, Condvar, atomic::{AtomicU8, Ordering}, mpsc::{self, Receiver}},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum WriteError { Busy, Closed, InvalidSize, Expired, Cancelled, Admission, Sql, NativeSql(i32), DiskPressure, SpaceUnavailable, Unfinished, Panic, Disconnected, WaitTimeout }
pub(crate) type Result<T> = std::result::Result<T, WriteError>;
type Completion = Box<dyn FnOnce() + Send>;
type Work = Box<dyn FnOnce(&Factory) -> Completion + Send>;
struct Job { bytes: usize, work: Work }
#[derive(Clone,Debug)]
pub(crate) struct Sample { pub queue:Duration, pub service:Duration, pub admission:Duration, pub operation:Duration, pub finish:Duration, pub outcome:Option<WriteError> }
#[derive(Clone,Debug)]
pub(crate) struct Stats { pub pending:usize, pub bytes:usize, pub refused:u64, pub completed:u64, pub samples:Vec<Sample> }
const SAMPLE_LIMIT:usize=128;
struct State { accepting: bool, jobs: usize, bytes: usize, queue: VecDeque<Job>, refused:u64, completed:u64, samples:VecDeque<Sample> }
fn sql_error(error:rusqlite::Error)->WriteError {
    match error { rusqlite::Error::SqliteFailure(e,_)=>WriteError::NativeSql(e.extended_code), _=>WriteError::Sql }
}
struct Shared { state: Mutex<State>, cv: Condvar }
const PENDING:u8=0;
const STARTED:u8=1;
const CANCELLED:u8=2;
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) enum CancelRequest { Accepted, AlreadyAccepted, TooLate }

pub(crate) struct Ticket<T>{receiver:Receiver<Result<T>>,state:Arc<AtomicU8>}
impl<T> Ticket<T> {
    /// Only explicit cancellation before the worker claims the job prevents execution.
    /// The cancelled entry retains its queue reservation until the worker dequeues it.
    pub(crate) fn cancel_pending(&self)->CancelRequest {
        match self.state.compare_exchange(PENDING,CANCELLED,Ordering::AcqRel,Ordering::Acquire){
            Ok(_)=>CancelRequest::Accepted,
            Err(CANCELLED)=>CancelRequest::AlreadyAccepted,
            Err(_)=>CancelRequest::TooLate,
        }
    }
    /// Timeout is not cancellation; a submitted job may have committed.
    pub(crate) fn wait(&self, timeout: Duration) -> Result<T> {
        self.receiver.recv_timeout(timeout).map_err(|e|match e {
            mpsc::RecvTimeoutError::Timeout=>WriteError::WaitTimeout,
            mpsc::RecvTimeoutError::Disconnected=>WriteError::Disconnected,
        })?
    }
}

pub(crate) struct Writer {
    shared: Arc<Shared>, worker: Option<JoinHandle<()>>,
    max_jobs: usize, max_bytes: usize, max_age: Duration,
}
impl Writer {
    pub(crate) fn new(factory: Factory, max_jobs: usize, max_bytes: usize, max_age: Duration) -> Result<Self> {
        if max_jobs==0 || max_bytes==0 || max_age.is_zero() { return Err(WriteError::InvalidSize); }
        let shared=Arc::new(Shared{state:Mutex::new(State{accepting:true,jobs:0,bytes:0,queue:VecDeque::new(),refused:0,completed:0,samples:VecDeque::with_capacity(SAMPLE_LIMIT)}),cv:Condvar::new()});
        let worker_shared=Arc::clone(&shared);
        let worker=thread::Builder::new().name("vl-sqlite-writer".into()).spawn(move|| {
            loop {
                let job={
                    let mut s=worker_shared.state.lock().unwrap();
                    while s.queue.is_empty() && s.accepting { s=worker_shared.cv.wait(s).unwrap(); }
                    match s.queue.pop_front(){Some(j)=>j,None=>break}
                };
                let bytes=job.bytes;
                // User callbacks never run while holding the queue mutex.
                let completion=(job.work)(&factory);
                {
                    let mut s=worker_shared.state.lock().unwrap();
                    s.jobs-=1; s.bytes-=bytes; worker_shared.cv.notify_all();
                }
                // A disconnected receiver may drop a trusted result here.
                let _ = catch_unwind(AssertUnwindSafe(completion));
            }
        }).map_err(|_|WriteError::Closed)?;
        Ok(Self{shared,worker:Some(worker),max_jobs,max_bytes,max_age})
    }
    /// Size is the trusted declared retained payload, not measured RSS or disk reservation.
    pub(crate) fn submit<T,F>(&self, bytes:usize, op:F)->Result<Ticket<T>>
    where T:Send+'static, F:FnOnce(&Connection)->rusqlite::Result<T>+Send+'static {
        self.enqueue(bytes,false,|_|Ok(()),op)
    }
    pub(crate) fn submit_idle<T,F>(&self, op:F)->Result<Ticket<T>>
    where T:Send+'static, F:FnOnce(&Connection)->rusqlite::Result<T>+Send+'static {
        self.enqueue(1,true,|_|Ok(()),op)
    }
    pub(crate) fn submit_guarded<T,F,G>(&self,bytes:usize,guard:G,op:F)->Result<Ticket<T>>
    where T:Send+'static,F:FnOnce(&Connection)->rusqlite::Result<T>+Send+'static,
        G:Fn(&Factory)->Result<()>+Send+'static {
        self.enqueue(bytes,false,guard,op)
    }
    pub(crate) fn stats(&self)->Stats {
        let s=self.shared.state.lock().unwrap();
        Stats{pending:s.jobs,bytes:s.bytes,refused:s.refused,completed:s.completed,samples:s.samples.iter().cloned().collect()}
    }
    fn enqueue<T,F,G>(&self,bytes:usize,idle_only:bool,guard:G,op:F)->Result<Ticket<T>>
    where T:Send+'static, F:FnOnce(&Connection)->rusqlite::Result<T>+Send+'static,
        G:Fn(&Factory)->Result<()>+Send+'static {
        if bytes==0 { return Err(WriteError::InvalidSize); }
        let mut s=self.shared.state.lock().unwrap();
        if !s.accepting || self.worker.as_ref().is_none_or(|w|w.is_finished()) { return Err(WriteError::Closed); }
        if idle_only && s.jobs!=0 { s.refused=s.refused.saturating_add(1);return Err(WriteError::Busy); }
        if s.jobs>=self.max_jobs || bytes>self.max_bytes.saturating_sub(s.bytes) { s.refused=s.refused.saturating_add(1);return Err(WriteError::Busy); }
        let (tx,rx)=mpsc::channel();
        let state=Arc::new(AtomicU8::new(PENDING));
        let worker_state=Arc::clone(&state);
        let accepted=Instant::now();
        let age=self.max_age;
        let metrics=Arc::clone(&self.shared);
        let work:Work=Box::new(move|factory| {
            let start=Instant::now();
            let (mut admission,mut operation,mut finish)=(Duration::ZERO,Duration::ZERO,Duration::ZERO);
            let result=catch_unwind(AssertUnwindSafe(|| {
                // Linearization point: either cancellation wins or the worker
                // claims admission. Never invoke guard, open or callback if cancelled.
                match worker_state.compare_exchange(PENDING,STARTED,Ordering::AcqRel,Ordering::Acquire){
                    Ok(_)=>{},
                    Err(CANCELLED)=>return Err(WriteError::Cancelled),
                    Err(_)=>return Err(WriteError::Panic),
                }
                if accepted.elapsed()>=age { return Err(WriteError::Expired); }
                guard(factory)?;
                let db=factory.open(Role::Writer).map_err(|e|match e {
                    crate::admission::AdmissionError::Sql(e)=>sql_error(e),
                    _=>WriteError::Admission
                })?;
                guard(factory)?;
                if accepted.elapsed()>=age { return Err(WriteError::Expired); }
                admission=start.elapsed();
                let op_start=Instant::now();
                let result=op(&db);
                operation=op_start.elapsed();
                if !db.is_autocommit() {
                    // Explicit rollback before reporting; drop also closes on panic.
                    db.execute_batch("ROLLBACK").map_err(sql_error)?;
                    return match result { Err(e)=>Err(sql_error(e)), Ok(_)=>Err(WriteError::Unfinished) };
                }
                let value=result.map_err(sql_error)?;
                let closing=Instant::now();
                let closed=db.close().map_err(|(_,e)|sql_error(e));
                finish=closing.elapsed();
                closed?;
                Ok(value)
            })).unwrap_or(Err(WriteError::Panic));
            {
                let mut s=metrics.state.lock().unwrap();
                s.completed=s.completed.saturating_add(1);
                if s.samples.len()==SAMPLE_LIMIT{s.samples.pop_front();}
                s.samples.push_back(Sample{queue:start.duration_since(accepted),service:start.elapsed(),admission,operation,finish,outcome:result.as_ref().err().cloned()});
            }
            Box::new(move||{let _=tx.send(result);})
        });
        s.jobs+=1; s.bytes+=bytes; s.queue.push_back(Job{bytes,work});
        self.shared.cv.notify_one();
        Ok(Ticket{receiver:rx,state})
    }
    pub(crate) fn close(&mut self, timeout:Duration)->bool {
        let start=Instant::now();
        let mut s=self.shared.state.lock().unwrap();
        s.accepting=false; self.shared.cv.notify_all();
        while s.jobs!=0 {
            let Some(left)=timeout.checked_sub(start.elapsed()) else{return false};
            let (next,timed)=self.shared.cv.wait_timeout(s,left).unwrap();s=next;
            if timed.timed_out() && s.jobs!=0{return false;}
        }
        drop(s);
        while self.worker.as_ref().is_some_and(|w|!w.is_finished()) {
            if start.elapsed()>=timeout {return false;}
            thread::sleep(Duration::from_millis(1));
        }
        self.worker.take().is_none_or(|w|w.join().is_ok())
    }
}
impl Drop for Writer {
    fn drop(&mut self) {
        // Never detach a live owner. Explicit bounded close is the normal path;
        // drop drains accepted trusted work (can block if an operation stalls).
        {let mut s=self.shared.state.lock().unwrap();s.accepting=false;self.shared.cv.notify_all();}
        if let Some(w)=self.worker.take(){let _=w.join();}
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::admission::{Journal, tests::Fixture};
    const WAIT:Duration=Duration::from_secs(5);
    #[test] fn fifo_capacity_and_drain() {
        let f=Fixture::new();let factory=f.factory(Journal::Wal);
        let mut w=Writer::new(factory.clone(),2,10,WAIT).unwrap();
        let (started_rx,started_tx)=(mpsc::channel::<()>(),mpsc::channel::<()>());
        let (signal,started)=started_rx;let (release,gate)=started_tx;
        let first=w.submit(6,move|db|{signal.send(()).unwrap();gate.recv().unwrap();db.execute("INSERT INTO items VALUES(1,X'01')",[])}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        assert!(matches!(w.submit(5,|_|Ok(())),Err(WriteError::Busy)));
        let second=w.submit(4,|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))).unwrap();
        assert!(matches!(w.submit(1,|_|Ok(())),Err(WriteError::Busy)));
        assert!(!w.close(Duration::ZERO));
        assert!(matches!(w.submit(1,|_|Ok(())),Err(WriteError::Closed)));
        release.send(()).unwrap();
        assert_eq!(first.wait(WAIT),Ok(1));assert_eq!(second.wait(WAIT),Ok(1));
        assert!(w.close(WAIT));
    }
    #[test] fn panic_and_unfinished_rollback() {
        let f=Fixture::new();let factory=f.factory(Journal::Delete);
        let mut w=Writer::new(factory,2,100,WAIT).unwrap();
        let a=w.submit(1,|db|{db.execute_batch("BEGIN; INSERT INTO items VALUES(1,X'01');")?;panic!("test failure"); #[allow(unreachable_code)] Ok(())}).unwrap();
        assert_eq!(a.wait(WAIT),Err(WriteError::Panic));
        let b=w.submit(1,|db|db.execute_batch("BEGIN; INSERT INTO items VALUES(2,X'02');")).unwrap();
        assert_eq!(b.wait(WAIT),Err(WriteError::Unfinished));
        let c=w.submit(1,|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))).unwrap();
        assert_eq!(c.wait(WAIT),Ok(0));assert!(w.close(WAIT));
    }
    #[test] fn pending_cancel_reserves_capacity_and_never_admits(){
        use std::sync::atomic::AtomicUsize;
        let f=Fixture::new();let mut w=Writer::new(f.factory(Journal::Wal),2,8,WAIT).unwrap();
        let (signal,started)=mpsc::channel();let (release,gate)=mpsc::channel();
        let a=w.submit(4,move|_|{signal.send(()).unwrap();gate.recv().unwrap();Ok(())}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        let calls=Arc::new(AtomicUsize::new(0));
        let guard_calls=Arc::clone(&calls);let op_calls=Arc::clone(&calls);
        let b=w.submit_guarded(4,move|_|{guard_calls.fetch_add(1,Ordering::SeqCst);Ok(())},
            move|db|{op_calls.fetch_add(1,Ordering::SeqCst);db.execute("INSERT INTO items VALUES(1,X'01')",[])}).unwrap();
        assert_eq!(b.wait(Duration::ZERO),Err(WriteError::WaitTimeout));
        assert_eq!(b.cancel_pending(),CancelRequest::Accepted);
        assert_eq!(b.cancel_pending(),CancelRequest::AlreadyAccepted);
        assert_eq!(a.cancel_pending(),CancelRequest::TooLate);
        assert_eq!(w.stats().pending,2);
        assert_eq!(w.stats().bytes,8);
        assert!(matches!(w.submit(1,|_|Ok(())),Err(WriteError::Busy)));
        assert!(!w.close(Duration::ZERO));
        release.send(()).unwrap();
        assert_eq!(a.wait(WAIT),Ok(()));assert_eq!(b.wait(WAIT),Err(WriteError::Cancelled));
        assert_eq!(calls.load(Ordering::SeqCst),0);
        let s=w.stats();assert_eq!((s.pending,s.bytes),(0,0));
        assert!(s.samples.iter().any(|x|x.outcome==Some(WriteError::Cancelled)));
        assert!(w.close(WAIT));
    }
    #[test] fn timeout_and_drop_do_not_cancel(){
        let f=Fixture::new();let mut w=Writer::new(f.factory(Journal::Delete),3,8,WAIT).unwrap();
        let (signal,started)=mpsc::channel();let (release,gate)=mpsc::channel();
        let a=w.submit(1,move|_|{signal.send(()).unwrap();gate.recv().unwrap();Ok(())}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        let b=w.submit(1,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap();
        assert_eq!(b.wait(Duration::ZERO),Err(WriteError::WaitTimeout));
        drop(b);
        let c=w.submit(1,|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))).unwrap();
        release.send(()).unwrap();assert_eq!(a.wait(WAIT),Ok(()));assert_eq!(c.wait(WAIT),Ok(1));
        assert_eq!(c.cancel_pending(),CancelRequest::TooLate);
        assert!(w.close(WAIT));
    }
    #[test] fn expires_without_starting() {
        let f=Fixture::new();let mut w=Writer::new(f.factory(Journal::Wal),2,8,Duration::from_millis(500)).unwrap();
        let (signal,started)=mpsc::channel();let (release,gate)=mpsc::channel();
        let a=w.submit(1,move|_|{signal.send(()).unwrap();gate.recv().unwrap();Ok(())}).unwrap();
        started.recv_timeout(WAIT).unwrap();
        let b=w.submit(1,|db|db.execute("INSERT INTO items VALUES(1,X'01')",[])).unwrap();
        thread::sleep(Duration::from_millis(550));release.send(()).unwrap();
        assert_eq!(a.wait(WAIT),Ok(()));assert_eq!(b.wait(WAIT),Err(WriteError::Expired));
        assert!(w.close(WAIT));
    }
}
