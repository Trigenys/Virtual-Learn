//! DC-04 candidate: transaction boundary over the existing DC-03 writer.
//! Trusted internal callbacks only; no engine ABI, scheduler or SQL exposure.
use crate::{runtime::{Runtime, RuntimeError}, scheduler::Ticket};
use rusqlite::{Connection, Error, ErrorCode, Transaction, TransactionBehavior};

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Decision<T> { Commit(T), Conflict }
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Outcome<T> { Committed(T), Conflict }

fn busy(e: &Error) -> bool {
    matches!(e, Error::SqliteFailure(code, _) if code.code == ErrorCode::DatabaseBusy)
}

// Factory's existing 3s busy_timeout applies to each BEGIN. Two attempts
// maximum; this is not a wall-clock deadline or permission to replay a write.
fn run<T,F>(db: &Connection, op: F) -> rusqlite::Result<Outcome<T>>
where F: FnOnce(&Transaction<'_>) -> rusqlite::Result<Decision<T>> {
    if !db.is_autocommit() { return Err(Error::InvalidQuery); }
    let tx = match Transaction::new_unchecked(db, TransactionBehavior::Immediate) {
        Err(e) if busy(&e) => Transaction::new_unchecked(db, TransactionBehavior::Immediate)?,
        other => other?,
    };
    // Never replay op, including on a failed commit or ticket wait timeout.
    // Callback contract: SQL-only, no BEGIN/COMMIT/ROLLBACK or external effects.
    match op(&tx) {
        Ok(Decision::Commit(value)) => { tx.commit()?; Ok(Outcome::Committed(value)) }
        Ok(Decision::Conflict) => { tx.rollback()?; Ok(Outcome::Conflict) }
        Err(e) => { tx.rollback()?; Err(e) }
    }
}

pub(crate) fn submit<T,F>(runtime: &Runtime, bytes: usize, op: F) -> std::result::Result<Ticket<Outcome<T>>, RuntimeError>
where T: Send + 'static, F: FnOnce(&Transaction<'_>) -> rusqlite::Result<Decision<T>> + Send + 'static {
    runtime.submit(bytes, move |db| run(db, op))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{admission::{Journal, tests::Fixture}, runtime::tests::provision, scheduler::WriteError};
    use std::{sync::{mpsc, Arc, atomic::{AtomicUsize, Ordering}}, time::Duration};
    const WAIT: Duration = Duration::from_secs(12);

    fn exercise(journal: Journal) {
        let f = Fixture::new();
        let factory = f.factory(journal);
        provision(&f);
        let mut rt = Runtime::new(factory, 4, 4096, WAIT, 1, WAIT).unwrap();
        let seed = submit(&rt, 1, |tx| {
            tx.execute("INSERT INTO items VALUES(1,X'01')", [])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert_eq!(seed.wait(WAIT), Ok(Outcome::Committed(())));

        // Two admitted writers carry the same expected value. Exactly one
        // CAS wins; the loser's earlier insert must also roll back.
        let update = |id: i64, value: u8| move |tx: &Transaction<'_>| {
            tx.execute("INSERT INTO items VALUES(?1,X'00')", [id])?;
            let n = tx.execute("UPDATE items SET payload=?1 WHERE id=1 AND payload=X'01'", [&[value][..]])?;
            Ok(if n == 1 { Decision::Commit(value) } else { Decision::Conflict })
        };
        let a = submit(&rt, 1, update(2, 2)).unwrap();
        let b = submit(&rt, 1, update(3, 3)).unwrap();
        assert_eq!(a.wait(WAIT), Ok(Outcome::Committed(2)));
        assert_eq!(b.wait(WAIT), Ok(Outcome::Conflict));
        let bad = submit::<(),_>(&rt, 1, |tx| {
            tx.execute("INSERT INTO items VALUES(4,X'04')", [])?;
            tx.execute("INSERT INTO items VALUES(1,X'05')", [])?;
            Ok(Decision::Commit(()))
        }).unwrap();
        assert!(matches!(bad.wait(WAIT), Err(WriteError::NativeSql(_))));
        let panic = submit::<(),_>(&rt, 1, |tx| {
            tx.execute("INSERT INTO items VALUES(5,X'05')", [])?;
            panic!("rollback on unwind");
        }).unwrap();
        assert_eq!(panic.wait(WAIT), Err(WriteError::Panic));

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
        assert_eq!(ticket.wait(Duration::ZERO),Err(WriteError::WaitTimeout));
        release_tx.send(()).unwrap();
        assert_eq!(ticket.wait(WAIT),Ok(Outcome::Committed(())));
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
        assert!(matches!(result,Err(ref e) if busy(e)));
        assert_eq!(calls.load(Ordering::SeqCst),0);
        assert!(b.is_autocommit());
        a.execute_batch("ROLLBACK").unwrap();
        assert_eq!(run(&b, |tx| {
            calls.fetch_add(1,Ordering::SeqCst);
            tx.execute("INSERT INTO t VALUES(1)",[])?;
            Ok(Decision::Commit(()))
        }).unwrap(),Outcome::Committed(()));
        assert_eq!(calls.load(Ordering::SeqCst),1);
        assert_eq!(b.query_row("SELECT count(*) FROM t",[],|r|r.get::<_,i64>(0)).unwrap(),1);
    }
    #[test] fn dc04_nested_transaction_refused() {
        let db=Connection::open_in_memory().unwrap();
        db.execute_batch("BEGIN").unwrap();
        assert!(matches!(run::<(),_>(&db, |_| panic!("nested callback")),Err(Error::InvalidQuery)));
        assert!(!db.is_autocommit());
        db.execute_batch("ROLLBACK").unwrap();
    }
}
