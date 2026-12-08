from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from derived_cache import CacheKey, DerivedCache, HEADER
from local_cas import StorageError
from storage_inventory import inventory
from storage_quota import Bytes, Quota

MIB=1024**2
def digest(raw): return hashlib.sha256(raw).hexdigest()


class CacheTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        db=sqlite3.connect(self.root/'packs.db')
        try:
            db.execute('CREATE TABLE canonical(data TEXT)')
            db.execute("INSERT INTO canonical VALUES ('science')")
            db.commit()
        finally: db.close()
        (self.root/'cache'/'derived-v1').mkdir(parents=True)
        (self.root/'cas'/'objects').mkdir(parents=True)
        self.canonical=self.root/'cas'/'objects'/'reference'
        self.canonical.write_bytes(b'canonical bytes')
        self.caps=Bytes(**{n:16*MIB for n in vars(Bytes())})
        self.policy=Quota(self.caps,64*MIB,4096)
        self.cache=DerivedCache(self.root,'packs.db',self.policy,max_entry=256)
        self.key=CacheKey(digest(b'source'),'thumbnail','1',digest(b'parameters'))

    def key_for(self,version):
        return CacheKey(self.key.source_digest,self.key.transform,version,self.key.parameters_digest)

    def test_roundtrip_immutable_and_read_only(self):
        self.assertIsNone(self.cache.get(self.key))
        self.assertTrue(self.cache.put(self.key,b'pixels'))
        path=self.cache._path(self.key)
        before=path.stat().st_mtime_ns
        self.assertEqual(self.cache.get(self.key),b'pixels')
        self.assertEqual(path.stat().st_mtime_ns,before)
        self.assertFalse(self.cache.put(self.key,b'pixels'))
        with self.assertRaisesRegex(StorageError,'cache key conflict'):
            self.cache.put(self.key,b'other pixels')
        self.assertEqual(self.cache.get(self.key),b'pixels')
        self.assertEqual(inventory(self.root,db_name='packs.db').used.cache,HEADER+6)

    def test_version_digest_parameters_separate_and_reconstruct(self):
        self.cache.put(self.key,b'v1')
        for k in (self.key_for('2'),CacheKey(digest(b'new source'),'thumbnail','1',self.key.parameters_digest),
                  CacheKey(self.key.source_digest,'thumbnail','1',digest(b'new parameters'))):
            self.assertIsNone(self.cache.get(k))
        self.assertTrue(self.cache.invalidate(self.key))
        self.assertFalse(self.cache.invalidate(self.key))
        self.assertIsNone(self.cache.get(self.key))
        self.assertTrue(self.cache.put(self.key,b'v1'))

    def test_corruption_miss_and_exact_repair(self):
        self.cache.put(self.key,b'pixels')
        p=self.cache._path(self.key)
        with p.open('r+b') as out:
            out.seek(-1,2);out.write(b'!')
        self.assertIsNone(self.cache.get(self.key))
        with self.assertRaises(StorageError): self.cache.put(self.key,b'pixels')
        self.assertTrue(self.cache.invalidate(self.key))
        self.assertTrue(self.cache.put(self.key,b'pixels'))
        self.assertEqual(self.cache.get(self.key),b'pixels')

    def test_quota_reserve_and_limit_refuse_without_publication(self):
        for config in (Quota(Bytes(),64*MIB,4096),Quota(self.caps,1,4096),
                       Quota(self.caps,64*MIB,2**62)):
            cache=DerivedCache(self.root,'packs.db',config)
            with self.assertRaises(StorageError): cache.put(self.key,b'pixels')
            self.assertIsNone(cache.get(self.key))
        with self.assertRaisesRegex(StorageError,'entry limit'):
            self.cache.put(self.key,b'x'*257)
        self.assertFalse(list(self.cache.directory.iterdir()))

    def test_failure_after_write_removes_temporary(self):
        with patch.object(self.cache,'_admit',side_effect=[None,StorageError('injected reserve loss')]):
            with self.assertRaisesRegex(StorageError,'injected reserve loss'):
                self.cache.put(self.key,b'pixels')
        self.assertFalse(list(self.cache.directory.iterdir()))
        self.assertEqual(self.canonical.read_bytes(),b'canonical bytes')
        self.assertIsNone(self.cache.get(self.key))

    def test_fifo_trim_counts_unknown_and_preserves_canonical(self):
        old,new=self.key,self.key_for('2')
        self.cache.put(old,b'old'); self.cache.put(new,b'new')
        os.utime(self.cache._path(old),ns=(1000000000,1000000000))
        os.utime(self.cache._path(new),ns=(2000000000,2000000000))
        unknown=self.root/'cache'/'unknown'
        unknown.write_bytes(b'unknown')
        with self.assertRaisesRegex(StorageError,'target unreachable'):
            self.cache.trim(0)
        self.assertEqual(self.cache.get(old),b'old')
        self.assertEqual(self.cache.trim(HEADER+3+7),1)
        self.assertIsNone(self.cache.get(old))
        self.assertEqual(self.cache.get(new),b'new')
        self.assertEqual(unknown.read_bytes(),b'unknown')
        self.assertEqual(self.canonical.read_bytes(),b'canonical bytes')
        with closing(sqlite3.connect(self.root/'packs.db')) as db:
            self.assertEqual(db.execute('SELECT data FROM canonical').fetchall(),[('science',)])

    def test_invalid_key_and_link_refuse(self):
        with self.assertRaises(StorageError):
            CacheKey('wrong','thumbnail','1',self.key.parameters_digest)
        with self.assertRaises(StorageError):
            CacheKey(self.key.source_digest,'../cas','1',self.key.parameters_digest)
        if os.name=='posix':
            os.link(self.canonical,self.cache._path(self.key))
            with self.assertRaises(StorageError): self.cache.invalidate(self.key)
            self.assertEqual(self.canonical.read_bytes(),b'canonical bytes')


    def test_bounded_trim_and_unknown_pending(self):
        for i in range(10):
            self.cache.put(self.key_for(str(i+1)),b'pixels')
        with self.assertRaisesRegex(StorageError,'bounded eviction'):
            self.cache.trim(0)
        self.assertEqual(len(list(self.cache.directory.glob('*.cache'))),10)
        step=self.cache.trim_step(0)
        self.assertEqual(step['removed'],8)
        self.assertEqual(step['examined'],8)
        self.assertLessEqual(step['read_bytes'],8*MIB)
        self.assertFalse(step['complete'])
        self.assertTrue(self.cache.trim_step(0)['complete'])
        for i in range(10):
            (self.cache.directory/f'.pending-{i:08d}').write_bytes(b'interrupted')
        unknown=self.cache.directory/'.pending-not-ours'
        unknown.write_bytes(b'unknown')
        self.assertEqual(self.cache.recover_pending(),dict(removed=8,remaining=2))
        self.assertEqual(self.cache.recover_pending(),dict(removed=2,remaining=0))
        self.assertEqual(unknown.read_bytes(),b'unknown')
        self.assertEqual(self.canonical.read_bytes(),b'canonical bytes')


if __name__=='__main__': unittest.main()
