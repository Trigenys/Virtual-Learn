"""Synthetic offline SIS ledger tests; not external provider integration."""
import hashlib
import sqlite3
import unittest
from pathlib import Path
import test_evaluation as ev
from test_core import uid,H

class Interop(unittest.TestCase):
 def setUp(self):
  self.e=ev.Evaluation('test_integrity');self.e.setUp();self.addCleanup(self.e.doCleanups);self.d=self.e.d
  self.d.executescript(Path(__file__).with_name('011_interop.sql').read_text())
  self.system,self.scope=uid(),uid();self.put('external_systems',system_id=self.system,kind='schoolos',status='configured');self.bind(self.scope,self.e.r)
 def put(self,t,**kw):self.e.put(t,**kw)
 def bind(self,scope,r,tenant='tenant',namespace='school'):
  self.put('external_scopes',scope_id=scope,system_id=self.system,source_tenant_id=tenant,namespace_scope=namespace,org_id=r['org'],school_id=r['school'])
 def mapping(self,kind,local,external='external',version=1,scope=None):
  m=uid();self.put('identity_mappings',mapping_id=m,scope_id=scope or self.scope,entity_type=kind,external_id=external,local_id=local,mapping_version=version,status='active');return m
 def snapshot(self,rev=1,snapshot='snapshot',scope=None,**kw):
  i=uid();v=dict(import_id=i,scope_id=scope or self.scope,snapshot_id=snapshot,source_revision=rev,digest=H,status='staged',created_at=10,mode='complete');v.update(kw);self.put('roster_imports',**v);return i
 def reject(self,fn):
  with self.assertRaises(sqlite3.IntegrityError):fn()
 def ready(self):
  sel,e,rev,rs=self.e.complete();self.e.authorize(rs[0],sel)
  student,enrollment=self.d.execute('SELECT student_id,enrollment_id FROM vw_official_student_results WHERE result_id=?',(rs[0],)).fetchone()
  sm=self.mapping('student',student);em=self.mapping('enrollment',enrollment);return sel,e,rev,rs,sm,em
 def queue(self,result,sm,em,version=1,prev=None,**kw):
  p=uid();v=dict(publication_id=p,result_id=result,scope_id=self.scope,student_mapping_id=sm,enrollment_mapping_id=em,external_assessment_ref='assessment',publication_version=version,idempotency_key=hashlib.sha256(result).digest(),payload=b'fixture only',state='blocked',created_at=25,supersedes_publication_id=prev);v.update(kw);self.put('grade_publications',**v);return p
 def test_scope_wrong_org(self):
  other=self.e.p.roster(self.d);r=dict(self.e.r,org=other['org']);self.reject(lambda:self.bind(uid(),r,namespace='other'))
 def test_scope_immutable(self):self.reject(lambda:self.d.execute("UPDATE external_scopes SET namespace_scope='changed'"))
 def test_cross_tenant_mapping(self):
  other=self.e.p.roster(self.d);self.reject(lambda:self.mapping('student',other['student']));self.reject(lambda:self.mapping('enrollment',other['enrollment']));self.reject(lambda:self.mapping('classroom',other['room']))
 def test_scope_qualified_ids(self):
  other=self.e.p.roster(self.d);scope=uid();self.bind(scope,other,tenant='tenant2');self.mapping('student',self.e.r['student']);self.mapping('student',other['student'],scope=scope);self.assertEqual(self.d.execute('SELECT count(*) FROM identity_mappings').fetchone(),(2,))
 def test_active_mapping_uniqueness(self):
  self.mapping('student',self.e.r['student']);self.reject(lambda:self.mapping('student',self.e.r['student'],'alias'));self.reject(lambda:self.mapping('student',self.e.r['student'],version=2))
 def test_mapping_revision(self):
  m=self.mapping('student',self.e.r['student']);self.reject(lambda:self.d.execute("UPDATE identity_mappings SET external_id='changed'"));self.d.execute("UPDATE identity_mappings SET status='superseded' WHERE mapping_id=?",(m,));self.reject(lambda:self.mapping('student',self.e.r['student'],version=3));self.mapping('student',self.e.r['student'],version=2);self.assertEqual(self.d.execute('SELECT count(*) FROM identity_mappings').fetchone(),(2,))
 def test_mapping_disabled(self):
  self.d.execute("UPDATE external_systems SET status='disabled'");self.reject(lambda:self.mapping('student',self.e.r['student']));self.reject(self.snapshot)
 def test_import_replay_conflict(self):
  self.snapshot();self.reject(self.snapshot);self.reject(lambda:self.snapshot(2));self.reject(lambda:self.snapshot(1,'other',digest=b'x'*32))
 def test_import_stale(self):
  self.snapshot(5);self.reject(lambda:self.snapshot(4,'older'));self.snapshot(6,'next',mode='delta')
 def test_import_ledger_not_applied(self):
  self.snapshot();self.d.execute("UPDATE roster_imports SET status='validated'");self.reject(lambda:self.d.execute("UPDATE roster_imports SET status='applied'"));self.reject(lambda:self.d.execute('DELETE FROM roster_imports'))
 def test_publication_blocked(self):
  sel,e,rev,rs,sm,em=self.ready();p=self.queue(rs[0],sm,em);self.assertEqual(self.d.execute('SELECT state FROM vw_blocked_grade_publications').fetchone(),('blocked',));self.reject(lambda:self.d.execute("UPDATE grade_publications SET state='transmitted'"));self.reject(lambda:self.queue(rs[0],sm,em));self.reject(lambda:self.d.execute('DELETE FROM grade_publications'))
 def test_no_unofficial_grade(self):
  sel,e,rev,rs,sm,em=self.ready();self.reject(lambda:self.queue(rs[1],sm,em));self.e.select(previous=sel,decision='withdraw');self.reject(lambda:self.queue(rs[0],sm,em))
 def test_wrong_mapping(self):
  sel,e,rev,rs,sm,em=self.ready();self.reject(lambda:self.queue(rs[0],em,sm));self.d.execute("UPDATE identity_mappings SET status='revoked' WHERE mapping_id=?",(em,));self.reject(lambda:self.queue(rs[0],sm,em))
 def test_publication_no_root_reset(self):
  sel,e,rev,rs,sm,em=self.ready();first=self.queue(rs[0],sm,em);v2=self.e.revision(e,2,rev);self.e.item(v2);new=[self.e.result(v2,m,7) for m in self.e.members];self.e.finalize(v2,21);self.e.authorize(new[0],sel,22);self.reject(lambda:self.queue(new[0],sm,em));self.reject(lambda:self.queue(new[0],sm,em,3,first));self.queue(new[0],sm,em,2,first);self.assertEqual(self.d.execute('SELECT publication_version FROM grade_publications ORDER BY publication_version').fetchall(),[(1,),(2,)])
 def test_no_transmission_on_insert(self):
  sel,e,rev,rs,sm,em=self.ready();self.reject(lambda:self.queue(rs[0],sm,em,state='pending'))
 def test_integrity(self):
  sel,e,rev,rs,sm,em=self.ready();self.queue(rs[0],sm,em);self.assertEqual(self.d.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(self.d.execute('PRAGMA integrity_check').fetchone(),('ok',))
if __name__=='__main__':unittest.main(verbosity=2)
