import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from local_cas import LocalCAS, StorageError, CHUNK
from pack_archive import ArchiveIdentity, Limits
from storage_admission import ZipQuota, ZipAdmission
from storage_quota import Bytes, Quota

MIB=1024*1024

class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.db=self.root/'packs.db'
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE fixture(v BLOB)')
        c.close()
        self.cas=LocalCAS(self.root/'cas')
        self.data=b'asset'*20000
        self.h=hashlib.sha256(self.data).hexdigest()
        self.raw=b'manifest'
        self.parsed={'assets':[{'sha256':self.h,'size':len(self.data)}]}
        self.identity=ArchiveIdentity('a'*64,128)
        self.limits=Limits(reserve=1)
        self.caps=Bytes(db=64*MIB,wal=64*MIB,journal=64*MIB,cas=64*MIB,
                        staging=64*MIB,cache=64*MIB,backups=64*MIB,other=64*MIB)
        self.config=ZipQuota(Quota(self.caps,128*MIB,4096),Bytes(db=4096,wal=4096,journal=4096))

    def start(self,config=None,cas_root=None):
        return ZipAdmission(config or self.config,self.db,cas_root or self.cas.root,
                            self.limits,self.identity,self.raw,self.parsed)

    def test_explicit_reserve_and_phase_order(self):
        admission=self.start()
        self.assertEqual(admission.limits.reserve,4096)
        with self.assertRaisesRegex(StorageError,'invalid quota phase'):
            admission.before_sql()
        admission.before_cas()
        self.cas.put(io.BytesIO(self.data),self.h,len(self.data),budget=admission.cas_budget)
        admission.before_sql()
        admission.before_commit()
        self.assertEqual(self.cas.verify(self.h,len(self.data)).read_bytes(),self.data)

    def test_quota_rejects_before_staging(self):
        config=ZipQuota(Quota(self.caps,1,4096),self.config.sql)
        with self.assertRaisesRegex(StorageError,'global quota'):
            self.start(config)
        self.assertEqual(list(self.cas.staging.iterdir()),[])

    def test_layout_mismatch_rejected(self):
        with self.assertRaisesRegex(StorageError,'private layout'):
            self.start(cas_root=self.root/'different')

    def test_phase_recounts_new_files(self):
        admission=self.start()
        (self.root/'backups').mkdir()
        with (self.root/'backups'/'large').open('wb') as f:
            f.truncate(self.caps.backups+1)
        with self.assertRaisesRegex(StorageError,'category quota: backups'):
            admission.before_cas()
        self.assertEqual(list(self.cas.staging.iterdir()),[])

    def test_mid_copy_budget_failure_does_not_publish(self):
        admission=self.start()
        admission.before_cas()
        with patch.object(admission,'cas_budget',wraps=admission.cas_budget) as checked:
            def check(n):
                if checked.call_count >= 3:
                    raise StorageError('injected reserve loss')
                admission._free(n)
            checked.side_effect=check
            with self.assertRaisesRegex(StorageError,'injected reserve loss'):
                self.cas.put(io.BytesIO(self.data),self.h,len(self.data),budget=checked)
        self.assertFalse(self.cas.path(self.h).exists())
        self.assertEqual(list(self.cas.staging.iterdir()),[])

    def test_free_reserve_rechecked_before_commit(self):
        admission=self.start()
        admission.before_cas()
        admission.before_sql()
        from types import SimpleNamespace
        with patch('storage_admission.shutil.disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(StorageError,'volume reserve'):
                admission.before_commit()

if __name__=='__main__': unittest.main()
