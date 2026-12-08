"""Explicit composed-checkout gate (ST-08 + DC-03 #85 + DB-06 #100).

Not auto-discovered on any one uncomposed branch. Run with the selected
reference modules on PYTHONPATH after reviewing the dependency composition.
"""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import migration_runner as runner
from dc02_connection_factory import Installation, ReferenceFactory
from dc03_connections import Busy
from dc03_owner import InstallationOwner, MARKER
from dc03_runtime import RuntimeConnections
from dc03_test_fixtures import prepare_private_fixture
from local_cas import StorageError
from storage_dc03_bridge import submit_sql, migrate_owned
from storage_quota import Bytes, Quota

MIB=1024**2
CAPS=Bytes(**{n:64*MIB for n in vars(Bytes())})
POLICY=Quota(CAPS,128*MIB,4096)
GROWTH=Bytes(db=MIB,wal=MIB,journal=MIB)
LIMITS=dict(reserve_bytes=4096,wal_notice_bytes=1,max_queue_age=5,
            checkpoint_interval=1,reader_budget=5,max_jobs=4,max_bytes=65536,max_readers=1)


class StorageIntegration(unittest.TestCase):
    def make(self,journal):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root=Path(t.name).resolve()
        prepare_private_fixture(root)
        marker=root/MARKER
        marker.write_bytes(b'0')
        marker.chmod(0o600)
        path=root/'candidate.sqlite'
        with InstallationOwner(root):
            runner.migrate(path,'A',app_version='st08',target=1,journal_mode=journal)
            with closing(sqlite3.connect(path,autocommit=True)) as db:
                db.execute('CREATE TABLE quota_fixture(v TEXT)')
                db.execute("INSERT INTO quota_fixture VALUES ('committed')")
        return Installation(root,Path(path.name),runner.APPLICATION_ID['A'],1,journal)

    def exercise(self,journal):
        installation=self.make(journal)
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        tiny=Quota(CAPS,1,4096)
        def insert(db):
            return db.execute("INSERT INTO quota_fixture VALUES ('new')").rowcount
        try:
            with self.assertRaisesRegex(StorageError,'global quota'):
                submit_sql(pool,lambda db:self.fail('refused callback ran'),size=1,policy=tiny,growth=GROWTH).result(10)
            with patch('storage_dc03_bridge._preflight',side_effect=[None,StorageError('injected reserve loss')]):
                with self.assertRaisesRegex(StorageError,'reserve loss'):
                    submit_sql(pool,insert,size=1,policy=POLICY,growth=GROWTH).result(10)
            self.assertEqual(pool.read(lambda db:db.execute('SELECT v FROM quota_fixture').fetchall()),[('committed',)])
            self.assertEqual(submit_sql(pool,insert,size=1,policy=POLICY,growth=GROWTH).result(10),1)
            with self.assertRaises(Busy):
                migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
        finally:
            self.assertTrue(pool.close(10))
        with self.assertRaisesRegex(StorageError,'global quota'):
            migrate_owned(installation,runner,'A',policy=tiny,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
        self.assertFalse((installation.root/'backups').exists())
        result=migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
        self.assertEqual(result['from'],1)
        self.assertEqual(result['to'],runner.steps('A')[-1].version)
        self.assertTrue(Path(result['backup']).is_file())
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture ORDER BY rowid').fetchall(),[('committed',),('new',)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_wal(self): self.exercise('wal')
    def test_delete(self): self.exercise('delete')


if __name__=='__main__': unittest.main()
