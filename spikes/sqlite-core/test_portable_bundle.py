"""Synthetic v2 source-to-teacher integration and rejection cases."""
import dataclasses
import sqlite3
import unittest
from pathlib import Path
import test_evaluation as ev
from test_core import uid,H
from test_exchange import sign,verify,boom
import exchange_spike as x
import portable_bundle as b

class Portable(unittest.TestCase):
 def setUp(self):
  self.t=ev.Evaluation('test_integrity');self.t.setUp();self.addCleanup(self.t.doCleanups);self.dst=self.t.d
  self.dst.executescript(Path(__file__).with_name('012_received_evidence.sql').read_text())
  self.src=self.t.p.db('S');self.at,self.ag,self.sg,self.sub,self.msg,self.stream,self.run,self.manifest,self.epoch,self.ev,self.report,self.rev=[uid() for _ in range(12)]
  self.ids=dict(sender=self.t.worker,recipient=self.t.rec,message=self.msg,stream=self.stream,seq=0,submission=self.sub,grant=self.sg,assignment=self.t.assignment,attempt=self.at,revision=self.rev)
  for name in ('policy_versions','workstations','content_references','lab_sessions','session_groups','session_assignments','recipient_scopes'):
   rows=self.dst.execute('SELECT * FROM '+name).fetchall()
   if name=='session_groups':rows=[r[:-1]+(None,) for r in rows]
   if rows:self.src.executemany('INSERT INTO '+name+' VALUES('+','.join('?' for _ in rows[0])+')',rows)
  for mid,ordinal in self.dst.execute('SELECT member_id,ordinal FROM session_group_members ORDER BY ordinal'):self.t.p.member(self.src,self.t.group,ordinal,member_id=mid)
  self.src.execute('UPDATE session_groups SET frozen_at=10')
  for d in (self.src,self.dst):
   self.put(d,'attempt_grants',grant_id=self.ag,assignment_id=self.t.assignment,attempt_id=self.at,authorized_owner=self.t.worker,policy_id=self.t.policy,policy_version=1,status='issued',issued_at=10)
   self.put(d,'submission_grants',grant_id=self.sg,assignment_id=self.t.assignment,authorized_attempt_id=self.at,recipient_scope_id=self.t.rec,policy_id=self.t.policy,policy_version=1,status='issued',issued_at=10);d.commit()
  self.put(self.src,'experiment_attempts',attempt_id=self.at,assignment_id=self.t.assignment,grant_id=self.ag,status='in_progress',created_at=10)
  self.put(self.src,'run_execution_manifests',manifest_id=self.manifest,content_reference_id=self.t.ref,resolved_dependency_digest=H,runtime_version='fixture',schema_version=1,payload_digest=H,immutable_payload=b'{}')
  self.put(self.src,'simulation_runs',run_id=self.run,attempt_id=self.at,execution_manifest_id=self.manifest,status='running',created_at=10)
  self.put(self.src,'execution_epochs',epoch_id=self.epoch,run_id=self.run,status='active',created_at=10)
  self.put(self.src,'measurement_evidence',evidence_id=self.ev,attempt_id=self.at,run_id=self.run,epoch_id=self.epoch,revision_number=9007199254740993,instrument_entity_id='meter',component_slot='voltage',measurement_channel_id='reading',reading_sequence=1,capture_command_id=uid(),quantity_code='voltage',unit_code='V',model_value=1.25,displayed_value=1.2,displayed_text='1.2',reading_status='VALID',context_schema_version=1,instrument_context='{}',simulation_time=1.0,captured_at=10)
  self.put(self.src,'reports',report_id=self.report,attempt_id=self.at);self.put(self.src,'report_revisions',report_revision_id=self.rev,report_id=self.report,attempt_id=self.at,revision_number=1,status='draft',schema_version=1,body='{}')
  self.put(self.src,'report_evidence',report_revision_id=self.rev,attempt_id=self.at,evidence_id=self.ev,purpose='measurement',ordinal=0)
  self.ob=uid();self.put(self.src,'student_observations',observation_id=self.ob,attempt_id=self.at,evidence_id=self.ev,value_type='text',text='fixture',recorded_at=10);self.src.commit()
  self.e,self.version=b.prepare(self.src,**self.ids)
 def put(self,d,t,**kw):self.t.p.put(d,t,**kw)
 def receive(self,e=None,**kw):return b.receive(self.dst,e or self.e,authenticated_sender=self.t.worker,local_recipient=self.t.rec,now=11,sign_receipt=sign,**kw)
 def submit(self,**kw):return b.submit(self.src,self.e,self.version,10,**kw)
 def rid(self):return self.dst.execute('SELECT received_id FROM received_submissions WHERE submission_id=?',(self.sub,)).fetchone()[0]
 def mutate(self,fn):
  obj=x.decode(self.e.raw);fn(obj);raw=x.encode(obj);return dataclasses.replace(self.e,raw=raw,digest=x.digest(raw))
 def reject(self,fn):
  with self.assertRaises(x.Conflict):fn()
 def test_end_to_end(self):
  self.submit();ack=self.receive();x.acknowledge(self.src,ack,verify_receipt=verify);r=self.rid();self.assertEqual(self.dst.execute('SELECT schema_version FROM received_submissions WHERE received_id=?',(r,)).fetchone(),(2,));self.assertEqual(self.dst.execute('SELECT displayed_text,unit_code FROM vw_received_evidence WHERE received_id=?',(r,)).fetchone(),('1.2','V'));self.assertEqual(self.dst.execute('SELECT count(*) FROM received_participants WHERE received_id=?',(r,)).fetchone(),(2,));self.t.admit(r);self.assertEqual(self.src.execute('SELECT state FROM outbox_messages').fetchone(),('confirmed',));self.assertEqual(self.dst.execute("SELECT count(*) FROM sqlite_schema WHERE name='simulation_runs'").fetchone(),(0,))
 def test_precision(self):
  _,obj,_=b.parse(self.e);self.assertEqual(obj['evidence'][0]['revision_number'],'9007199254740993');self.assertEqual(b.decode_field('f',obj['evidence'][0]['model_value']),1.25)
 def test_stale_observation(self):
  self.src.execute("UPDATE student_observations SET text='changed' WHERE observation_id=?",(self.ob,));self.src.commit();self.reject(self.submit)
 def test_stale_link_purpose(self):
  self.src.execute("UPDATE report_evidence SET purpose='changed'");self.src.commit();self.reject(self.submit)
 def test_source_rollback(self):
  with self.assertRaises(RuntimeError):self.submit(fail=boom)
  self.assertEqual(self.src.execute('SELECT status FROM report_revisions').fetchone(),('draft',));self.assertEqual(self.src.execute('SELECT count(*) FROM submissions').fetchone(),(0,))
 def test_receiver_rollback(self):
  self.submit()
  with self.assertRaises(RuntimeError):self.receive(fail=boom)
  self.assertEqual(self.dst.execute('SELECT count(*) FROM received_evidence').fetchone(),(0,));self.assertEqual(self.dst.execute('SELECT count(*) FROM received_submissions WHERE submission_id=?',(self.sub,)).fetchone(),(0,));self.receive()
 def test_replay(self):
  self.submit();ack=self.receive();self.assertEqual(self.receive(dataclasses.replace(self.e,message=uid(),stream=uid())),ack);self.assertEqual(self.dst.execute('SELECT count(*) FROM received_evidence').fetchone(),(1,))
 def test_wrong_content(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['content'].update(rubric_ref='other'))))
 def test_wrong_member(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['members'][0].update(member_id=x.wire(uid())))))
 def test_wrong_correction_lineage(self):self.reject(lambda:self.receive(self.mutate(lambda o:o.update(supersedes_submission_id=x.wire(uid())))))
 def test_wrong_attempt(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['evidence'][0].update(attempt_id=x.wire(uid())))))
 def test_wrong_epoch(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['evidence'][0].update(epoch_id=x.wire(uid())))))
 def test_manifest_corrupt(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['runs'][0].update(immutable_payload='00'))))
 def test_invalid_measure(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['evidence'][0].update(model_value='7ff0000000000000'))))
 def test_nested_nonfinite(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['evidence'][0].update(instrument_context='{"x":1e400}'))))
 def test_missing_proof(self):self.reject(lambda:self.receive(self.mutate(lambda o:o.update(evidence=[]))))
 def test_duplicate_proof(self):self.reject(lambda:self.receive(self.mutate(lambda o:o['evidence'].append(o['evidence'][0]))))
 def test_evaluation_evidence_scope(self):
  self.submit();self.receive();r=self.rid();self.t.admit(r);e=self.t.evaluation(r);rev=self.t.revision(e);self.put(self.dst,'evaluation_items',evaluation_revision_id=rev,criterion_code='evidence',evidence_id=self.ev)
  with self.assertRaises(sqlite3.IntegrityError):self.put(self.dst,'evaluation_items',evaluation_revision_id=rev,criterion_code='wrong',evidence_id=uid())
  with self.assertRaises(sqlite3.IntegrityError):self.dst.execute('UPDATE received_evidence SET displayed_text=\'fake\'')
  self.assertEqual(self.dst.execute('PRAGMA foreign_key_check').fetchall(),[])
 def test_legacy_adapter_rejects_v2(self):self.reject(lambda:x.receive(self.dst,self.e,authenticated_sender=self.t.worker,local_recipient=self.t.rec,now=11,sign_receipt=sign))
 def test_gc_reference_authors(self):
  from storage_gc_authors import scan_authors
  self.submit();ack=self.receive();x.acknowledge(self.src,ack,verify_receipt=verify)
  self.dst.executescript(Path(__file__).with_name('011_interop.sql').read_text())
  for d,profile in ((self.src,'S'),(self.dst,'T')):
   d.commit();d.execute('PRAGMA query_only=ON');d.execute('BEGIN')
   try:
    report=scan_authors(d,profile)
    kinds={a['kind'] for a in report['authors']}
    self.assertFalse(any(v.startswith('invalid-') or v.startswith('missing-') for v in report['blockers']))
    self.assertIn('assignment',kinds)
    self.assertIn('unresolved-assignment-reference',report['blockers'])
    self.assertEqual(report['roots'],[])
    self.assertEqual(report['pack_digest_hints'],[H.hex()])
    if profile=='S':
     self.assertTrue({'submission','submission-bundle','outbox','delivery-receipt','scientific-evidence'}<=kinds)
    else:
     self.assertTrue({'received-submission','received-bundle','acceptance-receipt','inbox','received-evidence'}<=kinds)
     self.assertIn('legacy-bundle-external-replay-unqualified',report['blockers'])
    self.assertEqual(report,scan_authors(d,profile))
   finally:
    d.rollback();d.execute('PRAGMA query_only=OFF')
 def test_retention_p03_read_only(self):
  from storage_retention_audit import inspect_retention,policy_record
  from local_cas import StorageError
  def observe(d,profile):
   d.commit();d.execute('PRAGMA query_only=ON');d.execute('BEGIN')
   try:
    before=d.total_changes
    v=inspect_retention(d,profile)
    self.assertEqual(v,inspect_retention(d,profile))
    self.assertEqual(before,d.total_changes)
    self.assertEqual(v['disposition'],'retain-all')
    self.assertFalse(v['complete'])
    self.assertFalse(v['delete_authorized'])
    self.assertFalse(v['export_authorized'])
    self.assertFalse(v['quota_release_authorized'])
    self.assertIn('policy-not-ratified',v['blockers'])
    self.assertFalse(v['policy']['legal_obligation'])
    return v['counts']
   finally:
    d.rollback();d.execute('PRAGMA query_only=OFF')
  self.dst.executescript(Path(__file__).with_name('011_interop.sql').read_text())
  self.assertEqual(observe(self.src,'S')['unsubmitted_attempts'],1)
  self.submit()
  pending=observe(self.src,'S')
  self.assertEqual(pending['unsubmitted_attempts'],0)
  self.assertEqual(pending['unconfirmed_submissions'],1)
  ack=self.receive()
  r=self.rid();self.t.admit(r);selection=self.t.select(r)
  e=self.t.evaluation(r);rev=self.t.revision(e);self.t.item(rev)
  results=[self.t.result(rev,m) for m in self.t.members];self.t.finalize(rev)
  for result in results:self.t.authorize(result,selection)
  received=observe(self.dst,'T')
  self.assertEqual(received['received_submissions'],2)
  self.assertEqual(received['official_selections'],1)
  self.assertEqual(received['evaluations'],1)
  self.assertEqual(received['individual_results'],2)
  self.assertEqual(received['selection_history'],1)
  self.t.select(previous=selection,decision='withdraw')
  withdrawn=observe(self.dst,'T')
  self.assertEqual(withdrawn['official_selections'],0)
  self.assertEqual(withdrawn['selection_history'],2)
  self.assertEqual(withdrawn['individual_results'],2)
  self.assertGreaterEqual(received['received_evidence'],1)
  x.acknowledge(self.src,ack,verify_receipt=verify)
  confirmed=observe(self.src,'S')
  self.assertEqual(confirmed['unconfirmed_submissions'],0)
  self.assertEqual(confirmed['confirmed_still_retained'],1)
  self.assertEqual(confirmed['report_revisions'],1)
  self.assertEqual(confirmed['scientific_evidence'],1)
  self.assertEqual(policy_record(),policy_record())
  with self.assertRaises(StorageError): inspect_retention(self.src,'S')
if __name__=='__main__':unittest.main(verbosity=2)
