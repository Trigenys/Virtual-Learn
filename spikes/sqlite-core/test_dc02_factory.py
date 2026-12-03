import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from dc02_connection_factory import AdmissionError, Installation, ReferenceFactory


class FactoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.install = Installation(self.root, Path('fixture #.db'), 123456, 7, 'delete')
        self.path = self.root / self.install.relative_db
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute('PRAGMA application_id=123456')
            db.execute('PRAGMA user_version=7')
            db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE child(p INTEGER REFERENCES parent(id))')
        self.factory = ReferenceFactory(self.install)

    def test_foreign_keys_per_lease(self):
        for _ in range(2):
            with self.factory.lease('writer') as db:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute('INSERT INTO child VALUES (99)')

    def test_reader_denies_writes(self):
        with self.factory.lease('reader') as db:
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute('INSERT INTO parent VALUES (1)')

    def test_pragma_mutation_and_attach_denied(self):
        with self.factory.lease('writer') as db:
            for sql in ('PRAGMA foreign_keys=OFF', 'PRAGMA query_only=OFF',
                        'PRAGMA journal_mode=WAL', 'PRAGMA writable_schema=ON',
                        "ATTACH DATABASE ':memory:' AS extra", 'DETACH DATABASE main',
                        "SELECT load_extension('missing')"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                    db.execute(sql)
            self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone(), (1,))

    def test_commit_and_read(self):
        with self.factory.lease('writer') as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO parent VALUES (1)')
            db.execute('COMMIT')
        with self.factory.lease('reader') as db:
            self.assertEqual(db.execute('SELECT id FROM parent').fetchall(), [(1,)])

    def test_uncommitted_work_rolled_back_and_handle_closed(self):
        with self.factory.lease('writer') as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO parent VALUES (1)')
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute('SELECT 1')
        with self.factory.lease('reader') as reader:
            self.assertEqual(reader.execute('SELECT count(*) FROM parent').fetchone(), (0,))

    def test_exception_rolls_back(self):
        with self.assertRaisesRegex(ValueError, 'fixture'):
            with self.factory.lease('writer') as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('INSERT INTO parent VALUES (1)')
                raise ValueError('fixture')
        with self.factory.lease('reader') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM parent').fetchone(), (0,))

    def test_identity_and_journal_mismatch(self):
        for changes in ({'application_id': 1}, {'version': 8}, {'journal': 'wal'}):
            with self.subTest(**changes), self.assertRaises(AdmissionError):
                with ReferenceFactory(replace(self.install, **changes)).lease('writer'):
                    self.fail('unexpected admission')
        with self.factory.lease('reader') as db:
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone(), ('delete',))

    def test_missing_and_traversal_and_absolute(self):
        for path in (Path('missing.db'), Path('../other.db'), self.path):
            with self.subTest(path=path), self.assertRaises(AdmissionError):
                with ReferenceFactory(replace(self.install, relative_db=path)).lease('writer'):
                    self.fail('unexpected admission')
        self.assertFalse((self.root / 'missing.db').exists())

    def test_symlink_refused(self):
        alias = self.root / 'alias.db'
        try:
            alias.symlink_to(self.path)
        except OSError as exc:
            self.skipTest(f'OS disallows symlink fixture: {exc}')
        with self.assertRaises(AdmissionError):
            with ReferenceFactory(replace(self.install, relative_db=Path('alias.db'))).lease('reader'):
                self.fail('unexpected admission')

    def test_invalid_policy_and_roles(self):
        for changes in ({'version': True}, {'application_id': 0}, {'journal': 'off'}):
            with self.subTest(**changes), self.assertRaises(AdmissionError):
                with ReferenceFactory(replace(self.install, **changes)).lease('writer'):
                    self.fail('unexpected admission')
        for role in ('bootstrap', 'maintenance', 'unknown'):
            with self.subTest(role=role), self.assertRaises(AdmissionError):
                with self.factory.lease(role):
                    self.fail('unexpected admission')

    def test_wal_read_after_commit(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as setup:
            self.assertEqual(setup.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
        factory = ReferenceFactory(replace(self.install, journal='wal'))
        with factory.lease('writer') as writer:
            writer.execute('INSERT INTO parent VALUES (1)')
            with factory.lease('reader') as reader:
                self.assertEqual(reader.execute('SELECT id FROM parent').fetchall(), [(1,)])


if __name__ == '__main__':
    unittest.main()
