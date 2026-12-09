//! DC-04 candidate: transaction boundary over the existing DC-03 writer.
//! Trusted internal callbacks only; no engine ABI, scheduler or SQL exposure.
use crate::{runtime::{Runtime, RuntimeError}, scheduler::{Ticket, WriteError, CancelRequest}};
use rusqlite::{Connection, Error, ErrorCode, Transaction, TransactionBehavior};
use std::time::Duration;

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Decision<T> { Commit(T), Conflict }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum SqlFailure { Native(i32), Other }
impl From<&Error> for SqlFailure {
    fn from(error:&Error)->Self {
        match error { Error::SqliteFailure(code,_)=>Self::Native(code.extended_code), _=>Self::Other }
    }
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Phase { Callback, Commit, Conflict, Boundary }

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Outcome<T> {
    Committed(T),
    Conflict,
    // No callback was called. An existing outer transaction is not ours.
    Rejected { attempts:u8, error:SqlFailure },
    // Explicit ROLLBACK succeeded on our still-active transaction.
    RolledBack { phase:Phase, error:SqlFailure },
    // No proof of rollback: transaction already ended or rollback failed.
    // Never equate this with a safe replay.
    Uncertain { phase:Phase, error:Option<SqlFailure>, rollback_error:Option<SqlFailure> },
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Observation<T> {
    Finished(Outcome<T>),
    Pending,
    NotStarted(WriteError),
    Unknown(WriteError),
}

pub(crate) struct TransactionTicket<T>(Ticket<Outcome<T>>);
impl<T> TransactionTicket<T> {
    pub(crate) fn cancel_pending(&self)->CancelRequest { self.0.cancel_pending() }
    /// Pending is not cancellation; a completed result is consumed once.
    pub(crate) fn wait(&self,timeout:Duration)->Observation<T> {
        match self.0.wait(timeout) {
            Ok(outcome)=>Observation::Finished(outcome),
            Err(WriteError::WaitTimeout)=>Observation::Pending,
            Err(e @ (WriteError::Cancelled|WriteError::Expired|WriteError::Admission|WriteError::DiskPressure|WriteError::SpaceUnavailable))=>Observation::NotStarted(e),
            // SQL can originate at open or at close, including after commit.
            // Panic, disconnect and unfinished cleanup do not prove rollback.
            Err(e)=>Observation::Unknown(e),
        }
    }
}

fn busy(e: &Error) -> bool {
    matches!(e, Error::SqliteFailure(code, _) if code.code == ErrorCode::DatabaseBusy)
}

fn rollback<T>(tx:Transaction<'_>,phase:Phase,error:Option<SqlFailure>)->Outcome<T> {
    if tx.is_autocommit() {
        return Outcome::Uncertain{phase,error,rollback_error:None}
    }
    match tx.rollback() {
        Ok(())=>match error {
            Some(error)=>Outcome::RolledBack{phase,error},
            None=>Outcome::Conflict,
        },
        Err(e)=>Outcome::Uncertain{phase,error,rollback_error:Some((&e).into())},
    }
}

// Factory's existing 3s busy_timeout applies to each BEGIN. Two attempts
// maximum; this is not a wall-clock deadline or permission to replay a write.
fn run<T,F>(db: &Connection, op: F) -> Outcome<T>
where F: FnOnce(&Transaction<'_>) -> rusqlite::Result<Decision<T>> {
    if !db.is_autocommit() { return Outcome::Rejected{attempts:0,error:SqlFailure::Other}; }
    let mut attempts=1;
    let tx = match Transaction::new_unchecked(db, TransactionBehavior::Immediate) {
        Err(e) if busy(&e) && db.is_autocommit() => {
            attempts=2;
            Transaction::new_unchecked(db, TransactionBehavior::Immediate)
        }
        other => other,
    };
    let tx=match tx {
        Ok(tx)=>tx,
        Err(e)=>return Outcome::Rejected{attempts,error:(&e).into()},
    };
    // Never replay op, including on a failed commit or ticket wait timeout.
    // Callback contract: SQL-only, no BEGIN/COMMIT/ROLLBACK or external effects.
    match op(&tx) {
        Ok(Decision::Commit(value)) => {
            if tx.is_autocommit() {
                return Outcome::Uncertain{phase:Phase::Boundary,error:None,rollback_error:None};
            }
            // Keep the RAII guard alive while inspecting a rejected COMMIT.
            match tx.execute_batch("COMMIT") {
                Ok(()) if tx.is_autocommit()=>Outcome::Committed(value),
                Ok(())=>Outcome::Uncertain{phase:Phase::Commit,error:None,rollback_error:None},
                Err(e)=>rollback(tx,Phase::Commit,Some((&e).into())),
            }
        }
        Ok(Decision::Conflict) => rollback(tx,Phase::Conflict,None),
        Err(e) => rollback(tx,Phase::Callback,Some((&e).into())),
    }
}

pub(crate) fn submit<T,F>(runtime: &Runtime, bytes: usize, op: F) -> std::result::Result<TransactionTicket<T>, RuntimeError>
where T: Send + 'static, F: FnOnce(&Transaction<'_>) -> rusqlite::Result<Decision<T>> + Send + 'static {
    // DC03 metrics describe execution/transport, not typed domain outcomes.
    runtime.submit(bytes, move |db| Ok(run(db, op))).map(TransactionTicket)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{admission::{Journal, tests::Fixture}, runtime::tests::provision};
    use std::{sync::{mpsc, Arc, atomic::{AtomicUsize, Ordering}}, time::Duration};
    const WAIT: Duration = Duration::from_secs(12);

    #[test] fn dc04_cancelled_before_transaction_never_calls_callback(){
        let f=Fixture::new();let factory=f.factory(Journal::Delete);provision(&f);
        let mut rt=Runtime::new(factory,2,4096,WAIT,1,WAIT).unwrap();
        let (signal,started)=mpsc::channel();let (release,gate)=mpsc::channel();
        let first=submit(&rt,1,move|tx|{
            signal.send(()).unwrap();gate.recv().unwrap();
            tx.execute("INSERT INTO items VALUES(1,X'01')",[])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        started.recv_timeout(WAIT).unwrap();
        let calls=Arc::new(AtomicUsize::new(0));let invoked=Arc::clone(&calls);
        let queued=submit(&rt,1,move|tx|{
            invoked.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO items VALUES(2,X'02')",[])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert_eq!(queued.wait(Duration::ZERO),Observation::Pending);
        assert_eq!(queued.cancel_pending(),CancelRequest::Accepted);
        assert_eq!(first.cancel_pending(),CancelRequest::TooLate);
        release.send(()).unwrap();
        assert_eq!(first.wait(WAIT),Observation::Finished(Outcome::Committed(())));
        assert_eq!(queued.wait(WAIT),Observation::NotStarted(WriteError::Cancelled));
        assert_eq!(calls.load(Ordering::SeqCst),0);
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))).unwrap(),1);
        assert!(rt.close(WAIT));
    }

    fn exercise(journal: Journal) {
        let f = Fixture::new();
        let factory = f.factory(journal);
        provision(&f);
        let mut rt = Runtime::new(factory, 4, 4096, WAIT, 1, WAIT).unwrap();
        let seed = submit(&rt, 1, |tx| {
            tx.execute("INSERT INTO items VALUES(1,X'01')", [])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert_eq!(seed.wait(WAIT), Observation::Finished(Outcome::Committed(())));

        // Two admitted writers carry the same expected value. Exactly one
        // CAS wins; the loser's earlier insert must also roll back.
        let update = |id: i64, value: u8| move |tx: &Transaction<'_>| {
            tx.execute("INSERT INTO items VALUES(?1,X'00')", [id])?;
            let n = tx.execute("UPDATE items SET payload=?1 WHERE id=1 AND payload=X'01'", [&[value][..]])?;
            Ok(if n == 1 { Decision::Commit(value) } else { Decision::Conflict })
        };
        let a = submit(&rt, 1, update(2, 2)).unwrap();
        let b = submit(&rt, 1, update(3, 3)).unwrap();
        assert_eq!(a.wait(WAIT), Observation::Finished(Outcome::Committed(2)));
        assert_eq!(b.wait(WAIT), Observation::Finished(Outcome::Conflict));
        let bad = submit::<(),_>(&rt, 1, |tx| {
            tx.execute("INSERT INTO items VALUES(4,X'04')", [])?;
            tx.execute("INSERT INTO items VALUES(1,X'05')", [])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert_eq!(bad.wait(WAIT), Observation::Finished(Outcome::RolledBack{phase:Phase::Callback,error:SqlFailure::Native(libsqlite3_sys::SQLITE_CONSTRAINT_PRIMARYKEY)}));
        let panic = submit::<(),_>(&rt, 1, |tx| {
            tx.execute("INSERT INTO items VALUES(5,X'05')", [])?;
            panic!("rollback on unwind");
        }).unwrap();
        assert_eq!(panic.wait(WAIT), Observation::Unknown(WriteError::Panic));

        // Waiting is observational; do not enqueue the operation again.
        let (start_tx,start_rx)=mpsc::channel();
        let (release_tx,release_rx)=mpsc::channel();
        let calls=Arc::new(AtomicUsize::new(0));
        let observed=Arc::clone(&calls);
        let ticket=submit(&rt,1,move|tx|{
            observed.fetch_add(1,Ordering::SeqCst);
            start_tx.send(()).unwrap();
            release_rx.recv_timeout(WAIT).unwrap();
            tx.execute("INSERT INTO items VALUES(6,X'06')",[])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        start_rx.recv_timeout(WAIT).unwrap();
        assert_eq!(ticket.wait(Duration::ZERO),Observation::Pending);
        release_tx.send(()).unwrap();
        assert_eq!(ticket.wait(WAIT),Observation::Finished(Outcome::Committed(())));
        assert_eq!(calls.load(Ordering::SeqCst),1);
        let rows=rt.read(|db|{
            let mut s=db.prepare("SELECT id,payload FROM items ORDER BY id")?;
            let rows=s.query_map([],|r|Ok((r.get::<_,i64>(0)?,r.get::<_,Vec<u8>>(1)?)))?.collect::<rusqlite::Result<Vec<_>>>()?;
            Ok(rows)
        }).unwrap();
        assert_eq!(rows,vec![(1,vec![2]),(2,vec![0]),(6,vec![6])]);
        assert!(rt.close(WAIT));
    }
    #[test] fn dc04_wal() { exercise(Journal::Wal); }
    #[test] fn dc04_delete() { exercise(Journal::Delete); }

    #[test] fn dc04_busy_begin_does_not_invoke_callback() {
        let f=Fixture::new();
        let path=f.root.join("contention.sqlite");
        let a=Connection::open(&path).unwrap();
        let b=Connection::open(&path).unwrap();
        b.busy_timeout(Duration::ZERO).unwrap();
        a.execute_batch("CREATE TABLE t(id INTEGER PRIMARY KEY); BEGIN IMMEDIATE;").unwrap();
        let calls=AtomicUsize::new(0);
        let result=run(&b, |_| {
            calls.fetch_add(1,Ordering::SeqCst);
            Ok(Decision::Commit(()))
        });
        assert_eq!(result,Outcome::Rejected{attempts:2,error:SqlFailure::Native(libsqlite3_sys::SQLITE_BUSY)});
        assert_eq!(calls.load(Ordering::SeqCst),0);
        assert!(b.is_autocommit());
        a.execute_batch("ROLLBACK").unwrap();
        assert_eq!(run(&b, |tx| {
            calls.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO t VALUES(1)",[])?;
            Ok(Decision::Commit(()))
        }),Outcome::Committed(()));
        assert_eq!(calls.load(Ordering::SeqCst),1);
        assert_eq!(b.query_row("SELECT count(*) FROM t",[],|r|r.get::<_,i64>(0)).unwrap(),1);
    }
    #[test] fn dc04_nested_transaction_refused() {
        let db=Connection::open_in_memory().unwrap();
        db.execute_batch("BEGIN").unwrap();
        assert_eq!(run::<(),_>(&db, |_| panic!("nested callback")),Outcome::Rejected{attempts:0,error:SqlFailure::Other});
        assert!(!db.is_autocommit());
        db.execute_batch("ROLLBACK").unwrap();
    }

    fn real_db06(profile: u8, journal: Journal, name: &str) {
        use crate::admission::{Evidence, Factory, Installation};
        use rusqlite::{OpenFlags, params};
        let root=std::path::PathBuf::from(std::env::var_os("VL_DB06_FIXTURES").expect("explicit DB06 fixture root required"))
            .join(format!("{}-{name}",char::from(profile)));
        let reference=Connection::open_with_flags(root.join("reference.sqlite"),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let approved=Evidence::read(&reference).unwrap();
        drop(reference);
        let factory=Factory{installation:Installation{root,relative:"candidate.sqlite".into(),
            application_id:i32::from_be_bytes([b'V',b'L',0,profile]),version:9,journal},approved};
        let session:[u8;16]=if profile==b'A' {[0x71u8;16]} else {
            std::fs::read(factory.installation.root.join("dc04-session.bin")).unwrap().try_into().unwrap()
        };
        let mut rt=Runtime::new(factory.clone(),4,65536,WAIT,1,WAIT).unwrap();
        if profile==b'A' {
        let policy=[b'p';16];
        let first=submit(&rt,128,move|tx|{
            tx.execute("INSERT INTO lab_sessions(session_id,mode,status,policy_id,policy_version) VALUES(?1,'autonomous','draft',?2,1)",params![&session[..],&policy[..]])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert_eq!(first.wait(WAIT),Observation::Finished(Outcome::Committed(())));
        }
        let initial=rt.read(|db|db.query_row("SELECT lock_version FROM lab_sessions WHERE session_id=?1",[&session[..]],|r|r.get::<_,i64>(0))).unwrap();
        assert_eq!(initial,0);
        let op=|marker:u8|move|tx:&Transaction<'_>|{
            tx.execute("INSERT INTO asset_objects VALUES(?1,12,1)",[&[marker;32][..]])?;
            let n=tx.execute("UPDATE lab_sessions SET lock_version=lock_version+1 WHERE session_id=?1 AND lock_version=0 AND lock_version<9223372036854775807",[&session[..]])?;
            Ok(if n==1 {Decision::Commit(())} else {Decision::Conflict})
        };
        let a=submit(&rt,128,op(0xc1)).unwrap();
        let b=submit(&rt,128,op(0xc2)).unwrap();
        assert_eq!(a.wait(WAIT),Observation::Finished(Outcome::Committed(())));
        assert_eq!(b.wait(WAIT),Observation::Finished(Outcome::Conflict));
        let state=rt.read(|db|{
            let version=db.query_row("SELECT lock_version FROM lab_sessions WHERE session_id=?1",[&session[..]],|r|r.get::<_,i64>(0))?;
            let winner=db.query_row("SELECT count(*) FROM asset_objects WHERE sha256=?1",[&[0xc1u8;32][..]],|r|r.get::<_,i64>(0))?;
            let loser=db.query_row("SELECT count(*) FROM asset_objects WHERE sha256=?1",[&[0xc2u8;32][..]],|r|r.get::<_,i64>(0))?;
            Ok((version,winner,loser))
        }).unwrap();
        assert_eq!(state,(1,1,0));
        assert!(rt.close(WAIT));
        let _owner=crate::runtime::Owner::acquire(&factory.installation.root).unwrap();
        let db=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        assert_eq!(db.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
        assert!(db.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_none());
    }
    #[test] #[ignore="requires independently generated DB06 fixtures"] fn dc04_real_a_wal(){real_db06(b'A',Journal::Wal,"wal");}
    #[test] #[ignore="requires independently generated DB06 fixtures"] fn dc04_real_a_delete(){real_db06(b'A',Journal::Delete,"delete");}

    #[test] #[ignore="requires independently generated DB06 fixtures"] fn dc04_real_s_wal(){real_db06(b'S',Journal::Wal,"wal");}
    #[test] #[ignore="requires independently generated DB06 fixtures"] fn dc04_real_s_delete(){real_db06(b'S',Journal::Delete,"delete");}
    #[test] #[ignore="requires independently generated DB06 fixtures"] fn dc04_real_t_wal(){real_db06(b'T',Journal::Wal,"wal");}
    #[test] #[ignore="requires independently generated DB06 fixtures"] fn dc04_real_t_delete(){real_db06(b'T',Journal::Delete,"delete");}

    #[test] fn dc04_commit_rejected_no_replay() {
        let db=Connection::open_in_memory().unwrap();
        db.execute_batch("PRAGMA foreign_keys=ON; CREATE TABLE parent(id INTEGER PRIMARY KEY); CREATE TABLE child(id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED);").unwrap();
        let calls=AtomicUsize::new(0);
        let failed=run(&db,|tx|{
            calls.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO child VALUES(1,99)",[])?;
            Ok(Decision::Commit(()))
        });
        assert_eq!(failed,Outcome::RolledBack{phase:Phase::Commit,error:SqlFailure::Native(libsqlite3_sys::SQLITE_CONSTRAINT_FOREIGNKEY)});
        assert_eq!(calls.load(Ordering::SeqCst),1);
        assert!(db.is_autocommit());
        assert_eq!(db.query_row("SELECT count(*) FROM child",[],|r|r.get::<_,i64>(0)).unwrap(),0);
        assert_eq!(run(&db,|tx|{
            tx.execute("INSERT INTO parent VALUES(99)",[])?;
            tx.execute("INSERT INTO child VALUES(2,99)",[])?;
            Ok(Decision::Commit(()))
        }),Outcome::Committed(()));
        assert_eq!(db.query_row("SELECT count(*) FROM child",[],|r|r.get::<_,i64>(0)).unwrap(),1);
    }

    #[test] fn dc04_automatic_rollback_not_misclassified() {
        let db=Connection::open_in_memory().unwrap();
        db.execute_batch("CREATE TABLE t(id INTEGER PRIMARY KEY); INSERT INTO t VALUES(1);").unwrap();
        let calls=AtomicUsize::new(0);
        let result=run(&db,|tx|{
            calls.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO t VALUES(2)",[])?;
            tx.execute("INSERT OR ROLLBACK INTO t VALUES(1)",[])?;
            Ok(Decision::Commit(()))
        });
        assert_eq!(result,Outcome::Uncertain{phase:Phase::Callback,error:Some(SqlFailure::Native(libsqlite3_sys::SQLITE_CONSTRAINT_PRIMARYKEY)),rollback_error:None});
        assert_eq!(calls.load(Ordering::SeqCst),1);
        assert!(db.is_autocommit());
        assert_eq!(db.query_row("SELECT count(*) FROM t",[],|r|r.get::<_,i64>(0)).unwrap(),1);
    }

    #[test] fn dc04_busy_commit_rollback_no_replay() {
        let f=Fixture::new();
        let path=f.root.join("commit.sqlite");
        let a=Connection::open(&path).unwrap();
        let b=Connection::open(&path).unwrap();
        a.execute_batch("PRAGMA journal_mode=DELETE; CREATE TABLE t(id INTEGER PRIMARY KEY); INSERT INTO t VALUES(1); BEGIN;").unwrap();
        assert_eq!(a.query_row("SELECT count(*) FROM t",[],|r|r.get::<_,i64>(0)).unwrap(),1);
        b.busy_timeout(Duration::ZERO).unwrap();
        let calls=AtomicUsize::new(0);
        let result=run(&b,|tx|{
            calls.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO t VALUES(2)",[])?;
            Ok(Decision::Commit(()))
        });
        assert_eq!(result,Outcome::RolledBack{phase:Phase::Commit,error:SqlFailure::Native(libsqlite3_sys::SQLITE_BUSY)});
        assert_eq!(calls.load(Ordering::SeqCst),1);
        assert!(b.is_autocommit());
        a.execute_batch("ROLLBACK").unwrap();
        assert_eq!(b.query_row("SELECT count(*) FROM t",[],|r|r.get::<_,i64>(0)).unwrap(),1);
    }

    #[test] fn dc04_rollback_refused_is_uncertain() {
        use std::{ffi::{c_char,c_void,CStr},ptr};
        use libsqlite3_sys as sys;
        unsafe extern "C" fn deny_rollback(
            _: *mut c_void, action:i32, first:*const c_char,
            _: *const c_char, _: *const c_char, _: *const c_char
        )->i32 {
            // Test-only authorizer: SQLite supplies a NUL-terminated operation name.
            if action==sys::SQLITE_TRANSACTION && !first.is_null()
                && unsafe { CStr::from_ptr(first) }.to_bytes()==b"ROLLBACK" {
                sys::SQLITE_DENY
            } else { sys::SQLITE_OK }
        }
        let db=Connection::open_in_memory().unwrap();
        db.execute_batch("CREATE TABLE t(id INTEGER PRIMARY KEY); INSERT INTO t VALUES(1);").unwrap();
        for conflict in [true,false] {
            // SAFETY: this disposable connection outlives the static callback.
            assert_eq!(unsafe { sys::sqlite3_set_authorizer(db.handle(),Some(deny_rollback),ptr::null_mut()) },sys::SQLITE_OK);
            let result=run::<(),_>(&db,|tx|{
                tx.execute("INSERT INTO t VALUES(2)",[])?;
                if conflict { return Ok(Decision::Conflict); }
                tx.execute("INSERT INTO t VALUES(1)",[])?;
                Ok(Decision::Commit(()))
            });
            assert_eq!(result,Outcome::Uncertain{
                phase:if conflict {Phase::Conflict} else {Phase::Callback},
                error:if conflict {None} else {Some(SqlFailure::Native(sys::SQLITE_CONSTRAINT_PRIMARYKEY))},
                rollback_error:Some(SqlFailure::Native(sys::SQLITE_AUTH)),
            });
            assert!(!db.is_autocommit());
            // Only the test harness removes its injected fault and cleans up.
            assert_eq!(unsafe { sys::sqlite3_set_authorizer(db.handle(),None,ptr::null_mut()) },sys::SQLITE_OK);
            db.execute_batch("ROLLBACK").unwrap();
            assert!(db.is_autocommit());
            assert_eq!(db.query_row("SELECT count(*) FROM t",[],|r|r.get::<_,i64>(0)).unwrap(),1);
        }
    }

    #[test] fn dc04_consumed_ticket_does_not_replay() {
        let f=Fixture::new();
        let factory=f.factory(Journal::Wal);
        provision(&f);
        let mut rt=Runtime::new(factory,2,4096,WAIT,1,WAIT).unwrap();
        let calls=Arc::new(AtomicUsize::new(0));
        let observed=Arc::clone(&calls);
        let ticket=submit(&rt,1,move|tx|{
            observed.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO items VALUES(1,X'01')",[])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert_eq!(ticket.wait(WAIT),Observation::Finished(Outcome::Committed(())));
        assert_eq!(ticket.wait(WAIT),Observation::Unknown(WriteError::Disconnected));
        assert_eq!(calls.load(Ordering::SeqCst),1);
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))).unwrap(),1);
        assert!(rt.close(WAIT));
    }

    #[test] fn dc04_expired_before_callback() {
        let f=Fixture::new();
        let factory=f.factory(Journal::Wal);
        provision(&f);
        let mut rt=Runtime::new(factory,2,4096,Duration::from_secs(2),1,WAIT).unwrap();
        let (signal,started)=mpsc::channel();
        let (release,gate)=mpsc::channel();
        let first=submit(&rt,1,move|tx|{
            signal.send(()).unwrap();
            gate.recv_timeout(WAIT).unwrap();
            tx.execute("INSERT INTO items VALUES(1,X'01')",[])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        started.recv_timeout(WAIT).unwrap();
        let calls=Arc::new(AtomicUsize::new(0));
        let observed=Arc::clone(&calls);
        let second=submit(&rt,1,move|tx|{
            observed.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO items VALUES(2,X'02')",[])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        std::thread::sleep(Duration::from_millis(2100));
        release.send(()).unwrap();
        assert_eq!(first.wait(WAIT),Observation::Finished(Outcome::Committed(())));
        assert_eq!(second.wait(WAIT),Observation::NotStarted(WriteError::Expired));
        assert_eq!(calls.load(Ordering::SeqCst),0);
        assert_eq!(rt.read(|db|db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0))).unwrap(),1);
        assert!(rt.close(WAIT));
    }
}
