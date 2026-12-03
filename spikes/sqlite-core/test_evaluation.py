"""Synthetic teacher-side evaluation fixtures. No real student records."""
import sqlite3
import unittest
from pathlib import Path
import test_profiles as p
from test_core import uid,H
import exchange_spike as x
from test_exchange import sign

class Evaluation(unittest.TestCase):
 def setUp(self):
  self.p=p.Profiles('test_profiles');self.d=self.p.db('T');self.addCleanup(self.p.doCleanups);self.r=self.p.roster(self.d);self.actor=self.r['user']
  self.session,self.group=self.p.context(self.d,self.r)
  st,en=uid(),uid();self.put('students',student_id=st,org_id=self.r['org'],display_name='fixture',status='active');self.put('enrollments',enrollment_id=en,student_id=st,org_id=self.r['org'],school_id=self.r['school'],year_id=self.r['year'],classroom_id=self.r['room'],starts_at=0,status='active')
  self.p.member(self.d,self.group,student_id=self.r['student'],enrollment_id=self.r['enrollment']);self.p.member(self.d,self.group,1,student_id=st,enrollment_id=en)
  self.members=[z[0] for z in self.d.execute('SELECT member_id FROM session_group_members ORDER BY ordinal')];self.d.execute('UPDATE session_groups SET frozen_at=10')
  self.worker,self.ref,self.assignment,self.rec,self.attr=[uid() for _ in range(5)]
  policy=self.d.execute('SELECT policy_id FROM lab_sessions').fetchone()[0];self.policy=policy
  self.put('workstations',workstation_id=self.worker,installation_id=uid(),status='active');self.put('content_references',reference_id=self.ref,pack_code='synthetic',pack_version='1',pack_digest=H,experiment_code='E5',experiment_version='1',variant_code='test',rubric_ref='test',manifest_ref=H)
  self.put('session_assignments',assignment_id=self.assignment,group_id=self.group,content_reference_id=self.ref,policy_id=policy,policy_version=1,status='active');self.put('recipient_scopes',recipient_scope_id=self.rec,session_id=self.session,kind='coordinator',status='active')
  self.put('policy_versions',policy_id=self.attr,version=1,kind='attribution',scope_id=self.assignment,settings='{}',digest=H,created_at=10);self.d.commit();self.d.executescript(Path(__file__).with_name('008_evaluation.sql').read_text());self.received=self.receive()
 def put(self,t,**kw):self.p.put(self.d,t,**kw)
 def one(self,sql,args=()):return self.d.execute(sql,args).fetchone()
 def reject(self,fn):
  with self.assertRaises(sqlite3.IntegrityError):fn()
 def receive(self,project=True):
  at,ag,sg,sub,msg,stream=[uid() for _ in range(6)]
  self.put('attempt_grants',grant_id=ag,assignment_id=self.assignment,attempt_id=at,authorized_owner=self.worker,policy_id=self.policy,policy_version=1,status='issued',issued_at=10)
  self.put('submission_grants',grant_id=sg,assignment_id=self.assignment,authorized_attempt_id=at,recipient_scope_id=self.rec,policy_id=self.policy,policy_version=1,status='issued',issued_at=10);self.d.commit()
  raw=x.encode(dict(v=1,submission=x.wire(sub),grant=x.wire(sg),assignment=x.wire(self.assignment),attempt=x.wire(at),recipient=x.wire(self.rec),sender=x.wire(self.worker),revision=x.wire(uid()),body='{}',evidence=[]));env=x.Envelope(self.worker,self.rec,msg,stream,0,raw,x.digest(raw));x.receive(self.d,env,authenticated_sender=self.worker,local_recipient=self.rec,now=11,sign_receipt=sign)
  rid=self.one('SELECT received_id FROM received_submissions WHERE submission_id=?',(sub,))[0]
  if project:
   for member,snapshot in self.d.execute('SELECT member_id,participant_snapshot FROM session_group_members WHERE group_id=?',(self.group,)):self.put('received_participants',received_id=rid,member_id=member,participant_snapshot=snapshot)
  return rid
 def admit(self,r=None,actor=None):self.put('admission_decisions',received_id=r or self.received,actor_id=actor or self.actor,decision='admitted',at=12,reason='fixture')
 def select(self,r=None,previous=None,decision='select',actor=None):
  sid=uid();self.put('selection_history',selection_id=sid,assignment_id=self.assignment,received_id=None if decision=='withdraw' else r or self.received,supersedes_id=previous,decision=decision,at=13,actor_id=actor or self.actor);return sid
 def evaluation(self,r=None,rubric='test'):
  eid=uid();self.put('evaluations',evaluation_id=eid,received_id=r or self.received,rubric_ref=rubric);return eid
 def revision(self,e,no=1,prev=None):
  rev=uid();self.put('evaluation_revisions',evaluation_revision_id=rev,evaluation_id=e,revision_no=no,status='draft',author_id=self.actor,created_at=14 if no==1 else 20,supersedes_revision_id=prev);return rev
 def item(self,rev,score=5):self.put('evaluation_items',evaluation_revision_id=rev,criterion_code='test',score_scaled=score,scale=1,max_score_scaled=10)
 def result(self,rev,member,score=6,policy=None):
  rid=uid();self.put('individual_results',result_id=rid,evaluation_revision_id=rev,group_member_id=member,score_scaled=score,scale=1,max_score_scaled=10,attribution_policy_id=policy or self.attr,attribution_policy_version=1);return rid
 def finalize(self,rev,at=15):self.d.execute("UPDATE evaluation_revisions SET status='finalized',finalized_at=?,lock_version=lock_version+1 WHERE evaluation_revision_id=?",(at,rev))
 def authorize(self,r,selection,at=16,decision='authorized',previous=None,actor=None):
  did=uid();self.put('result_decisions',decision_id=did,result_id=r,actor_id=actor or self.actor,decision=decision,at=at,selection_id=selection,supersedes_id=previous);return did
 def complete(self):
  self.admit();sel=self.select();e=self.evaluation();rev=self.revision(e);self.item(rev);results=[self.result(rev,m,5+i) for i,m in enumerate(self.members)];self.finalize(rev);return sel,e,rev,results
 def test_current_enrollments(self):
  self.assertEqual(self.one('SELECT count(*) FROM vw_current_student_enrollments'),(2,));self.d.execute("UPDATE enrollments SET status='ended',ends_at=20 WHERE enrollment_id=?",(self.r['enrollment'],));self.assertEqual(self.one('SELECT count(*) FROM vw_current_student_enrollments'),(1,))
 def test_admission_requires_history(self):self.reject(lambda:self.d.execute("UPDATE received_submissions SET admission_status='admitted'"));self.admit();self.assertEqual(self.one('SELECT admission_status FROM received_submissions'),('admitted',));self.reject(self.admit)
 def test_admission_cross_school(self):
  other=self.p.roster(self.d);self.reject(lambda:self.admit(actor=other['user']))
 def test_admission_incomplete(self):
  rid=self.receive(project=False);self.reject(lambda:self.admit(r=rid))
 def test_participant_scope(self):
  rid=self.receive(project=False);self.reject(lambda:self.put('received_participants',received_id=rid,member_id=uid(),participant_snapshot='{}'))
 def test_selection_pending(self):self.reject(self.select)
 def test_selection_history(self):
  self.admit();first=self.select();second=self.receive();self.admit(second);next=self.select(second,first,'replace');self.reject(lambda:self.select(self.received,first,'replace'));self.assertEqual(self.one('SELECT received_id FROM official_submission_selections'),(second,));self.select(previous=next,decision='withdraw');self.assertIsNone(self.one('SELECT received_id FROM official_submission_selections'));self.assertEqual(self.one('SELECT count(*) FROM selection_history'),(3,))
 def test_exact_rubric(self):self.admit();self.reject(lambda:self.evaluation(rubric='wrong'))
 def test_invalid_score(self):
  self.admit();rev=self.revision(self.evaluation());self.reject(lambda:self.item(rev,11));self.reject(lambda:self.put('evaluation_items',evaluation_revision_id=rev,criterion_code='partial',score_scaled=1))
 def test_wrong_attribution(self):
  self.admit();rev=self.revision(self.evaluation());self.reject(lambda:self.result(rev,self.members[0],policy=self.policy));self.reject(lambda:self.result(rev,uid()))
 def test_incomplete_finalize(self):
  self.admit();rev=self.revision(self.evaluation());self.item(rev);self.result(rev,self.members[0]);self.reject(lambda:self.finalize(rev));self.assertEqual(self.one('SELECT status FROM evaluation_revisions'),('draft',))
 def test_frozen_children(self):
  sel,e,rev,results=self.complete();self.reject(lambda:self.d.execute('UPDATE evaluation_revisions SET score_scaled=2'));self.reject(lambda:self.d.execute('DELETE FROM evaluation_items'));self.reject(lambda:self.d.execute('DELETE FROM individual_results'));self.reject(lambda:self.put('evaluation_items',evaluation_revision_id=rev,criterion_code='late'))
 def test_individual_not_automatic(self):
  sel,e,rev,rs=self.complete();self.assertIsNone(self.one('SELECT result_id FROM vw_official_student_results'));self.authorize(rs[0],sel);self.assertEqual(self.one('SELECT score_scaled FROM vw_official_student_results'),(5,));self.authorize(rs[1],sel);self.assertEqual(self.d.execute('SELECT score_scaled FROM vw_official_student_results ORDER BY score_scaled').fetchall(),[(5,),(6,)])
 def test_officialization_scope(self):
  sel,e,rev,rs=self.complete();other=self.p.roster(self.d);self.reject(lambda:self.authorize(rs[0],sel,actor=other['user']));self.reject(lambda:self.authorize(rs[0],uid()))
 def test_correction(self):
  sel,e,rev,rs=self.complete();self.authorize(rs[0],sel);v2=self.revision(e,2,rev);self.item(v2);new=[self.result(v2,m,7) for m in self.members];self.assertEqual(self.one('SELECT score_scaled FROM vw_official_student_results'),(5,));self.finalize(v2,21);self.assertIsNone(self.one('SELECT result_id FROM vw_official_student_results'));self.reject(lambda:self.authorize(rs[1],sel,22));self.authorize(new[0],sel,22);self.assertEqual(self.one('SELECT score_scaled FROM vw_official_student_results'),(7,));self.assertEqual(self.one('SELECT count(*) FROM evaluation_revisions'),(2,))
 def test_withdraw(self):
  sel,e,rev,rs=self.complete();did=self.authorize(rs[0],sel);self.authorize(rs[0],sel,17,'withdrawn',did);self.assertIsNone(self.one('SELECT result_id FROM vw_official_student_results'));self.assertEqual(self.one('SELECT count(*) FROM result_decisions'),(2,))
 def test_reselect_does_not_resurrect(self):
  sel,e,rev,rs=self.complete();self.authorize(rs[0],sel);w=self.select(previous=sel,decision='withdraw');self.select(previous=w);self.assertIsNone(self.one('SELECT result_id FROM vw_official_student_results'))
 def test_integrity(self):
  sel,e,rev,rs=self.complete();self.authorize(rs[0],sel);self.assertEqual(self.d.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(self.one('PRAGMA integrity_check'),('ok',))
if __name__=='__main__':unittest.main(verbosity=2)
