"""Native local admission diagnostics; requires cc and SQLite development headers."""
import os
import pathlib
import shlex
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing


class NativeAdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.probe = pathlib.Path(temp.name) / 'probe'
        flags = shlex.split(subprocess.check_output(['pkg-config', '--cflags', '--libs', 'sqlite3'], text=True))
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        str(pathlib.Path(__file__).with_name('dc02_native_admission.c')),
                        *flags, '-o', str(cls.probe)], check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.db = self.root / 'fixture #.db'
        with closing(sqlite3.connect(self.db, autocommit=True)) as db:
            db.executescript('PRAGMA application_id=123456; PRAGMA user_version=7; CREATE TABLE fixture(id INTEGER);')

    def check(self, role, path, journal, code, output):
        result = subprocess.run([str(self.probe), role, str(path), journal], capture_output=True, text=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout.strip()), (code, output), result.stderr)

    def test_reader_and_writer_and_rollback(self):
        self.check('reader', self.db, 'delete', 0, 'FIXTURE_ADMITTED')
        self.check('writer', self.db, 'delete', 0, 'FIXTURE_ADMITTED')
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM fixture').fetchone(), (0,))

    def test_missing_not_created(self):
        missing = self.root / 'missing.db'
        self.check('writer', missing, 'delete', 2, 'OPEN_REFUSED')
        self.assertFalse(missing.exists())

    def test_identity_mismatch(self):
        with closing(sqlite3.connect(self.db, autocommit=True)) as db:
            db.execute('PRAGMA user_version=8')
        self.check('writer', self.db, 'delete', 2, 'IDENTITY_OR_JOURNAL_MISMATCH')

    def test_journal_mismatch_does_not_switch(self):
        self.check('writer', self.db, 'wal', 2, 'IDENTITY_OR_JOURNAL_MISMATCH')
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone(), ('delete',))

    def test_wal_reader_and_writer(self):
        with closing(sqlite3.connect(self.db, autocommit=True)) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
        self.check('writer', self.db, 'wal', 0, 'FIXTURE_ADMITTED')
        self.check('reader', self.db, 'wal', 0, 'FIXTURE_ADMITTED')

    @unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'unprivileged POSIX required')
    def test_readwrite_fallback_refused(self):
        self.db.chmod(0o400)
        self.addCleanup(self.db.chmod, 0o600)
        self.check('reader', self.db, 'delete', 0, 'FIXTURE_ADMITTED')
        self.check('writer', self.db, 'delete', 2, 'MODE_MISMATCH')

    @unittest.skipUnless(os.name == 'posix', 'POSIX symlink fixture')
    def test_symlink_refused(self):
        alias = self.root / 'alias.db'
        alias.symlink_to(self.db)
        self.check('reader', alias, 'delete', 2, 'OPEN_REFUSED')


if __name__ == '__main__':
    unittest.main()
