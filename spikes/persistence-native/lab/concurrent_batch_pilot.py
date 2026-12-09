"""Synthetic open-loop pilot; operations explicitly opt into shared atomicity."""
import json
import math
import queue
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

N = 96
PRODUCERS = 4
CAPACITY = 32
POLICIES = ((1, 0), (4, 1000), (8, 2000))


def percentile(values, p):
    return sorted(values)[math.ceil(len(values)*p)-1] if values else None


def trial(path, size, wait_us, workload):
    db = sqlite3.connect(path, isolation_level=None)
    assert db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    db.execute('PRAGMA synchronous=FULL')
    assert db.execute('PRAGMA synchronous').fetchone()[0] == 2
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('CREATE TABLE assets(id INTEGER PRIMARY KEY)')
    db.execute('CREATE TABLE revisions(id INTEGER PRIMARY KEY REFERENCES assets(id), payload BLOB)')
    q = queue.Queue(maxsize=CAPACITY)
    rejected = [list() for _ in range(PRODUCERS)]
    admitted = [list() for _ in range(PRODUCERS)]
    acknowledged, batches, waits, late = [], [], [], []
    ready = threading.Barrier(PRODUCERS + 1)
    start = time.monotonic_ns() + 30_000_000

    def producer(p):
        ready.wait()
        for i in range(p, N, PRODUCERS):
            offset = i*2_000_000 if workload == 'paced' else (i//24)*20_000_000 + (i%24)*50_000 if workload == 'burst' else i*20_000
            due = start + offset
            while (remaining := due-time.monotonic_ns()) > 0:
                time.sleep(remaining/1e9)
            item = (i, due, time.monotonic_ns())
            try:
                q.put_nowait(item)
                admitted[p].append(i)
            except queue.Full:
                rejected[p].append(i)

    threads = [threading.Thread(target=producer, args=(p,)) for p in range(PRODUCERS)]
    for t in threads:
        t.start()
    ready.wait()
    try:
        while any(t.is_alive() for t in threads) or not q.empty():
            try:
                first = q.get(timeout=.01)
            except queue.Empty:
                continue
            batch = [first]
            deadline = first[2] + wait_us*1000
            while len(batch) < size:
                try:
                    remaining = deadline-time.monotonic_ns()
                    item = q.get(timeout=remaining/1e9) if remaining > 0 else q.get_nowait()
                except queue.Empty:
                    break
                batch.append(item)
            begin = time.monotonic_ns()
            db.execute('BEGIN IMMEDIATE')
            try:
                for i, _, _ in batch:
                    db.execute('INSERT INTO assets VALUES (?)', (i,))
                    db.execute('INSERT INTO revisions VALUES (?, ?)', (i, b'x'*4096))
                db.execute('COMMIT')
            except BaseException:
                if db.in_transaction:
                    db.execute('ROLLBACK')
                raise
            end = time.monotonic_ns()
            batches.append(len(batch))
            for i, due, queued in batch:
                acknowledged.append((i, (end-due)//1000))
                waits.append((begin-queued)//1000)
                late.append((queued-due)//1000)
        for t in threads:
            t.join()
        assert len(batches) and max(batches) <= size
        ids = sorted(i for i, _ in acknowledged)
        refusals = sorted(i for row in rejected for i in row)
        assert ids == sorted(i for row in admitted for i in row)
        assert sorted(ids + refusals) == list(range(N))
        db.execute('BEGIN IMMEDIATE')
        try:
            db.execute('INSERT INTO assets VALUES (?)', (N,))
            db.execute('INSERT INTO assets VALUES (?)', (ids[0],))
        except sqlite3.IntegrityError:
            db.execute('ROLLBACK')
        else:
            raise AssertionError('duplicate accepted')
    finally:
        db.close()
    db = sqlite3.connect(path)
    try:
        for table in ('assets', 'revisions'):
            assert db.execute(f'SELECT id FROM {table} ORDER BY id').fetchall() == [(i,) for i in ids]
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    finally:
        db.close()
    lat = [x for _, x in acknowledged]
    return dict(size=size, wait_us=wait_us, workload=workload, accepted=len(ids), rejected=len(refusals), batches=batches,
                lat_us=lat, queue_us=waits, producer_late_us=late, p95_us=percentile(lat,.95), p99_us=percentile(lat,.99),
                above100ms=sum(x>100000 for x in lat))


def main():
    results = []
    with tempfile.TemporaryDirectory(prefix='vl-concurrent-') as root:
        for rep in range(3):
            for workload in ('paced', 'burst', 'overload'):
                for size, delay in POLICIES[rep:] + POLICIES[:rep]:
                    results.append(dict(repeat=rep, **trial(Path(root)/f'{rep}-{workload}-{size}.sqlite', size, delay, workload)))
    print(json.dumps(dict(sqlite=sqlite3.sqlite_version, synthetic=True, queue_capacity=CAPACITY, records=results)))


if __name__ == '__main__':
    main()
