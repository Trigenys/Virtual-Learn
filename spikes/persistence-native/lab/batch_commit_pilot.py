"""Synthetic SQLite pilot: explicit atomic batches, not independent ticket batching."""
import json
import sqlite3
import tempfile
import time
from pathlib import Path


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    assert db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    db.execute('PRAGMA synchronous=FULL')
    assert db.execute('PRAGMA synchronous').fetchone()[0] == 2
    db.execute('PRAGMA foreign_keys=ON')
    return db


def atomic_batch(db, ids):
    db.execute('BEGIN IMMEDIATE')
    try:
        for i in ids:
            db.execute('INSERT INTO assets VALUES (?, ?)', (i, b'x' * 64))
            db.execute('INSERT INTO revisions VALUES (?, ?)', (i, 'x' * 4096))
        start = time.perf_counter_ns()
        db.execute('COMMIT')
        return (time.perf_counter_ns() - start) // 1000
    except BaseException:
        if db.in_transaction:
            db.execute('ROLLBACK')
        raise


def trial(path, size):
    db = connect(path)
    try:
        db.execute('CREATE TABLE assets(id INTEGER PRIMARY KEY, payload BLOB NOT NULL)')
        db.execute('CREATE TABLE revisions(id INTEGER PRIMARY KEY REFERENCES assets(id), payload TEXT NOT NULL)')
        atomic_batch(db, range(-16, 0))
        commits, tickets = [], []
        start = time.perf_counter_ns()
        for i in range(0, 128, size):
            issued = time.perf_counter_ns()
            commits.append(atomic_batch(db, range(i, i + size)))
            tickets.extend([(time.perf_counter_ns() - issued) // 1000] * size)
        elapsed = (time.perf_counter_ns() - start) // 1000
        try:
            atomic_batch(db, [128, 0])
        except sqlite3.IntegrityError:
            assert not db.in_transaction
        else:
            raise AssertionError('duplicate unexpectedly accepted')
    finally:
        db.close()
    db = connect(path)
    try:
        for table in ('assets', 'revisions'):
            assert db.execute(f'SELECT id FROM {table} ORDER BY id').fetchall() == [(i,) for i in range(-16, 128)]
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    finally:
        db.close()
    return {'size': size, 'elapsed_us': elapsed, 'commits_us': commits, 'batch_ack_us': tickets}


def main():
    results = []
    with tempfile.TemporaryDirectory(prefix='vl-batch-') as root:
        for repeat in range(6):
            sizes = (1, 4, 8)
            order = sizes[repeat % 3:] + sizes[:repeat % 3]
            if repeat >= 3:
                order = order[::-1]
            for size in order:
                row = trial(Path(root) / f'{repeat}-{size}.sqlite', size)
                results.append(dict(repeat=repeat, **row))
    print(json.dumps({'sqlite': sqlite3.sqlite_version, 'synthetic': True, 'records': results}))


if __name__ == '__main__':
    main()
