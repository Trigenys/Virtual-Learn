import hashlib
import io
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from local_cas import LocalCAS,StorageError
import test_core as core

SYMLINK_PRIVILEGE_SKIP='symlink privilege absent (WinError 1314)'

class CAS(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.cas=LocalCAS(self.tmp.name,max_object=1024);self.data=b'asset fixture';self.h=hashlib.sha256(self.data).hexdigest();self.n=len(self.data)
  self.c=core.Core('test_schema');self.c.setUp();self.addCleanup(self.c.doCleanups);self.db=self.c.db
  self.db.executescript(Path(__file__).with_name('013_asset_registry.sql').read_text());self.release=self.new_release('1')
 def new_release(self,version):
  r=core.uid();self.c.put('content_releases',release_id=r,pack_code='fixture',version=version,manifest_digest=core.H,resolved_dependency_digest=core.H,schema_version=1,status='fixture');self.db.commit();return r
 def put(self,data=None,**kw):return self.cas.put(io.BytesIO(self.data if data is None else data),self.h,self.n,**kw)
 def register(self,r=None,**kw):self.cas.register(self.db,r or self.release,self.h,self.n,'model',1,**kw)
 def count(self,t):return self.db.execute('SELECT count(*) FROM '+t).fetchone()[0]
 def test_dedup(self):
  p=self.put();self.assertEqual(self.put(),p);self.assertEqual(p.read_bytes(),self.data);self.assertEqual(len(list(self.cas.objects.glob('*/*'))),1)
 def test_shared_reference(self):
  self.put();self.register();self.register();self.register(self.new_release('2'));self.assertEqual(self.count('asset_objects'),1);self.assertEqual(self.count('pack_asset_references'),2)
 def test_wrong_hash(self):
  with self.assertRaises(StorageError):self.put(b'x'*self.n)
  self.assertFalse(self.cas.path(self.h).exists());self.assertEqual(list(self.cas.staging.iterdir()),[])
 def test_size_mismatch(self):
  for data in (self.data[:-1],self.data+b'x'):
   with self.assertRaises(StorageError):self.put(data)
  self.assertFalse(self.cas.path(self.h).exists())
 def test_object_limit(self):
  with self.assertRaises(StorageError):self.cas.put(io.BytesIO(b''),self.h,1025)
 def test_invalid_path(self):
  for h in ('../escape','A'*64,'0'*63):
   with self.assertRaises(StorageError):self.cas.path(h)
 def test_symlink(self):
  p=self.cas.path(self.h)
  try:p.symlink_to(Path(self.tmp.name)/'outside')
  except OSError as e:
   if getattr(e,'winerror',None)==1314:self.skipTest(SYMLINK_PRIVILEGE_SKIP)
   raise
  with self.assertRaises(StorageError):self.put()
 def test_hardlink(self):
  p=self.put();other=Path(self.tmp.name)/'alias';os.link(p,other)
  with self.assertRaises(StorageError):self.cas.verify(self.h,self.n)
  with self.assertRaises(StorageError):self.put()
  self.assertEqual(other.read_bytes(),self.data)
 def test_corrupt_existing(self):
  p=self.put();p.write_bytes(b'x'*self.n)
  with self.assertRaises(StorageError):self.put()
  self.assertEqual(p.read_bytes(),b'x'*self.n)
 def test_interrupted_staging(self):
  def fail():raise RuntimeError('interrupted')
  with self.assertRaises(RuntimeError):self.put(fail=fail)
  self.assertFalse(self.cas.path(self.h).exists());self.assertEqual(list(self.cas.staging.iterdir()),[])
 def test_missing_file(self):
  with self.assertRaises(StorageError):self.register()
  self.assertEqual(self.count('asset_objects'),0)
 def test_register_rollback(self):
  p=self.put()
  def fail():raise RuntimeError('interrupted')
  with self.assertRaises(RuntimeError):self.register(fail=fail)
  self.assertEqual(self.count('asset_objects'),0);self.assertEqual(self.count('pack_asset_references'),0);self.assertTrue(p.exists());self.register()
 def test_unknown_release(self):
  self.put()
  with self.assertRaises(sqlite3.IntegrityError):self.register(core.uid())
  self.assertEqual(self.count('asset_objects'),0)
 def test_no_gc(self):
  self.put();self.register()
  for sql in ('DELETE FROM asset_objects','DELETE FROM pack_asset_references','UPDATE asset_objects SET byte_size=0'):
   with self.assertRaises(sqlite3.IntegrityError):self.db.execute(sql)
  self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(),[])
if __name__=='__main__':unittest.main(verbosity=2)
