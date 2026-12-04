"""Synthetic SQLite admission pilot. Explicit common atomicity; not native DB06."""
import collections
import json
import math
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

N, PRODUCERS, CAP, BATCH, TARGET_US = 96, 4, 32, 8, 20000
POLICIES = ('fixed', 'delay_guard')
WORKLOADS = ('paced', 'burst', 'overload', 'mixed_slow')


def prediction_us(pending, history):
    # Conservative recent batch duration, not a deadline guarantee.
    return math.ceil((pending+1)/BATCH)*max(history, default=2000)


def offset_us(i, workload):
    if workload == 'paced': return i*2000
    if workload == 'burst': return (i//24)*20000+(i%24)*50
    if workload == 'overload': return i*20
    return (0, 40000, 120000)[i//32]+(i%32)*(2000 if i//32 == 1 else 50)


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    assert db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    db.execute('PRAGMA synchronous=FULL')
    assert db.execute('PRAGMA synchronous').fetchone()[0] == 2
    db.execute('PRAGMA foreign_keys=ON')
    return db


def insert(db, ids):
    for i in ids:
        db.execute('INSERT INTO assets VALUES (?)', (i,))
        db.execute('INSERT INTO revisions VALUES (?, ?)', (i, b'x'*4096))


def trial(path, policy, workload):
    db = connect(path)
    db.execute('CREATE TABLE assets(id INTEGER PRIMARY KEY)')
    db.execute('CREATE TABLE revisions(id INTEGER PRIMARY KEY REFERENCES assets(id), payload BLOB)')
    db.execute('BEGIN IMMEDIATE'); insert(db, range(-16,0)); db.execute('COMMIT')
    cv = threading.Condition()
    q, history = collections.deque(), collections.deque(maxlen=8)
    accepted, refused, committed, groups, failures = [], [], [], [], []
    inflight, done, peak = 0, 0, 0
    start = time.monotonic_ns()+30_000_000

    def producer(p):
        nonlocal done, peak
        try:
            for i in range(p,N,PRODUCERS):
                due = start+offset_us(i,workload)*1000
                while (remaining := due-time.monotonic_ns()) > 0:
                    time.sleep(remaining/1e9)
                with cv:
                    now = time.monotonic_ns()
                    pending = len(q)+inflight
                    age = max(0,(now-q[0][2])//1000) if q else 0
                    predicted = prediction_us(pending, history)
                    reason = 'capacity' if pending >= CAP else 'delay' if policy == 'delay_guard' and max(age,predicted) > TARGET_US else None
                    if reason:
                        refused.append((i,reason))
                    else:
                        q.append((i,due,now)); accepted.append(i)
                        peak = max(peak,pending+1); cv.notify()
        except BaseException as e:
            with cv: failures.append(repr(e))
        finally:
            with cv: done += 1; cv.notify_all()

    threads = [threading.Thread(target=producer,args=(p,)) for p in range(PRODUCERS)]
    for t in threads: t.start()
    try:
        while True:
            with cv:
                cv.wait_for(lambda: q or done == PRODUCERS)
                if not q: break
                batch = [q.popleft() for _ in range(min(BATCH,len(q)))]
                inflight = len(batch)
            begin = time.monotonic_ns()
            # Controlled writer delay, same wall-clock window for both policies.
            # This is not a disk emulation or measured SQLite I/O fault.
            delayed = workload == 'mixed_slow' and 30000 <= (begin-start)//1000 < 130000
            if delayed: time.sleep(.012)
            db.execute('BEGIN IMMEDIATE')
            try:
                insert(db, [x[0] for x in batch]); db.execute('COMMIT')
            except BaseException:
                if db.in_transaction: db.execute('ROLLBACK')
                raise
            end = time.monotonic_ns()
            service = (end-begin)//1000
            with cv:
                history.append(service); inflight = 0
                groups.append([len(batch),service,delayed])
                for i,due,queued in batch:
                    committed.append([i,(end-due)//1000,(begin-queued)//1000,(queued-due)//1000])
        for t in threads: t.join()
        assert not failures, failures
        ids = sorted(x[0] for x in committed)
        assert ids == sorted(accepted)
        assert sorted(ids+[i for i,_ in refused]) == list(range(N))
        assert peak <= CAP and all(1 <= x[0] <= BATCH for x in groups)
        assert sum(x[0] for x in groups) == len(ids)
        assert all(min(x[1:])>=0 for x in committed)
    finally: db.close()
    db = connect(path)
    try:
        for table in ('assets','revisions'):
            assert db.execute(f'SELECT id FROM {table} ORDER BY id').fetchall() == [(i,) for i in list(range(-16,0))+ids]
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    finally: db.close()
    return dict(policy=policy,workload=workload,peak_pending=peak,committed=committed,refused=refused,groups=groups)


def main():
    assert prediction_us(0,[]) == 2000
    assert prediction_us(8,[1000,3000]) == 6000
    assert all([offset_us(i,w) for i in range(N)] == sorted(offset_us(i,w) for i in range(N)) for w in WORKLOADS)
    rows = []
    with tempfile.TemporaryDirectory(prefix='vl-admission-') as root:
        for rep in range(6):
            for w in WORKLOADS:
                for p in POLICIES[::1 if rep%2 == 0 else -1]:
                    rows.append(dict(repeat=rep,**trial(Path(root)/f'{rep}-{w}-{p}.sqlite',p,w)))
    print(json.dumps(dict(sqlite=sqlite3.sqlite_version,producers=PRODUCERS,target_us=TARGET_US,capacity=CAP,records=rows)))

if __name__ == '__main__': main()
