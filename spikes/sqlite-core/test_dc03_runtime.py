import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from time import sleep
from unittest.mock import patch
from types import SimpleNamespace

from dc02_connection_factory import Installation, ReferenceFactory
from dc03_test_fixtures import prepare_private_fixture
from dc03_owner import MARKER
from dc03_runtime import RuntimeConnections, DiskPressure, QueueExpired


class RuntimeTests(unittest.TestCase):
    def make(self, journal='wal', age=2):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        prepare_private_fixture(root)
        (root / MARKER).write_bytes(b'0')
        (root / MARKER).chmod(0o600)
        with closing(sqlite3.connect(root / 'db.sqlite', autocommit=True)) as db:
            db.executescript('PRAGMA application_id=123; PRAGMA user_version=1; CREATE TABLE items(id INTEGER PRIMARY KEY);')
            db.execute('PRAGMA journal_mode='+journal)
        pool = RuntimeConnections(ReferenceFactory(Installation(root, Path('db.sqlite'), 123, 1, journal)),
                                  reserve_bytes=100, wal_notice_bytes=1, max_queue_age=age,
                                  checkpoint_interval=1, sample_limit=2, reader_budget=1,
                                  max_jobs=3, max_bytes=1024, max_readers=1)
        self.addCleanup(lambda: self.assertTrue(pool.close(5)))
        return pool

    def test_disk_reserve_refuses_before_operation_then_recovers(self):
        pool = self.make()
        with patch('dc03_runtime.disk_usage', return_value=SimpleNamespace(free=99)):
            with self.assertRaises(DiskPressure):
                pool.submit(lambda db: self.fail('operation started'), size=1).result(5)
            # Maintenance still admitted during low disk. No claim that it frees bytes.
            self.assertEqual(pool.maintenance_tick().result(5).journal, 'wal')
            self.assertIsNone(pool.maintenance_tick())
        self.assertEqual(pool.submit(lambda db: db.execute('INSERT INTO items VALUES (1)').rowcount, size=1).result(5), 1)

    def test_queue_age_and_metrics_bound(self):
        pool = self.make(age=0.15)
        entered, release = Event(), Event()
        self.addCleanup(release.set)
        def hold(db):
            entered.set()
            self.assertTrue(release.wait(5))
        first = pool.submit(hold, size=1)
        self.assertTrue(entered.wait(5))
        second = pool.submit(lambda db: self.fail('expired operation started'), size=1)
        sleep(0.2)
        release.set()
        first.result(5)
        with self.assertRaises(QueueExpired):
            second.result(5)
        self.assertEqual(pool.metrics()[-1][2], 'refused')
        pool.submit(lambda db: 1, size=1).result(5)
        self.assertEqual(len(pool.metrics()), 2)

    def test_delete_reader_blocks_commit_then_recovers(self):
        pool = self.make('delete', age=5)
        with pool.reader() as reader:
            reader.execute('BEGIN')
            self.assertEqual(reader.execute('SELECT count(*) FROM items').fetchone(), (0,))
            def write(db):
                db.execute('BEGIN IMMEDIATE')
                db.execute('INSERT INTO items VALUES (1)')
                db.execute('COMMIT')
            with self.assertRaises(sqlite3.OperationalError) as e:
                pool.submit(write, size=1).result(8)
            self.assertEqual(e.exception.sqlite_errorcode & 255, sqlite3.SQLITE_BUSY)
            self.assertEqual(reader.execute('SELECT count(*) FROM items').fetchone(), (0,))
        pool.submit(write, size=1).result(5)
        self.assertEqual(pool.read(lambda db: db.execute('SELECT id FROM items').fetchall()), [(1,)])
        self.assertIsNone(pool.maintenance_tick())

    def test_invalid_budget_refused(self):
        pool = self.make()
        with self.assertRaises(ValueError):
            RuntimeConnections(pool.factory, reserve_bytes=0, wal_notice_bytes=1, max_queue_age=1,
                               checkpoint_interval=1, reader_budget=1, max_jobs=1, max_bytes=1, max_readers=1)
