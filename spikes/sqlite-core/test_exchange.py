import dataclasses
import hmac
import hashlib
import sqlite3
import unittest
from pathlib import Path
import test_core as core
import exchange_spike as x

# TEST-ONLY ephemeral HMAC fixture, not a proposed production protocol.
KEY=b'synthetic-test-key-not-production'
def sign(raw): return hmac.digest(KEY,raw,'sha256')+raw
def verify(raw):
    if not hmac.compare_digest(raw[:32],hmac.digest(KEY,raw[32:],'sha256')): raise x.Conflict('invalid fixture signature')
    return raw[32:]
def boom(): raise RuntimeError('injected interruption')
ROOT=Path(__file__).parent

class Exchange(unittest.TestCase):
 def setUp(self):
  self.c=core.Core('test_schema');self.c.setUp();self.addCleanup(self.c.doCleanups);self.src=self.c.db
  self.dst=sqlite3.connect(Path(self.c.tmp.name)/'receiver.db');self.addCleanup(self.dst.close)
  self.dst.execute('PRAGMA journal_mode=WAL');self.dst.execute('PRAGMA synchronous=FULL');self.dst.executescript((ROOT/'001_autonomous_core.sql').read_text())
  # Copy only pre-authorized context, no scientific runs/attempts/reports.
  for t in ('policy_versions','workstations','content_references','lab_sessions','session_groups','session_assignments','attempt_grants'):
   rows=self.src.execute('SELECT * FROM '+t).fetchall()
   if rows:self.dst.executemany('INSERT INTO '+t+' VALUES('+','.join('?' for _ in rows[0])+')',rows)
  self.dst.commit()
  self.rec,self.grant,self.sub,self.msg,self.stream=[core.uid() for _ in range(5)]
  for db,side in ((self.src,'004_exchange_sender.sql'),(self.dst,'005_exchange_receiver.sql')):
   for file in ('003_exchange_common.sql',side):db.executescript((ROOT/file).read_text())
   db.execute("INSERT INTO recipient_scopes VALUES(?,?,'coordinator','active')",(self.rec,self.c.s))
   db.execute("INSERT INTO submission_grants VALUES(?,?,?,?,?,1,NULL,'issued',1)",(self.grant,self.c.a,self.c.at,self.rec,self.c.p));db.commit()
  self.c.link();self.src.commit()
  self.e,self.version=x.prepare(self.src,sender=self.c.w,recipient=self.rec,message=self.msg,stream=self.stream,seq=1,submission=self.sub,grant=self.grant,assignment=self.c.a,attempt=self.c.at,revision=self.c.rev)
 def submit(self,**kw):return x.submit(self.src,self.e,self.version,2,**kw)
 def receive(self,e=None,**kw):return x.receive(self.dst,e or self.e,authenticated_sender=kw.pop('authenticated_sender',self.c.w),local_recipient=kw.pop('local_recipient',self.rec),now=3,sign_receipt=sign,**kw)
 def count(self,db,t):return db.execute('SELECT count(*) FROM '+t).fetchone()[0]
 def mutate(self,**kw):
  obj=x.decode(self.e.raw);obj.update(kw);raw=x.encode(obj);return dataclasses.replace(self.e,raw=raw,digest=x.digest(raw))
 def test_source_atomic(self):
  with self.assertRaises(RuntimeError):self.submit(fail=boom)
  self.assertEqual(x.one(self.src,'SELECT status FROM report_revisions'),('draft',));self.assertEqual(x.one(self.src,'SELECT status FROM submission_grants'),('issued',))
  for t in ('submissions','submission_bundles','outbox_messages'):self.assertEqual(self.count(self.src,t),0)
  self.submit();self.assertEqual(x.stored_envelope(self.src,self.sub),self.e)
 def test_stale_draft(self):
  self.src.execute("UPDATE report_revisions SET body='[]',lock_version=1");self.src.commit()
  with self.assertRaises(x.Conflict):self.submit()
 def test_stale_evidence(self):
  self.src.execute('DELETE FROM report_evidence');self.src.commit()
  with self.assertRaises(x.Conflict):self.submit()
 def test_receiver_atomic(self):
  self.submit()
  with self.assertRaises(RuntimeError):self.receive(fail=boom)
  for t in ('received_submissions','received_bundles','acceptance_receipts','inbox_messages'):self.assertEqual(self.count(self.dst,t),0)
  self.assertEqual(x.one(self.dst,'SELECT status FROM submission_grants'),('issued',));self.receive()
 def test_ack_lost_retry(self):
  self.submit();a=self.receive();b=self.receive();self.assertEqual(a,b);self.assertEqual(self.count(self.dst,'received_submissions'),1);self.assertEqual(self.count(self.dst,'inbox_messages'),1)
 def test_usb_different_envelope_same_bundle(self):
  self.submit();a=self.receive();e=dataclasses.replace(self.e,message=core.uid(),stream=core.uid(),seq=0);self.assertEqual(self.receive(e),a);self.assertEqual(self.count(self.dst,'inbox_messages'),2);self.assertEqual(self.count(self.dst,'received_submissions'),1)
 def test_receiver_no_remote_runtime(self):
  self.submit();self.receive()
  for t in ('experiment_attempts','simulation_runs','execution_epochs','reports'):self.assertEqual(self.count(self.dst,t),0)
  self.assertEqual(x.one(self.dst,'SELECT admission_status FROM received_submissions'),('pending_review',))
 def test_payload_digest_mismatch(self):
  with self.assertRaises(x.Conflict):self.receive(dataclasses.replace(self.e,raw=self.e.raw+b' '))
 def test_auth_scope(self):
  for kw in ({'authenticated_sender':core.uid()},{'local_recipient':core.uid()}):
   with self.assertRaises(x.Conflict):self.receive(**kw)
 def test_unknown_grant(self):
  with self.assertRaises(x.Conflict):self.receive(self.mutate(grant=x.wire(core.uid())))
 def test_revoked_grant(self):
  self.dst.execute("UPDATE submission_grants SET status='revoked'");self.dst.commit()
  with self.assertRaises(sqlite3.IntegrityError):self.receive()
 def test_message_conflict(self):
  self.receive()
  with self.assertRaises(x.Conflict):self.receive(self.mutate(body='[]'))
 def test_stream_conflict(self):
  self.receive()
  with self.assertRaises(x.Conflict):self.receive(dataclasses.replace(self.e,message=core.uid()))
 def test_slot_conflict(self):
  self.receive();e=dataclasses.replace(self.mutate(submission=x.wire(core.uid())),message=core.uid(),seq=2)
  with self.assertRaises(x.Conflict):self.receive(e)
 def test_ack_auth(self):
  self.submit();signed=self.receive()
  with self.assertRaises(x.Conflict):x.acknowledge(self.src,signed[:-1]+b' ',verify_receipt=verify)
  self.assertEqual(x.one(self.src,'SELECT state FROM outbox_messages'),('pending',))
 def test_ack_wrong_digest(self):
  self.submit();obj=x.decode(verify(self.receive()));obj['digest']='00'*32
  with self.assertRaises(x.Conflict):x.acknowledge(self.src,sign(x.encode(obj)),verify_receipt=verify)
 def test_ack_atomic_and_idempotent(self):
  self.submit();signed=self.receive()
  with self.assertRaises(RuntimeError):x.acknowledge(self.src,signed,verify_receipt=verify,fail=boom)
  self.assertEqual(self.count(self.src,'delivery_receipts'),0);self.assertEqual(x.one(self.src,'SELECT state FROM outbox_messages'),('pending',))
  for _ in range(2):x.acknowledge(self.src,signed,verify_receipt=verify)
  self.assertEqual(self.count(self.src,'delivery_receipts'),1);self.assertEqual(x.one(self.src,'SELECT state FROM outbox_messages'),('confirmed',));self.assertEqual(x.one(self.src,'SELECT delivery_status FROM submissions'),('received',))
 def test_pending_protected(self):
  self.submit()
  for sql in ('DELETE FROM outbox_messages',"UPDATE outbox_messages SET state='confirmed'",'UPDATE submission_bundles SET exact_payload=zeroblob(byte_size)'):
   with self.assertRaises(sqlite3.IntegrityError):self.src.execute(sql)
 def test_receiver_immutable(self):
  self.receive()
  for sql in ('DELETE FROM acceptance_receipts','UPDATE received_bundles SET exact_payload=zeroblob(byte_size)','DELETE FROM inbox_messages','UPDATE received_submissions SET digest=zeroblob(32)'):
   with self.assertRaises(sqlite3.IntegrityError):self.dst.execute(sql)
 def test_duplicate_json(self):
  raw=self.e.raw[:-1]+b',"v":1}'
  with self.assertRaises(x.Conflict):self.receive(dataclasses.replace(self.e,raw=raw,digest=x.digest(raw)))
 def test_integrity_and_due_plan(self):
  self.submit();self.receive()
  for db in (self.src,self.dst):self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(x.one(db,'PRAGMA integrity_check'),('ok',))
  plan=self.src.execute("EXPLAIN QUERY PLAN SELECT message_id,next_attempt_at FROM outbox_messages WHERE state='pending' AND next_attempt_at<=? ORDER BY next_attempt_at,message_id LIMIT 10",(2,)).fetchall();print('due outbox',plan);self.assertTrue(any('ix_outbox_due' in r[3] for r in plan))
if __name__=='__main__':unittest.main(verbosity=2)
