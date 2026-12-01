"""Fixture trust: pinned hashes in memory, not a signature or TUF implementation."""
import hashlib
import io
import json
import sqlite3
import unittest
from pathlib import Path
from local_cas import StorageError
from pack_lifecycle import Packs
import test_local_cas as cas_tests

class PackTests(unittest.TestCase):
 def setUp(self):
  self.c=cas_tests.CAS('test_dedup');self.c.setUp();self.addCleanup(self.c.doCleanups);self.db=self.c.db;self.cas=self.c.cas
  self.db.executescript(Path(__file__).with_name('014_pack_lifecycle.sql').read_text());self.trusted=set();self.p=Packs(self.db,self.cas,'win-x64',lambda raw: self.hash(raw) in self.trusted);self.c.put()
 def hash(self,raw):return hashlib.sha256(raw).hexdigest()
 def raw(self,pack='pct',version='1',seq=1,deps=(),**kw):
  obj=dict(v=1,pack=pack,version=version,platform='win-x64',sequence=seq,assets=[dict(sha256=self.c.h,size=self.c.n,media_type='model/gltf-binary',purpose='model')],dependencies=list(deps));obj.update(kw);raw=json.dumps(obj,separators=(',',':')).encode();self.trusted.add(self.hash(raw));return raw
 def stage(self,*args,**kw):return self.p.stage(self.raw(*args,**kw),1)
 def count(self,t):return self.db.execute('SELECT count(*) FROM '+t).fetchone()[0]
 def active(self):return self.db.execute('SELECT version FROM vw_active_packs WHERE pack_code=?',('pct',)).fetchone()
 def reject(self,fn):
  with self.assertRaises((StorageError,sqlite3.IntegrityError)):fn()
 def test_stage_and_activate(self):
  raw=self.raw();r=self.p.stage(raw,1);self.assertIsNone(self.active());self.assertEqual(self.p.stage(raw,2),r);self.p.activate(r,3);self.p.activate(r,4);self.assertEqual(self.active(),('1',));self.assertEqual(self.count('installation_operations'),2)
 def test_upgrade_retains_previous(self):
  a=self.stage();self.p.activate(a,2);b=self.stage(version='2',seq=2);self.p.activate(b,3);self.assertEqual(self.active(),('2',));self.assertEqual(self.count('pack_manifests'),2);self.assertEqual(self.count('asset_objects'),1);self.assertEqual(self.db.execute('SELECT state FROM installed_packs WHERE release_id=?',(a,)).fetchone(),('superseded',))
 def test_activation_rollback(self):
  a=self.stage();self.p.activate(a,2);b=self.stage(version='2',seq=2)
  def fail():raise RuntimeError('injected')
  with self.assertRaises(RuntimeError):self.p.activate(b,3,fail=fail)
  self.assertEqual(self.active(),('1',));self.assertEqual(self.db.execute('SELECT state FROM installed_packs WHERE release_id=?',(b,)).fetchone(),('verified',))
 def test_stage_rollback(self):
  def fail():raise RuntimeError('injected')
  with self.assertRaises(RuntimeError):self.p.stage(self.raw(),1,fail=fail)
  self.assertEqual(self.count('pack_manifests'),0);self.assertEqual(self.count('pack_asset_references'),0);self.assertTrue(self.cas.path(self.c.h).exists())
 def test_rollback_version_rejected(self):
  a=self.stage(version='2',seq=2);self.p.activate(a,2);b=self.stage();self.reject(lambda:self.p.activate(b,3));self.assertEqual(self.active(),('2',))
 def test_untrusted_and_tampered(self):
  raw=self.raw();self.reject(lambda:self.p.stage(raw+b' ',1));r=self.p.stage(raw,1);self.trusted.clear();self.reject(lambda:self.p.activate(r,2));self.assertIsNone(self.active())
 def test_wrong_platform(self):self.reject(lambda:self.p.stage(self.raw(platform='linux-x64'),1))
 def test_missing_dependency(self):self.reject(lambda:self.stage(deps=['1'*64]))
 def test_exact_transitive_dependency(self):
  a=self.raw(pack='core');self.p.stage(a,1);b=self.raw(pack='instruments',deps=[self.hash(a)]);self.p.stage(b,1);r=self.stage(deps=[self.hash(b)]);self.p.activate(r,2);self.assertEqual(self.count('pack_dependencies'),2);self.assertEqual(self.active(),('1',))
 def test_dependency_conflict(self):
  a=self.raw(pack='core');self.p.stage(a,1);b=self.raw(pack='core',version='2',seq=2);self.p.stage(b,1);c=self.raw(pack='instruments',deps=[self.hash(a)]);self.p.stage(c,1);self.reject(lambda:self.stage(deps=[self.hash(c),self.hash(b)]))
 def test_revoked_dependency(self):
  a=self.raw(pack='core');self.p.stage(a,1);r=self.stage(deps=[self.hash(a)]);self.trusted.remove(self.hash(a));self.reject(lambda:self.p.activate(r,2))
 def test_corrupt_asset(self):
  a=self.stage();self.cas.path(self.c.h).write_bytes(b'bad');self.reject(lambda:self.p.activate(a,2));self.assertIsNone(self.active())
 def test_duplicate_descriptor(self):
  obj=json.loads(self.raw());obj['assets']*=2;raw=json.dumps(obj).encode();self.trusted.add(self.hash(raw));self.reject(lambda:self.p.stage(raw,1))
 def test_reuse_same_version_other_bytes(self):
  self.stage();self.reject(lambda:self.stage(seq=2))
 def test_sealed_manifest(self):
  r=self.stage();self.reject(lambda:self.db.execute('UPDATE pack_manifests SET sequence=99'));self.reject(lambda:self.db.execute('UPDATE content_releases SET version=? WHERE release_id=?',('changed',r)));self.reject(lambda:self.db.execute('INSERT INTO pack_asset_references VALUES(?,?,?)',(r,bytes.fromhex(self.c.h),'extra')))
 def test_integrity(self):
  r=self.stage();self.p.activate(r,2);self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(self.db.execute('PRAGMA integrity_check').fetchone(),('ok',))
if __name__=='__main__':unittest.main(verbosity=2)
