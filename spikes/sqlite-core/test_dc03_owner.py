import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from queue import Queue
from threading import Event, Thread

from dc02_connection_factory import Installation, ReferenceFactory
from dc03_connections import Busy
from dc03_test_fixtures import prepare_private_fixture
from dc03_owner import InstallationOwner, MARKER, OwnedConnections, OwnershipError


def child(root, journal):
    with InstallationOwner(root):
        with closing(sqlite3.connect(root / 'fixture.db', autocommit=True)) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO items VALUES (7)')
            print('HELD', flush=True)
            sys.stdin.readline()
            db.execute('ROLLBACK')


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        prepare_private_fixture(self.root)
        self.marker = self.root / MARKER
        self.marker.write_bytes(b'0')
        self.marker.chmod(0o600)

    def pool(self, journal='wal'):
        path = self.root / 'fixture.db'
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.executescript('PRAGMA application_id=123; PRAGMA user_version=1; CREATE TABLE items(id INTEGER PRIMARY KEY);')
            self.assertEqual(db.execute('PRAGMA journal_mode='+journal).fetchone(), (journal,))
        factory = ReferenceFactory(Installation(self.root, Path('fixture.db'), 123, 1, journal))
        pool = OwnedConnections(factory, reader_budget=1, max_jobs=2, max_bytes=8, max_readers=1)
        self.addCleanup(lambda: self.assertTrue(pool.close(5)))
        return pool

    def test_same_process_and_stable_marker(self):
        before = self.marker.stat()
        with InstallationOwner(self.root):
            with self.assertRaises(Busy):
                InstallationOwner(self.root)
        with InstallationOwner(self.root):
            pass
        self.assertTrue(os.path.samestat(before, self.marker.stat()))
        self.assertEqual(self.marker.read_bytes(), b'0')

    def test_runtime_excludes_maintenance_until_readers_drain(self):
        pool = self.pool()
        with pool.reader():
            with self.assertRaises(Busy):
                InstallationOwner(self.root)
            self.assertFalse(pool.close(0.01))
            with self.assertRaises(Busy):
                InstallationOwner(self.root)
        self.assertTrue(pool.close(5))
        with InstallationOwner(self.root):
            pass

    def test_runtime_excludes_maintenance_until_writer_drains(self):
        pool = self.pool()
        entered, release = Event(), Event()
        self.addCleanup(release.set)
        def write(db):
            entered.set()
            if not release.wait(5):
                raise TimeoutError('fixture release')
            db.execute('INSERT INTO items VALUES (1)')
        future = pool.submit(write, size=1)
        self.assertTrue(entered.wait(5))
        self.assertFalse(pool.close(0.01))
        with self.assertRaises(Busy):
            InstallationOwner(self.root)
        release.set()
        future.result(5)
        self.assertTrue(pool.close(5))
        with InstallationOwner(self.root):
            with closing(sqlite3.connect(self.root / 'fixture.db')) as db:
                self.assertEqual(db.execute('SELECT id FROM items').fetchall(), [(1,)])

    def test_runtime_start_refused_during_maintenance(self):
        pool = self.pool()
        self.assertTrue(pool.close(5))
        with InstallationOwner(self.root):
            with self.assertRaises(Busy):
                OwnedConnections(pool.factory, reader_budget=1, max_jobs=2, max_bytes=8, max_readers=1)

    def test_constructor_failure_releases(self):
        pool = self.pool()
        self.assertTrue(pool.close(5))
        with self.assertRaises(ValueError):
            OwnedConnections(pool.factory, reader_budget=0, max_jobs=2, max_bytes=8, max_readers=1)
        with InstallationOwner(self.root):
            pass

    def exercise_crash(self, journal):
        pool = self.pool(journal)
        self.assertTrue(pool.close(5))
        p = subprocess.Popen([sys.executable, __file__, 'child', str(self.root), journal], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            signal = Queue()
            waiter = Thread(target=lambda: signal.put(p.stdout.readline().strip()), daemon=True)
            waiter.start()
            self.assertEqual(signal.get(timeout=5), 'HELD')
            waiter.join(timeout=5)
            with self.assertRaises(Busy):
                InstallationOwner(self.root)
            p.kill()
            p.wait(timeout=5)
            with InstallationOwner(self.root):
                with closing(sqlite3.connect(self.root / 'fixture.db')) as db:
                    self.assertEqual(db.execute('SELECT id FROM items').fetchall(), [])
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                    self.assertEqual(db.execute('PRAGMA journal_mode').fetchone(), (journal,))
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=5)
            p.stdin.close(); p.stdout.close(); p.stderr.close()

    def test_kill_wal(self):
        self.exercise_crash('wal')

    def test_kill_delete(self):
        self.exercise_crash('delete')

    def test_missing_and_invalid_marker_refused(self):
        self.marker.unlink()
        with self.assertRaises(OwnershipError):
            InstallationOwner(self.root)
        self.assertFalse(self.marker.exists())
        self.marker.write_bytes(b'')
        self.marker.chmod(0o600)
        with self.assertRaises(OwnershipError):
            InstallationOwner(self.root)

    @unittest.skipUnless(os.name == 'posix', 'POSIX permissions and links')
    def test_unsafe_marker_and_root_refused(self):
        self.marker.chmod(0o644)
        with self.assertRaises(OwnershipError):
            InstallationOwner(self.root)
        self.marker.chmod(0o600)
        self.root.chmod(0o755)
        try:
            with self.assertRaises(OwnershipError):
                InstallationOwner(self.root)
        finally:
            self.root.chmod(0o700)
        alias = self.root / 'alias'
        os.link(self.marker, alias)
        with self.assertRaises(OwnershipError):
            InstallationOwner(self.root)
        alias.unlink()
        self.marker.rename(alias)
        self.marker.symlink_to(alias)
        with self.assertRaises(OwnershipError):
            InstallationOwner(self.root)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'child':
        child(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
