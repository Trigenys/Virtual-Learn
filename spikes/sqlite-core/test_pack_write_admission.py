import hashlib
import io
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from local_cas import LocalCAS, StorageError, CHUNK
from storage_admission import PackWriteAdmission, ZipQuota
from storage_inventory import inventory
from storage_quota import Bytes, Quota

MIB=1024*1024


class PackWriteAdmissionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.db=self.root/'packs.db'
        self.conn=sqlite3.connect(self.db)
        self.addCleanup(self.conn.close)
        self.conn.execute('CREATE TABLE fixture(v BLOB)')
        self.conn.execute('INSERT INTO fixture VALUES(?)',(b'committed',))
        self.conn.commit()
        self.cas=LocalCAS(self.root/'cas')
        self.caps=Bytes(db=16*MIB,wal=16*MIB,journal=16*MIB,cas=16*MIB,
                        staging=16*MIB,cache=16*MIB,backups=16*MIB,other=16*MIB)
        self.config=ZipQuota(Quota(self.caps,64*MIB,4096),Bytes(db=4096,wal=4096,journal=4096))
        self.gate=PackWriteAdmission(self.config,self.db,self.cas.root)
        self.data=b'a'*(CHUNK+1)
        self.digest=hashlib.sha256(self.data).hexdigest()

    def test_asset_success_and_accounting(self):
        self.gate.before_asset(len(self.data))
        p=self.cas.put(io.BytesIO(self.data),self.digest,len(self.data),budget=self.gate.free)
        self.assertEqual(p.read_bytes(),self.data)
        used=inventory(self.root,db_name=self.db.name).used
        self.assertEqual(used.cas,len(self.data))
        self.assertEqual(used.staging,0)

    def test_asset_counts_coexisting_copy(self):
        used=inventory(self.root,db_name=self.db.name).used.total()
        gate=PackWriteAdmission(ZipQuota(Quota(self.caps,used+2*len(self.data)-1,4096),self.config.sql),self.db,self.cas.root)
        with self.assertRaisesRegex(StorageError,'global quota'):
            gate.before_asset(len(self.data))
        self.assertFalse(list(self.cas.staging.iterdir()))
        self.assertFalse(list(self.cas.objects.rglob(self.digest)))

    def test_cache_backup_and_unknown_files_count(self):
        for name in ('cache','backups','unclassified'):
            p=self.root/name;p.mkdir();(p/'content').write_bytes(b'x'*17)
        used=inventory(self.root,db_name=self.db.name).used
        self.assertEqual((used.cache,used.backups,used.other),(17,17,17))
        gate=PackWriteAdmission(ZipQuota(Quota(self.caps,used.total()+self.config.sql.total()-1,4096),self.config.sql),self.db,self.cas.root)
        with self.assertRaisesRegex(StorageError,'global quota'):
            gate.before_sql()

    def test_refusal_during_copy_does_not_publish(self):
        self.gate.before_asset(len(self.data))
        disk=shutil.disk_usage(self.root)
        enough=disk._replace(free=4096+len(self.data))
        low=disk._replace(free=4095)
        with patch('storage_admission.shutil.disk_usage',side_effect=[enough,enough,low]):
            with self.assertRaisesRegex(StorageError,'volume reserve'):
                self.cas.put(io.BytesIO(self.data),self.digest,len(self.data),budget=self.gate.free)
        self.assertFalse(list(self.cas.staging.iterdir()))
        self.assertFalse(list(self.cas.objects.rglob(self.digest)))

    def test_commit_refusal_and_transaction_rollback(self):
        self.gate.before_sql()
        disk=shutil.disk_usage(self.root)
        for journal in ('DELETE','WAL'):
            with self.subTest(journal=journal):
                self.conn.execute('PRAGMA journal_mode='+journal)
                self.gate.before_sql()
                with patch('storage_admission.shutil.disk_usage',return_value=disk._replace(free=4096+self.config.sql.total()-1)):
                    with self.assertRaisesRegex(StorageError,'volume reserve'):
                        with self.conn:
                            self.conn.execute('INSERT INTO fixture VALUES(?)',(b'refused',))
                            self.gate.before_commit()
                self.assertEqual(self.conn.execute('SELECT v FROM fixture').fetchall(),[(b'committed',)])
                self.assertEqual(self.conn.execute('PRAGMA integrity_check').fetchone(),('ok',))
                self.gate.before_sql()
                with self.conn:
                    self.conn.execute('INSERT INTO fixture VALUES(?)',(b'recovered',))
                    self.gate.before_commit()
                self.assertEqual(self.conn.execute('SELECT count(*) FROM fixture').fetchone(),(2,))
                with self.conn:
                    self.conn.execute('DELETE FROM fixture WHERE v=?',(b'recovered',))

    def test_layout_and_invalid_sizes(self):
        with self.assertRaisesRegex(StorageError,'one private layout'):
            PackWriteAdmission(self.config,self.db,self.root/'wrong-cas')
        for size in (True,-1,1.5):
            with self.subTest(size=size),self.assertRaises(StorageError):
                self.gate.before_asset(size)


if __name__=='__main__': unittest.main()
