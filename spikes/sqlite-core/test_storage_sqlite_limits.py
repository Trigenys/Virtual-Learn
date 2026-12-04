"""SQLite laboratory probes: logical page limit, not physical ENOSPC."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing


class SQLiteLimitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'probe.db'

    def connect(self):
        return sqlite3.connect(self.path, isolation_level=None)

    def test_main_page_limit_does_not_limit_wal(self):
        with closing(self.connect()) as db:
            db.execute('PRAGMA page_size=1024')
            self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            db.execute('PRAGMA wal_autocheckpoint=0')
            db.execute('CREATE TABLE probe(id INTEGER PRIMARY KEY, value INTEGER)')
            db.execute('INSERT INTO probe VALUES(1,0)')
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            pages = db.execute('PRAGMA page_count').fetchone()[0]
            self.assertEqual(db.execute(f'PRAGMA max_page_count={pages}').fetchone()[0], pages)
            before = self.path.stat().st_size
            for i in range(1,33):
                db.execute('UPDATE probe SET value=? WHERE id=1', (i,))
            wal = self.path.with_name(self.path.name+'-wal').stat().st_size
            self.assertEqual(db.execute('PRAGMA page_count').fetchone()[0], pages)
            self.assertEqual(self.path.stat().st_size, before)
            self.assertGreater(wal, before)
            self.assertEqual(db.execute('SELECT value FROM probe').fetchone(), (32,))

    def test_logical_sqlite_full_preserves_committed_row(self):
        for mode in ('DELETE','WAL'):
            with self.subTest(mode=mode):
                path = self.path.with_name(mode.lower()+'.db')
                with closing(sqlite3.connect(path,isolation_level=None)) as db:
                    self.assertEqual(db.execute(f'PRAGMA journal_mode={mode}').fetchone()[0],mode.lower())
                    db.execute('CREATE TABLE probe(id INTEGER PRIMARY KEY, value BLOB)')
                    db.execute('INSERT INTO probe VALUES(1,?)',(b'committed',))
                    pages = db.execute('PRAGMA page_count').fetchone()[0]
                    self.assertEqual(db.execute(f'PRAGMA max_page_count={pages}').fetchone()[0],pages)
                    db.execute('BEGIN IMMEDIATE')
                    with self.assertRaises(sqlite3.Error) as raised:
                        db.execute('INSERT INTO probe VALUES(2,zeroblob(1048576))')
                    self.assertEqual(raised.exception.sqlite_errorcode,sqlite3.SQLITE_FULL)
                    if db.in_transaction:
                        db.rollback()
                with closing(sqlite3.connect(path)) as reopened:
                    self.assertEqual(reopened.execute('SELECT * FROM probe').fetchall(),[(1,b'committed')])
                    self.assertEqual(reopened.execute('PRAGMA integrity_check').fetchone(),('ok',))

if __name__ == '__main__':
    unittest.main()
