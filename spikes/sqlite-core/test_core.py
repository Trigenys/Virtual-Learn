"""Synthetic SQLite spike tests. Run with Python 3.12+ (SQLite >=3.37, JSON enabled)."""
import hashlib, sqlite3, tempfile, unittest, uuid
from pathlib import Path
SQL=Path(__file__).with_name('001_autonomous_core.sql').read_text()
def uid(): return uuid.uuid4().bytes
H=hashlib.sha256(b'{}').digest()
class Core(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
  self.path=Path(self.tmp.name)/'core.db'; self.db=sqlite3.connect(self.path); self.addCleanup(self.db.close)
  self.db.execute('PRAGMA journal_mode=WAL'); self.db.execute('PRAGMA synchronous=FULL'); self.db.executescript(SQL)
  self.p,self.w,self.ref,self.s,self.g,self.a=[uid() for _ in range(6)]
  self.put('policy_versions',policy_id=self.p,version=1,kind='session',scope_id=self.s,settings='{}',digest=H,created_at=1)
  self.put('workstations',workstation_id=self.w,installation_id=uid(),status='active')
  self.put('content_references',reference_id=self.ref,pack_code='synthetic',pack_version='1',pack_digest=H,experiment_code='E5',experiment_version='1',variant_code='test',rubric_ref='test',manifest_ref=H)
  self.put('lab_sessions',session_id=self.s,mode='autonomous',status='active',policy_id=self.p,policy_version=1)
  self.put('session_groups',group_id=self.g,session_id=self.s,label='synthetic')
  self.put('session_group_members',member_id=uid(),group_id=self.g,participant_snapshot='{}',role='learner',ordinal=0)
  self.db.execute('UPDATE session_groups SET frozen_at=1 WHERE group_id=?',(self.g,))
  self.put('session_assignments',assignment_id=self.a,group_id=self.g,content_reference_id=self.ref,policy_id=self.p,policy_version=1,status='active')
  self.at,self.run,self.ep=self.new_run(); self.ev=self.evidence(self.at,self.run,self.ep)
  self.report,self.rev=self.new_report(self.at); self.db.commit()
 def put(self,table,**fields):
  # Table/field identifiers are fixed synthetic test constants, not user input.
  self.db.execute(f'INSERT INTO {table} ({",".join(fields)}) VALUES ({",".join("?" for _ in fields)})',tuple(fields.values()))
 def manifest(self):
  m=uid(); self.put('run_execution_manifests',manifest_id=m,content_reference_id=self.ref,resolved_dependency_digest=H,runtime_version='test',schema_version=1,payload_digest=H,immutable_payload=b'{}');return m
 def new_run(self):
  at,g,r,e=uid(),uid(),uid(),uid()
  self.put('attempt_grants',grant_id=g,assignment_id=self.a,attempt_id=at,authorized_owner=self.w,policy_id=self.p,policy_version=1,status='issued',issued_at=1)
  self.put('experiment_attempts',attempt_id=at,assignment_id=self.a,grant_id=g,status='in_progress',created_at=1)
  self.put('simulation_runs',run_id=r,attempt_id=at,execution_manifest_id=self.manifest(),status='running',created_at=1)
  self.put('execution_epochs',epoch_id=e,run_id=r,status='active',created_at=1);return at,r,e
 def evidence(self,at,r,e,**extra):
  ev=uid(); v=dict(evidence_id=ev,attempt_id=at,run_id=r,epoch_id=e,revision_number=1,instrument_entity_id='instrument',component_slot='meter',measurement_channel_id='channel',reading_sequence=1,capture_command_id=uid(),quantity_code='synthetic',unit_code='synthetic',model_value=1.0,displayed_value=1.0,displayed_text='1',reading_status='VALID',context_schema_version=1,instrument_context='{}',simulation_time=1.0,captured_at=1);v.update(extra);self.put('measurement_evidence',**v);return ev
 def new_report(self,at):
  r,v=uid(),uid();self.put('reports',report_id=r,attempt_id=at);self.put('report_revisions',report_revision_id=v,report_id=r,attempt_id=at,revision_number=1,status='draft',schema_version=1,body='{}');return r,v
 def link(self,rev=None,ev=None,at=None,ordinal=0): self.put('report_evidence',report_revision_id=rev or self.rev,attempt_id=at or self.at,evidence_id=ev or self.ev,purpose='measurement',ordinal=ordinal)
 def freeze(self): self.link();self.db.execute("UPDATE report_revisions SET status='frozen',body_digest=?,frozen_at=2 WHERE report_revision_id=?",(H,self.rev))
 def reject(self,fn):
  with self.assertRaises(sqlite3.IntegrityError):fn()
 def test_schema(self):
  self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(),[]); self.assertEqual(self.db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
 def test_invalid_uuid(self):self.reject(lambda:self.put('workstations',workstation_id=b'bad',installation_id=uid(),status='active'))
 def test_invalid_json(self):self.reject(lambda:self.db.execute("UPDATE report_revisions SET body='{' WHERE report_revision_id=?",(self.rev,)))
 def test_grant_consumed(self):self.assertEqual(self.db.execute('SELECT status FROM attempt_grants WHERE attempt_id=?',(self.at,)).fetchone()[0],'consumed')
 def test_grant_reactivate(self):self.reject(lambda:self.db.execute("UPDATE attempt_grants SET status='issued' WHERE attempt_id=?",(self.at,)))
 def test_cross_attempt(self):
  at,r,e=self.new_run();self.reject(lambda:self.evidence(at,self.run,self.ep))
 def test_cross_epoch(self):
  at,r,e=self.new_run();self.reject(lambda:self.evidence(self.at,self.run,e))
 def test_cross_observation(self):
  at,r,e=self.new_run();self.reject(lambda:self.put('student_observations',observation_id=uid(),attempt_id=at,evidence_id=self.ev,value_type='text',recorded_at=1))
 def test_free_observation(self):self.put('student_observations',observation_id=uid(),attempt_id=self.at,value_type='text',text='synthetic',recorded_at=1)
 def test_orphan_free_observation(self):self.reject(lambda:self.put('student_observations',observation_id=uid(),attempt_id=uid(),value_type='text',recorded_at=1))
 def test_active_run(self):self.reject(lambda:self.put('simulation_runs',run_id=uid(),attempt_id=self.at,execution_manifest_id=self.manifest(),status='running',created_at=1))
 def test_active_epoch(self):self.reject(lambda:self.put('execution_epochs',epoch_id=uid(),run_id=self.run,status='active',created_at=1))
 def test_partial_origin(self):self.reject(lambda:self.put('execution_epochs',epoch_id=uid(),run_id=self.run,status='retired',origin_revision=1,created_at=1))
 def test_recovery(self):
  self.db.execute("UPDATE execution_epochs SET status='retired',retired_at=2 WHERE epoch_id=?",(self.ep,)); e=uid(); self.put('execution_epochs',epoch_id=e,run_id=self.run,origin_epoch_id=self.ep,origin_revision=1,origin_checkpoint_digest=H,status='active',created_at=2); self.evidence(self.at,self.run,e);self.assertEqual(self.db.execute('SELECT count(*) FROM measurement_evidence WHERE run_id=? AND revision_number=1',(self.run,)).fetchone()[0],2)
 def test_checkpoint_retention(self):
  self.put('state_checkpoints',run_id=self.run,epoch_id=self.ep,revision_number=1,schema_version=1,codec='json',simulation_time=1.0,payload=b'{}',payload_digest=H,byte_size=2,created_at=1);self.db.execute('DELETE FROM state_checkpoints');self.assertEqual(self.db.execute('SELECT count(*) FROM measurement_evidence').fetchone()[0],1)
 def test_checkpoint_length(self):self.reject(lambda:self.put('state_checkpoints',run_id=self.run,epoch_id=self.ep,revision_number=1,schema_version=1,codec='json',simulation_time=1.0,payload=b'{}',payload_digest=H,byte_size=3,created_at=1))
 def test_infinite(self):self.reject(lambda:self.evidence(self.at,self.run,self.ep,model_value=float('inf')))
 def test_immutable_evidence(self):self.reject(lambda:self.db.execute('UPDATE measurement_evidence SET model_value=2 WHERE evidence_id=?',(self.ev,)))
 def test_frozen_report(self):self.freeze();self.reject(lambda:self.db.execute("UPDATE report_revisions SET body='[]' WHERE report_revision_id=?",(self.rev,)))
 def test_frozen_child_insert(self):self.freeze();self.reject(lambda:self.link(ev=self.evidence(self.at,self.run,self.ep),ordinal=1))
 def test_frozen_child_delete(self):self.freeze();self.reject(lambda:self.db.execute('DELETE FROM report_evidence WHERE report_revision_id=?',(self.rev,)))
 def test_frozen_child_update(self):self.freeze();self.reject(lambda:self.db.execute('UPDATE report_evidence SET ordinal=2 WHERE report_revision_id=?',(self.rev,)))
 def test_frozen_parent_delete(self):self.freeze();self.reject(lambda:self.db.execute('DELETE FROM report_revisions WHERE report_revision_id=?',(self.rev,)))
 def test_group_freeze(self):self.reject(lambda:self.db.execute('DELETE FROM session_group_members WHERE group_id=?',(self.g,)))
 def test_rollback(self):
  self.freeze(); self.db.rollback(); self.assertEqual(self.db.execute('SELECT status FROM report_revisions WHERE report_revision_id=?',(self.rev,)).fetchone()[0],'draft');self.assertEqual(self.db.execute('SELECT count(*) FROM report_evidence').fetchone()[0],0)
 def test_reopen(self):
  self.freeze();self.db.commit();other=sqlite3.connect(self.path);self.addCleanup(other.close);other.execute('PRAGMA foreign_keys=ON');other.execute('PRAGMA recursive_triggers=ON');self.assertEqual(other.execute('SELECT status FROM report_revisions WHERE report_revision_id=?',(self.rev,)).fetchone()[0],'frozen');self.assertEqual(other.execute('PRAGMA foreign_key_check').fetchall(),[])
if __name__=='__main__':unittest.main(verbosity=2)
