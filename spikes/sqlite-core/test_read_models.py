import sqlite3
import unittest
import test_core as core
from pathlib import Path
from read_queries import QUERIES

class ReadModels(unittest.TestCase):
 def setUp(self):
  self.c=core.Core('test_schema'); self.c.setUp(); self.addCleanup(self.c.doCleanups)
  self.db=self.c.db; self.db.executescript(Path(__file__).with_name('002_read_models.sql').read_text())
 def query(self,name,**params):return self.db.execute(QUERIES[name],params).fetchall()
 def checkpoint(self,rev):
  self.c.put('state_checkpoints',run_id=self.c.run,epoch_id=self.c.ep,revision_number=rev,schema_version=1,codec='json',simulation_time=1.0,payload=b'{}',payload_digest=core.H,byte_size=2,created_at=rev)
 def test_summary_no_fanout(self):
  self.c.evidence(self.c.at,self.c.run,self.c.ep);self.assertEqual(self.query('attempt_summary',attempt_id=self.c.at)[0][-3:],(1,2,1))
 def test_unknown_scope_empty(self):self.assertEqual(self.query('attempt_summary',attempt_id=core.uid()),[])
 def test_active_view(self):
  self.assertEqual(self.db.execute('SELECT count(*) FROM vw_active_simulation_runs WHERE attempt_id=?',(self.c.at,)).fetchone()[0],1)
  self.db.execute("UPDATE simulation_runs SET status='stopped' WHERE run_id=?",(self.c.run,));self.assertEqual(self.db.execute('SELECT count(*) FROM vw_active_simulation_runs WHERE attempt_id=?',(self.c.at,)).fetchone()[0],0)
 def test_latest_checkpoint(self):
  self.checkpoint(1);self.checkpoint(2);self.assertEqual(self.query('latest_checkpoint',run_id=self.c.run,epoch_id=self.c.ep)[0][0],2)
  self.assertEqual(self.db.execute('SELECT revision_number FROM vw_latest_checkpoints WHERE run_id=? AND epoch_id=?',(self.c.run,self.c.ep)).fetchall(),[(2,)])
  self.assertNotIn('payload',[r[1] for r in self.db.execute('PRAGMA table_info(vw_latest_checkpoints)')])
 def test_frozen_view_ignores_draft(self):
  self.c.freeze();self.c.put('report_revisions',report_revision_id=core.uid(),report_id=self.c.report,attempt_id=self.c.at,revision_number=2,status='draft',schema_version=1,body='{}')
  self.assertEqual(self.db.execute('SELECT revision_number FROM vw_latest_frozen_reports WHERE report_id=?',(self.c.report,)).fetchall(),[(1,)])
 def test_keyset_ties(self):
  self.c.evidence(self.c.at,self.c.run,self.c.ep);self.c.evidence(self.c.at,self.c.run,self.c.ep)
  args=dict(attempt_id=self.c.at,after_time=0,after_id=b'\0'*16,page_size=2);p=self.query('evidence_page',**args);args.update(after_time=p[-1][1],after_id=p[-1][0]);q=self.query('evidence_page',**args);self.assertEqual(len(p+q),3);self.assertEqual(len(set(p+q)),3)
 def test_recursive_lineage(self):
  self.db.execute("UPDATE execution_epochs SET status='retired',retired_at=2 WHERE epoch_id=?",(self.c.ep,));e=core.uid();self.c.put('execution_epochs',epoch_id=e,run_id=self.c.run,origin_epoch_id=self.c.ep,origin_revision=1,origin_checkpoint_digest=core.H,status='active',created_at=2)
  self.assertEqual(self.query('epoch_lineage',run_id=self.c.run,epoch_id=e),[(e,self.c.ep,0),(self.c.ep,None,1)])
 def test_window_is_scoped_and_preserves_invalid(self):
  self.c.evidence(self.c.at,self.c.run,self.c.ep,revision_number=2,reading_status='INVALID',displayed_value=None)
  self.c.evidence(self.c.at,self.c.run,self.c.ep,revision_number=3,displayed_value=2)
  self.c.evidence(self.c.at,self.c.run,self.c.ep,revision_number=4,unit_code='other')
  a,r,e=self.c.new_run();self.c.evidence(a,r,e)
  rows=self.query('reading_history',attempt_id=self.c.at,run_id=self.c.run,epoch_id=self.c.ep,instrument='instrument',slot='meter',channel='channel',quantity='synthetic',unit='synthetic',first_revision=0,last_revision=10)
  self.assertEqual([(x[1],x[3],x[5],x[6]) for x in rows],[(1,'VALID',1,None),(2,'INVALID',2,'VALID'),(3,'VALID',3,'INVALID')])
 def test_plan_checkpoint_and_page(self):
  cases=[('latest_checkpoint',dict(run_id=self.c.run,epoch_id=self.c.ep)),('evidence_page',dict(attempt_id=self.c.at,after_time=0,after_id=b'\0'*16,page_size=10))]
  for name,args in cases:
   plan=self.db.execute('EXPLAIN QUERY PLAN '+QUERIES[name],args).fetchall();print(name,plan);self.assertTrue(any('SEARCH' in row[3] for row in plan));self.assertFalse(any('USE TEMP B-TREE FOR ORDER BY' in row[3] for row in plan))
 def test_backup_restore(self):
  self.c.freeze();self.db.commit();target=sqlite3.connect(':memory:');self.addCleanup(target.close);self.db.backup(target);target.execute('PRAGMA foreign_keys=ON');self.assertEqual(target.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(target.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(target.execute('SELECT revision_number FROM vw_latest_frozen_reports').fetchall(),[(1,)])
if __name__=='__main__':unittest.main(verbosity=2)
