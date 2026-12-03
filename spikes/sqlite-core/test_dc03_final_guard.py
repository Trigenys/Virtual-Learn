import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from dc02_connection_factory import Installation, ReferenceFactory
from dc03_connections import Busy
from dc03_test_fixtures import prepare_private_fixture
from dc03_owner import InstallationOwner, MARKER, OwnedConnections, OwnershipError, _windows_fixed_volume
from dc03_runtime import maintenance


class MaintenanceGuardTests(unittest.TestCase):
    def test_backup_restore_exclusion(self):
        # Exercise the actual SQLite backup API, not a mock of restore.
        for journal in ('wal', 'delete'):
            with self.subTest(journal=journal), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                prepare_private_fixture(root)
                marker = root / MARKER
                marker.write_bytes(b'0')
                marker.chmod(0o600)
                candidate = root / 'candidate.sqlite'
                backup = root / 'backup.sqlite'
                with InstallationOwner(root):
                    with closing(sqlite3.connect(candidate, autocommit=True)) as db:
                        db.executescript('PRAGMA application_id=123; PRAGMA user_version=1; CREATE TABLE items(id INTEGER PRIMARY KEY); INSERT INTO items VALUES (1);')
                        db.execute('PRAGMA journal_mode='+journal)
                        with closing(sqlite3.connect(backup, autocommit=True)) as target:
                            db.backup(target)
                        db.execute('INSERT INTO items VALUES (2)')
                installation = Installation(root, Path(candidate.name), 123, 1, journal)
                factory = ReferenceFactory(installation)
                def pool():
                    return OwnedConnections(factory, reader_budget=1, max_jobs=2, max_bytes=8, max_readers=1)
                runtime = pool()
                try:
                    with runtime.reader():
                        with self.assertRaises(Busy):
                            with maintenance(installation):
                                self.fail('restore admitted while runtime active')
                        self.assertFalse(runtime.close(0))
                        with self.assertRaises(Busy):
                            with maintenance(installation):
                                self.fail('restore admitted during incomplete drain')
                finally:
                    self.assertTrue(runtime.close(5))
                with maintenance(installation) as path:
                    with self.assertRaises(Busy):
                        pool()
                    with closing(sqlite3.connect(backup.as_uri()+'?mode=ro', uri=True, autocommit=True)) as source:
                        with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, autocommit=True)) as target:
                            source.backup(target)
                            self.assertEqual(target.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                            self.assertEqual(target.execute('PRAGMA journal_mode='+journal).fetchone(), (journal,))
                self.assertEqual(marker.read_bytes(), b'0')
                runtime = pool()
                try:
                    self.assertEqual(runtime.read(lambda db: db.execute('SELECT id FROM items').fetchall()), [(1,)])
                finally:
                    self.assertTrue(runtime.close(5))

    @unittest.skipUnless(os.name == 'nt', 'Windows native volume API')
    def test_windows_fixed_local_volume(self):
        with tempfile.TemporaryDirectory() as directory:
            _windows_fixed_volume(Path(directory).resolve())
        import ctypes
        drives = ctypes.windll.kernel32.GetLogicalDrives()
        for n in range(25, -1, -1):
            if not drives & (1 << n):
                with self.assertRaises(OwnershipError):
                    _windows_fixed_volume(Path(chr(65+n)+':/not-mounted'))
                break

    @unittest.skipUnless(os.name == 'nt', 'Windows native DACL API')
    def test_windows_acl_rejects_broad_allow(self):
        from dc03_windows_security import assert_private_acl
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            prepare_private_fixture(root)
            marker = root / MARKER
            marker.write_bytes(b'0')
            assert_private_acl(root)
            assert_private_acl(marker)
            subprocess.run(['icacls', str(marker), '/grant', '*S-1-1-0:(R)'], check=True, capture_output=True)
            with self.assertRaises(OwnershipError):
                InstallationOwner(root)
            subprocess.run(['icacls', str(marker), '/remove:g', '*S-1-1-0'], check=True, capture_output=True)
            with InstallationOwner(root):
                pass

if __name__ == '__main__':
    unittest.main()
