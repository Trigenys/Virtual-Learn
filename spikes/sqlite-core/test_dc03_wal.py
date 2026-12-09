import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from time import sleep

from dc02_connection_factory import Installation, ReferenceFactory
from dc03_connections import Busy
from dc03_wal import ManagedConnections, ReadDeadline, _checkpoint_authorizer


class WalTests(unittest.TestCase):
    def make(self, journal='wal', budget=0.025):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        path = root / 'fixture.db'
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.executescript('PRAGMA application_id=123; PRAGMA user_version=1; CREATE TABLE items(id INTEGER PRIMARY KEY, payload BLOB);')
            self.assertEqual(db.execute('PRAGMA journal_mode='+journal).fetchone(), (journal,))
        factory = ReferenceFactory(Installation(root, Path('fixture.db'), 123, 1, journal))
        pool = ManagedConnections(factory, reader_budget=budget, max_jobs=2, max_bytes=8192, max_readers=2)
        self.addCleanup(lambda: self.assertTrue(pool.close(5)))
        return pool, path

    def test_pinned_snapshot_and_recovery(self):
        pool, path = self.make()
        # Keep a separate idle connection open: last-close cleanup must not
        # disguise whether PASSIVE actually made progress.
        with closing(sqlite3.connect(path)):
            with pool.reader() as reader:
                reader.execute('BEGIN')
                self.assertEqual(reader.execute('SELECT count(*) FROM items').fetchone(), (0,))
                for i in range(12):
                    pool.submit(lambda db, i=i: db.execute('INSERT INTO items VALUES (?,zeroblob(4096))', (i,)).rowcount, size=4096).result(5)
                blocked = pool.checkpoint_if_idle().result(5)
                self.assertGreater(blocked.remaining_frames, 0)
                self.assertEqual(reader.execute('SELECT count(*) FROM items').fetchone(), (0,))
                self.assertGreater(Path(str(path)+'-wal').stat().st_size, 0)
            recovered = pool.checkpoint_if_idle().result(5)
            self.assertEqual(recovered.busy, 0)
            self.assertEqual(recovered.remaining_frames, 0)
            self.assertEqual(pool.read(lambda db: db.execute('SELECT count(*) FROM items').fetchone()), (12,))
            print('WAL blocked:', blocked, 'recovered:', recovered)

    def test_delete_is_not_switched(self):
        pool, path = self.make('delete')
        result = pool.checkpoint_if_idle().result(5)
        self.assertEqual(result.journal, 'delete')
        self.assertIsNone(result.remaining_frames)
        self.assertEqual(pool.read(lambda db: db.execute('PRAGMA journal_mode').fetchone()), ('delete',))
        self.assertFalse(Path(str(path)+'-wal').exists())

    def test_checkpoint_does_not_enter_busy_writer_queue(self):
        pool, _ = self.make()
        entered, release = Event(), Event()
        self.addCleanup(release.set)
        def hold(db):
            entered.set()
            if not release.wait(5):
                raise TimeoutError('fixture release')
        future = pool.submit(hold, size=1)
        self.assertTrue(entered.wait(5))
        with self.assertRaises(Busy):
            pool.checkpoint_if_idle()
        release.set()
        future.result(5)

    def test_sql_deadline_and_connection_cleanup(self):
        pool, _ = self.make()
        with self.assertRaises(ReadDeadline):
            pool.read(lambda db: db.execute('WITH RECURSIVE n(x) AS (VALUES(0) UNION ALL SELECT x+1 FROM n WHERE x<100000000) SELECT sum(x) FROM n').fetchone())
        self.assertEqual(pool.snapshot()['readers'], 0)
        self.assertEqual(pool.read(lambda db: db.execute('SELECT 1').fetchone()), (1,))

    def test_idle_lease_reported_not_forcibly_closed(self):
        pool, _ = self.make(budget=0.01)
        with pool.reader() as db:
            sleep(0.03)
            self.assertEqual(pool.reader_status()['overdue'], 1)
            self.assertEqual(db.execute('SELECT 1').fetchone(), (1,))
        self.assertEqual(pool.reader_status()['overdue'], 0)

    def test_maintenance_capability_is_narrow(self):
        pool, _ = self.make()
        with pool.reader() as db:
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute('PRAGMA main.wal_checkpoint(PASSIVE)')
        with pool.factory.lease('writer') as db:
            db.set_authorizer(_checkpoint_authorizer)
            for sql in ('PRAGMA main.wal_checkpoint(TRUNCATE)', 'PRAGMA main.journal_mode=DELETE', 'DELETE FROM items', 'SELECT 1'):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                    db.execute(sql)


if __name__ == '__main__':
    unittest.main()
