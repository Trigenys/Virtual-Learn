import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event

from dc02_connection_factory import Installation, ReferenceFactory
from dc03_connections import Busy, Closed, Connections


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        path = root / 'fixture.db'
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.executescript('PRAGMA application_id=123; PRAGMA user_version=1; CREATE TABLE items(id INTEGER PRIMARY KEY);')
            self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
        self.pool = Connections(ReferenceFactory(Installation(root, Path('fixture.db'), 123, 1, 'wal')),
                                max_jobs=2, max_bytes=8, max_readers=1)
        self.addCleanup(lambda: self.assertTrue(self.pool.close(5)))

    def insert(self, key):
        def op(db):
            db.execute('INSERT INTO items VALUES (?)', (key,))
            return key
        return op

    def hold(self):
        entered, release = Event(), Event()
        self.addCleanup(release.set)
        def op(db):
            entered.set()
            if not release.wait(5):
                raise TimeoutError('fixture release')
            return 0
        first = self.pool.submit(op, size=4)
        self.assertTrue(entered.wait(5))
        return first, release

    def test_fifo_and_durable_visibility(self):
        first, release = self.hold()
        second = self.pool.submit(self.insert(2), size=4)
        with self.assertRaises(Busy):
            self.pool.submit(self.insert(3), size=1)
        self.assertEqual(self.pool.snapshot()['bytes'], 8)
        release.set()
        self.assertEqual(first.result(5), 0)
        self.assertEqual(second.result(5), 2)
        with self.pool.reader() as db:
            self.assertEqual(db.execute('SELECT id FROM items').fetchall(), [(2,)])

    def test_byte_bound_independent_of_count(self):
        first, release = self.hold()
        with self.assertRaises(Busy):
            self.pool.submit(self.insert(2), size=5)
        release.set()
        first.result(5)
        self.assertEqual(self.pool.submit(self.insert(2), size=8).result(5), 2)

    def test_cancel_pending_not_executed(self):
        first, release = self.hold()
        second = self.pool.submit(self.insert(2), size=4)
        self.assertTrue(second.cancel())
        release.set()
        first.result(5)
        self.assertTrue(self.pool.close(5))
        self.assertTrue(second.cancelled())
        self.assertEqual(self.pool.snapshot()['jobs'], 0)

    def test_failure_rolls_back_and_next_job_runs(self):
        def unfinished(db):
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO items VALUES (1)')
        with self.assertRaisesRegex(RuntimeError, 'transaction open'):
            self.pool.submit(unfinished, size=1).result(5)
        self.pool.submit(self.insert(2), size=1).result(5)
        with self.pool.reader() as db:
            self.assertEqual(db.execute('SELECT id FROM items').fetchall(), [(2,)])

    def test_reader_bound_and_wal_snapshot(self):
        with self.pool.reader() as db:
            db.execute('BEGIN')
            self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone(), (0,))
            with self.assertRaises(Busy):
                with self.pool.reader():
                    self.fail('unexpected reader')
            self.pool.submit(self.insert(1), size=1).result(5)
            self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone(), (0,))
        with self.pool.reader() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone(), (1,))

    def test_shutdown_waits_for_reader_and_rejects_admission(self):
        with self.pool.reader():
            self.assertFalse(self.pool.close(0.01))
            with self.assertRaises(Closed):
                self.pool.submit(self.insert(1), size=1)
            with self.assertRaises(Closed):
                with self.pool.reader():
                    self.fail('unexpected reader')
        self.assertTrue(self.pool.close(5))

    def test_shutdown_drains_writer(self):
        first, release = self.hold()
        second = self.pool.submit(self.insert(2), size=1)
        self.assertFalse(self.pool.close(0.01))
        release.set()
        self.assertTrue(self.pool.close(5))
        self.assertEqual(first.result(5), 0)
        self.assertEqual(second.result(5), 2)

    def test_recursive_writer_rejected(self):
        with self.assertRaises(Busy):
            self.pool.submit(lambda db: self.pool.submit(self.insert(1), size=1), size=1).result(5)
        self.assertEqual(self.pool.submit(self.insert(2), size=1).result(5), 2)

    def test_completion_callback_cannot_strand_accepted_writer(self):
        first, release = self.hold()
        def fail(_):
            raise SystemExit('fixture callback failure')
        first.add_done_callback(fail)
        second = self.pool.submit(self.insert(2), size=1)
        release.set()
        self.assertEqual(first.result(5), 0)
        self.assertEqual(second.result(5), 2)
        self.assertTrue(self.pool.close(5))
        self.assertEqual(self.pool.snapshot()['completion_failures'], 1)
