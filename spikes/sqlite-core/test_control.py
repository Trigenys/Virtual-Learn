"""Local ledger checks only; caller authentication and actual command effects excluded."""
import sqlite3
import unittest
from pathlib import Path
import test_core as core

class Control(unittest.TestCase):
 def setUp(self):
  self.c=core.Core('test_schema');self.c.setUp();self.addCleanup(self.c.doCleanups);self.d=self.c.db
  for name in ('009_session_control.sql','010_scientific_journal.sql'):self.d.executescript(Path(__file__).with_name(name).read_text())
  self.target=core.uid();self.c.put('workstations',workstation_id=self.target,installation_id=core.uid(),status='active')
  self.a,self.at=self.authority('session'),self.authority('attempt');self.d.commit()
 def authority(self,kind,generation=0,predecessor=None,owner=None,**extra):
  k=core.uid(); scope=self.c.s if kind=='session' else self.c.at
  values=dict(authority_id=k,owner_workstation_id=owner or self.c.w,generation=generation,status='active',issued_at=10+generation,predecessor_id=predecessor);values[kind+'_id']=scope;values.update(extra)
  self.c.put(kind+'_authorities',**values);return k
 def retire(self,kind,k):
  table=kind+'_authorities';self.d.execute(f"UPDATE {table} SET status='transferring' WHERE authority_id=?",(k,));self.d.execute(f"UPDATE {table} SET status='retired',retired_at=11 WHERE authority_id=?",(k,))
 def command(self,seq=0,authority=None,**extra):
  k=core.uid();v=dict(command_id=k,session_id=self.c.s,authority_id=authority or self.a,target_workstation_id=self.c.w,sequence=seq,command_type='lock_interaction',payload='{}',issued_at=12,expires_at=20);v.update(extra);self.c.put('session_commands',**v);return k
 def execute(self,command,**extra):
  v=dict(command_id=command,workstation_id=self.c.w,outcome='applied',executed_at=13);v.update(extra);self.c.put('command_executions',**v)
 def event(self,seq=0,**extra):
  v=dict(run_id=self.c.run,epoch_id=self.c.ep,event_sequence=seq,event_type='fixture_state_change',revision=seq,simulation_time=float(seq),schema_version=1,payload='{}');v.update(extra);self.c.put('scientific_journal',**v)
 def reject(self,fn):
  with self.assertRaises(sqlite3.IntegrityError):fn()
 def test_single_live_authority(self):self.reject(lambda:self.authority('session'));self.reject(lambda:self.authority('attempt'))
 def test_no_timeout_promotion(self):self.reject(lambda:self.authority('session',1,self.a,owner=self.target))
 def test_retire_requires_transfer(self):self.reject(lambda:self.d.execute("UPDATE session_authorities SET status='retired',retired_at=11"))
 def test_transfer(self):
  self.retire('session',self.a);n=self.authority('session',1,self.a,owner=self.target);self.command(authority=n);self.reject(lambda:self.command(authority=self.a));self.reject(lambda:self.authority('session',2,self.a,owner=self.target))
 def test_transfer_freezes_commands(self):
  self.d.execute("UPDATE session_authorities SET status='transferring'");self.reject(self.command)
 def test_no_attempt_owner_change(self):
  self.retire('attempt',self.at);self.reject(lambda:self.authority('attempt',1,self.at,owner=self.target));self.authority('attempt',1,self.at)
 def test_expiration(self):
  c=self.command();self.reject(lambda:self.execute(c,executed_at=20));self.execute(c,executed_at=20,outcome='rejected')
 def test_wrong_destination(self):
  c=self.command();self.reject(lambda:self.execute(c,workstation_id=self.target))
 def test_unassigned_target(self):self.reject(lambda:self.command(target_workstation_id=self.target))
 def test_command_types(self):self.reject(lambda:self.command(command_type='shell'))
 def test_sequence(self):
  self.command(2);self.reject(lambda:self.command(2));self.reject(lambda:self.command(1))
 def test_stale_delivery(self):
  a,b=self.command(0),self.command(1);self.execute(b);self.reject(lambda:self.execute(a));self.execute(a,outcome='rejected')
 def test_execution_immutable(self):
  c=self.command();self.execute(c);self.reject(lambda:self.execute(c));self.reject(lambda:self.d.execute("UPDATE command_executions SET outcome='failed'"));self.reject(lambda:self.d.execute('DELETE FROM session_commands'))
 def test_old_authority_command(self):
  c=self.command();self.retire('session',self.a);self.authority('session',1,self.a,owner=self.target);self.reject(lambda:self.execute(c))
 def test_journal_monotone(self):
  self.event(1);self.reject(lambda:self.event(1));self.reject(lambda:self.event(2,revision=0));self.reject(lambda:self.event(2,simulation_time=0));self.event(2)
 def test_journal_immutable(self):
  self.event();self.reject(lambda:self.d.execute("UPDATE scientific_journal SET payload='[]'"));self.reject(lambda:self.d.execute('DELETE FROM scientific_journal'))
 def test_journal_scope(self):
  self.reject(lambda:self.event(epoch_id=core.uid()));self.d.execute("UPDATE execution_epochs SET status='retired',retired_at=15");self.reject(self.event)
 def test_journal_freeze(self):
  self.d.execute("UPDATE attempt_authorities SET status='transferring'");self.reject(self.event)
 def test_journal_survives_checkpoint_purge(self):
  self.c.put('state_checkpoints',run_id=self.c.run,epoch_id=self.c.ep,revision_number=0,schema_version=1,codec='json',simulation_time=0.0,payload=b'{}',payload_digest=core.H,byte_size=2,created_at=1);self.event();self.d.execute('DELETE FROM state_checkpoints');self.assertEqual(self.d.execute('SELECT count(*) FROM scientific_journal').fetchone(),(1,));self.assertEqual(self.d.execute('PRAGMA foreign_key_check').fetchall(),[])
if __name__=='__main__':unittest.main(verbosity=2)
