"""Synthetic, explicit atomic groups only; process crash is not power loss."""
import json
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

POLICIES = ('single', 'linger8', 'opportunistic8')
WORKLOADS = ('paced', 'burst', 'overload', 'mixed')
N = 96


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    assert db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    db.execute('PRAGMA synchronous=FULL')
    assert db.execute('PRAGMA synchronous').fetchone()[0] == 2
    db.execute('PRAGMA foreign_keys=ON')
    return db


def init(db):
    db.execute('CREATE TABLE assets(id INTEGER PRIMARY KEY)')
    db.execute('CREATE TABLE revisions(id INTEGER PRIMARY KEY REFERENCES assets(id), payload BLOB)')


def insert(db, ids):
    for i in ids:
        db.execute('INSERT INTO assets VALUES (?)', (i,))
        db.execute('INSERT INTO revisions VALUES (?, ?)', (i, b'x'*4096))


def verify(db, ids):
    for table in ('assets', 'revisions'):
        assert db.execute(f'SELECT id FROM {table} ORDER BY id').fetchall() == [(i,) for i in sorted(ids)]
    assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    assert not db.execute('PRAGMA foreign_key_check').fetchall()


def offsets(workload):
    values = [i*2000 if workload == 'paced' else i//24*20000+i%24*50 if workload == 'burst' else i*20 if workload == 'overload' else (0, 40000, 120000)[i//32]+(i%32)*(2000 if i//32 == 1 else 50) for i in range(N)]
    assert values == sorted(values)
    return values


def trial(path, policy, workload):
    db = connect(path)
    init(db)
    db.execute('BEGIN IMMEDIATE'); insert(db, range(-16, 0)); db.execute('COMMIT')
    q = queue.Queue(32)
    rejected, admitted, ack, batches, waits, late = [], [], [], [], [], []
    done = threading.Event()
    start = time.monotonic_ns()+20_000_000

    def producer():
        for i, offset in enumerate(offsets(workload)):
            due = start+offset*1000
            while (remaining := due-time.monotonic_ns()) > 0:
                time.sleep(remaining/1e9)
            item = (i, due, time.monotonic_ns())
            try:
                q.put_nowait(item); admitted.append(i)
            except queue.Full:
                rejected.append(i)
        done.set()

    thread = threading.Thread(target=producer)
    thread.start()
    while not done.is_set() or not q.empty():
        try:
            first = q.get(timeout=.01)
        except queue.Empty:
            continue
        batch = [first]
        if policy != 'single':
            deadline = first[2]+2_000_000
            while len(batch) < 8:
                try:
                    remaining = deadline-time.monotonic_ns()
                    batch.append(q.get(timeout=remaining/1e9) if policy == 'linger8' and remaining > 0 else q.get_nowait())
                except queue.Empty:
                    break
        begin = time.monotonic_ns()
        db.execute('BEGIN IMMEDIATE')
        insert(db, [x[0] for x in batch])
        db.execute('COMMIT')
        end = time.monotonic_ns()
        batches.append(len(batch))
        for i, due, queued in batch:
            ack.append((i, (end-due)//1000)); waits.append((begin-queued)//1000); late.append((queued-due)//1000)
    thread.join()
    ids = sorted(i for i, _ in ack)
    assert ids == sorted(admitted) and sorted(ids+rejected) == list(range(N))
    assert max(batches) <= (1 if policy == 'single' else 8)
    db.close(); db = connect(path); verify(db, list(range(-16, 0))+ids); db.close()
    return dict(policy=policy, workload=workload, accepted=len(ids), rejected=len(rejected), batches=batches,
                lat_us=[x[1] for x in ack], queue_us=waits, producer_late_us=late)


def child(path, boundary, size):
    db = connect(path)
    db.execute('BEGIN IMMEDIATE'); insert(db, range(1, size+1))
    if boundary == 'after':
        db.execute('COMMIT')
    print('BOUNDARY', flush=True)
    sys.stdin.read(1)
    raise AssertionError('parent did not interrupt')


def crash(path, boundary, size):
    db = connect(path); init(db)
    db.execute('BEGIN IMMEDIATE'); insert(db, [0]); db.execute('COMMIT'); db.close()
    with subprocess.Popen([sys.executable, __file__, 'child', str(path), boundary, str(size)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        # Bounded handshake: read in a separate thread, kill only this disposable child.
        lines = queue.Queue()
        reader = threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True)
        reader.start()
        try:
            assert lines.get(timeout=5).strip() == 'BOUNDARY'
        finally:
            proc.kill(); proc.wait(timeout=5); reader.join(timeout=5)
        assert proc.returncode != 0
    db = connect(path)
    expected = [0]+(list(range(1, size+1)) if boundary == 'after' else [])
    verify(db, expected)
    db.execute('BEGIN IMMEDIATE'); insert(db, [99]); db.execute('COMMIT'); db.close()
    db = connect(path); verify(db, expected+[99]); db.close()
    return dict(boundary=boundary, size=size, passed=True)


def main():
    records, crashes = [], []
    with tempfile.TemporaryDirectory(prefix='vl-adaptive-') as root:
        for rep in range(6):
            for workload in WORKLOADS:
                order = POLICIES[rep%3:]+POLICIES[:rep%3]
                if rep >= 3:
                    order = order[::-1]
                for policy in order:
                    records.append(dict(repeat=rep, **trial(Path(root)/f'{rep}-{workload}-{policy}.sqlite', policy, workload)))
        for rep in range(3):
            for size in (1, 4, 8):
                for boundary in ('before', 'after'):
                    crashes.append(dict(repeat=rep, **crash(Path(root)/f'crash-{rep}-{size}-{boundary}.sqlite', boundary, size)))
    print(json.dumps(dict(sqlite=sqlite3.sqlite_version, records=records, crashes=crashes)))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        assert sys.argv[1] == 'child'
        child(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    else:
        main()
