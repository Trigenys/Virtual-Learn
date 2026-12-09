"""Synthetic contract probe, not a production connection factory or A/S/T schema."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


def open_fixture(path, *, reader, journal, application_id, version):
    """Existing trusted temporary fixture only; OS path/provenance gate is external."""
    if journal not in ('wal', 'delete'):
        raise ValueError('invalid journal')
    mode = 'ro' if reader else 'rw'
    db = sqlite3.connect(path.as_uri() + '?mode=' + mode + '&cache=private',
                         uri=True, autocommit=True)
    try:
        expected = {'foreign_keys': 1, 'recursive_triggers': 1,
                    'trusted_schema': 0, 'busy_timeout': 3000,
                    'synchronous': 2, 'cache_size': -8192,
                    'query_only': int(reader)}
        db.enable_load_extension(False)
        for key, value in expected.items():
            db.execute(f'PRAGMA {key}={value}')
        expected.update(journal_mode=journal, application_id=application_id,
                        user_version=version)
        for key, value in expected.items():
            if db.execute(f'PRAGMA {key}').fetchone() != (value,):
                raise RuntimeError(f'connection contract mismatch: {key}')
        if db.in_transaction:
            raise RuntimeError('unexpected active transaction')
        return db
    except BaseException:
        db.close()
        raise


class ConnectionContract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'fixture #?.db'
        # '?' is not a legal Windows filename; exercise URI escaping without it.
        self.path = self.path.with_name('fixture #.db')
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute('PRAGMA application_id=123456')
            db.execute('PRAGMA user_version=7')
            db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE child(p INTEGER REFERENCES parent(id))')

    def op(self, reader=False, journal='delete', application_id=123456, version=7):
        return open_fixture(self.path, reader=reader, journal=journal,
                            application_id=application_id, version=version)

    def test_each_connection_enforces_fk(self):
        for _ in range(2):
            with closing(self.op()) as db:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute('INSERT INTO child VALUES (42)')

    def test_reader_has_native_readonly_even_if_query_only_disabled(self):
        with closing(self.op(reader=True)) as db:
            db.execute('PRAGMA query_only=OFF')
            with self.assertRaises(sqlite3.OperationalError) as err:
                db.execute('INSERT INTO parent VALUES (1)')
            self.assertEqual(err.exception.sqlite_errorcode & 255, sqlite3.SQLITE_READONLY)

    def test_wrong_profile_or_version_is_rejected(self):
        for kwargs in ({'application_id': 123457}, {'version': 8}):
            with self.subTest(**kwargs), self.assertRaisesRegex(RuntimeError, 'contract mismatch'):
                self.op(**kwargs)

    def test_missing_database_not_created(self):
        self.path = self.path.with_name('absent.db')
        for reader in (False, True):
            with self.assertRaises(sqlite3.OperationalError):
                self.op(reader=reader)
        self.assertFalse(self.path.exists())

    def test_journal_mismatch_does_not_switch_mode(self):
        with self.assertRaisesRegex(RuntimeError, 'journal_mode'):
            self.op(journal='wal')
        with closing(self.op()) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone(), ('delete',))

    def test_wal_readonly_reads_committed_data(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as setup:
            self.assertEqual(setup.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
        with closing(self.op(journal='wal')) as writer:
            writer.execute('INSERT INTO parent VALUES (1)')
            with closing(self.op(reader=True, journal='wal')) as reader:
                self.assertEqual(reader.execute('SELECT id FROM parent').fetchall(), [(1,)])

    def test_extension_disabled(self):
        with closing(self.op()) as db:
            with self.assertRaisesRegex(sqlite3.OperationalError, 'not authorized'):
                db.execute("SELECT load_extension('not-a-real-extension')")

    def test_foreign_keys_noop_inside_transaction(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute('PRAGMA foreign_keys=OFF')
            db.execute('BEGIN')
            db.execute('PRAGMA foreign_keys=ON')
            self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone(), (0,))
            db.execute('ROLLBACK')


if __name__ == '__main__':
    unittest.main()
