import sqlite3
import unittest
from profile_schema import install, COMMON, ROSTER
from test_core import uid, H
import exchange_spike as x
from test_exchange import sign, verify

class Profiles(unittest.TestCase):
 def db(self,p):
  d=sqlite3.connect(':memory:');self.addCleanup(d.close);install(d,p);return d
 def put(self,d,table,**fields):
  # Only constant test identifiers, never external inputs.
  d.execute(f'INSERT INTO {table} ({",".join(fields)}) VALUES ({",".join("?" for _ in fields)})',tuple(fields.values()))
 def tables(self,d):return {r[0] for r in d.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
 def reject(self,fn):
  with self.assertRaises(sqlite3.IntegrityError):fn()
 def roster(self,d):
  o,s,c,y,r,u,m,st,e,ct=[uid() for _ in range(10)]
  self.put(d,'organizations',org_id=o,name='synthetic');self.put(d,'schools',school_id=s,org_id=o,name='synthetic')
  self.put(d,'campuses',campus_id=c,school_id=s,label='synthetic');self.put(d,'academic_years',year_id=y,school_id=s,label='synthetic',starts_at=0,ends_at=100,status='active')
  self.put(d,'classrooms',classroom_id=r,year_id=y,school_id=s,campus_id=c,grade_code='test',name='synthetic')
  self.put(d,'users',user_id=u,status='active');self.put(d,'teacher_memberships',teacher_membership_id=m,user_id=u,school_id=s,starts_at=0,ends_at=100,role='teacher',status='active')
  self.put(d,'students',student_id=st,org_id=o,display_name='synthetic',status='active')
  self.put(d,'enrollments',enrollment_id=e,student_id=st,org_id=o,classroom_id=r,school_id=s,year_id=y,starts_at=0,ends_at=100,status='active')
  self.put(d,'classroom_teachers',classroom_teacher_id=ct,classroom_id=r,school_id=s,year_id=y,teacher_membership_id=m,starts_at=0,ends_at=100)
  return dict(org=o,school=s,campus=c,year=y,room=r,user=u,teacher=m,student=st,enrollment=e,binding=ct)
 def context(self,d,r,**extra):
  session,policy,group=uid(),uid(),uid()
  self.put(d,'policy_versions',policy_id=policy,version=1,kind='session',scope_id=session,settings='{}',digest=H,created_at=0)
  v=dict(session_id=session,school_id=r['school'],classroom_id=r['room'],year_id=r['year'],teacher_membership_id=r['teacher'],mode='classroom',status='active',policy_id=policy,policy_version=1,started_at=10);v.update(extra)
  self.put(d,'lab_sessions',**v);self.put(d,'session_groups',group_id=group,session_id=session,label='synthetic');return session,group
 def member(self,d,g,ordinal=0,**extra):
  v=dict(member_id=uid(),group_id=g,participant_snapshot='{"alias":"synthetic"}',role='learner',ordinal=ordinal);v.update(extra);self.put(d,'session_group_members',**v)
 def test_profiles(self):
  for p,n in [('A',29),('S',25),('T',25)]:
   d=self.db(p);t=self.tables(d);self.assertEqual(len(t),n);self.assertTrue(COMMON<=t);self.assertEqual(d.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(d.execute('PRAGMA integrity_check').fetchone(),('ok',))
   if p=='T':self.assertTrue(ROSTER<=t);self.assertFalse({'experiment_attempts','simulation_runs','reports','outbox_messages'}&t)
   else:self.assertFalse(ROSTER&t);self.assertIn('experiment_attempts',t)
   if p=='S':self.assertNotIn('received_submissions',t)
 def test_install_nonempty(self):
  d=self.db('A')
  with self.assertRaises(ValueError):install(d,'T')
 def test_cross_school_year(self):
  d=self.db('T');a,b=self.roster(d),self.roster(d)
  self.reject(lambda:self.put(d,'classrooms',classroom_id=uid(),year_id=a['year'],school_id=b['school'],grade_code='test',name='synthetic'))
 def test_cross_school_campus(self):
  d=self.db('T');a,b=self.roster(d),self.roster(d)
  self.reject(lambda:self.put(d,'classrooms',classroom_id=uid(),year_id=a['year'],school_id=a['school'],campus_id=b['campus'],grade_code='test',name='synthetic'))
 def test_cross_org_enrollment(self):
  d=self.db('T');a,b=self.roster(d),self.roster(d)
  self.reject(lambda:self.put(d,'enrollments',enrollment_id=uid(),student_id=a['student'],org_id=a['org'],school_id=b['school'],year_id=b['year'],classroom_id=b['room'],starts_at=0,status='active'))
 def test_duplicate_active_enrollment(self):
  d=self.db('T');a=self.roster(d)
  self.reject(lambda:self.put(d,'enrollments',enrollment_id=uid(),student_id=a['student'],org_id=a['org'],school_id=a['school'],year_id=a['year'],classroom_id=a['room'],starts_at=1,status='active'))
 def test_transfer_identity(self):
  d=self.db('T');a=self.roster(d)
  self.reject(lambda:d.execute('UPDATE enrollments SET starts_at=1 WHERE enrollment_id=?',(a['enrollment'],)))
  d.execute("UPDATE enrollments SET status='ended',ends_at=20 WHERE enrollment_id=?",(a['enrollment'],))
  self.reject(lambda:d.execute("UPDATE enrollments SET status='active' WHERE enrollment_id=?",(a['enrollment'],)))
  self.put(d,'enrollments',enrollment_id=uid(),student_id=a['student'],org_id=a['org'],school_id=a['school'],year_id=a['year'],classroom_id=a['room'],starts_at=20,status='active')
 def test_teacher_cross_school(self):
  d=self.db('T');a,b=self.roster(d),self.roster(d)
  self.reject(lambda:self.put(d,'classroom_teachers',classroom_teacher_id=uid(),classroom_id=a['room'],school_id=a['school'],year_id=a['year'],teacher_membership_id=b['teacher'],starts_at=1,ends_at=80))
 def test_teacher_period(self):
  d=self.db('T');a=self.roster(d)
  self.reject(lambda:d.execute('UPDATE classroom_teachers SET ends_at=101 WHERE classroom_teacher_id=?',(a['binding'],)))
 def test_class_valid_and_immutable(self):
  d=self.db('T');a,b=self.roster(d),self.roster(d);s,g=self.context(d,a)
  self.reject(lambda:d.execute('UPDATE lab_sessions SET school_id=?,year_id=?,classroom_id=?,teacher_membership_id=? WHERE session_id=?',(b['school'],b['year'],b['room'],b['teacher'],s)))
 def test_teacher_wrong_class(self):
  d=self.db('T');a=self.roster(d);new=uid();self.put(d,'classrooms',classroom_id=new,year_id=a['year'],school_id=a['school'],grade_code='test',name='synthetic');a['room']=new
  self.reject(lambda:self.context(d,a))
 def test_teacher_inactive(self):
  d=self.db('T');a=self.roster(d);d.execute("UPDATE users SET status='disabled' WHERE user_id=?",(a['user'],));self.reject(lambda:self.context(d,a))
 def test_teacher_expired(self):
  d=self.db('T');a=self.roster(d);self.reject(lambda:self.context(d,a,started_at=100))
 def test_scope_all_or_none(self):
  d=self.db('S');a=dict(school=uid(),year=uid(),room=uid(),teacher=uid());self.reject(lambda:self.context(d,a,school_id=None))
 def test_student_minimal_projection(self):
  d=self.db('S');a=dict(school=uid(),year=uid(),room=uid(),teacher=uid());s,g=self.context(d,a)
  self.reject(lambda:self.member(d,g,student_id=uid(),enrollment_id=uid()));self.member(d,g);self.member(d,g,1);d.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?',(g,));self.reject(lambda:self.member(d,g,2))
 def test_teacher_member_cross_scope(self):
  d=self.db('T');a,b=self.roster(d),self.roster(d);s,g=self.context(d,a)
  self.reject(lambda:self.member(d,g,student_id=b['student'],enrollment_id=b['enrollment']));self.reject(lambda:self.member(d,g,student_id=b['student'],enrollment_id=a['enrollment']))
  self.member(d,g,student_id=a['student'],enrollment_id=a['enrollment']);self.reject(lambda:self.member(d,g,1,student_id=a['student'],enrollment_id=a['enrollment']))
 def test_group_size(self):
  d=self.db('S');s,g=self.context(d,dict(school=uid(),year=uid(),room=uid(),teacher=uid()));self.member(d,g)
  self.reject(lambda:d.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?',(g,)))
  for i in range(1,4):self.member(d,g,i)
  self.reject(lambda:d.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?',(g,)))
 def test_group_prefreeze(self):
  d=self.db('S');s,g=self.context(d,dict(school=uid(),year=uid(),room=uid(),teacher=uid()));self.reject(lambda:self.put(d,'session_groups',group_id=uid(),session_id=s,label='synthetic',frozen_at=10))
 def test_teacher_group_expired_enrollment(self):
  d=self.db('T');a=self.roster(d);s,g=self.context(d,a);self.member(d,g,student_id=a['student'],enrollment_id=a['enrollment'])
  st,e=uid(),uid()
  self.put(d,'students',student_id=st,org_id=a['org'],display_name='synthetic',status='active')
  self.put(d,'enrollments',enrollment_id=e,student_id=st,org_id=a['org'],school_id=a['school'],year_id=a['year'],classroom_id=a['room'],starts_at=0,ends_at=5,status='active')
  self.member(d,g,1,student_id=st,enrollment_id=e)
  self.reject(lambda:d.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?',(g,)))
 def test_classroom_exchange_without_teacher_runtime(self):
  t,s=self.db('T'),self.db('S');r=self.roster(t);session,group=self.context(t,r)
  student2,enrollment2=uid(),uid()
  self.put(t,'students',student_id=student2,org_id=r['org'],display_name='synthetic 2',status='active')
  self.put(t,'enrollments',enrollment_id=enrollment2,student_id=student2,org_id=r['org'],classroom_id=r['room'],school_id=r['school'],year_id=r['year'],starts_at=0,status='active')
  self.member(t,group,student_id=r['student'],enrollment_id=r['enrollment']);self.member(t,group,1,student_id=student2,enrollment_id=enrollment2)
  worker,ref,assignment,at,ag,rec,sg,report,rev,submission,message,stream=[uid() for _ in range(12)]
  policy=t.execute('SELECT policy_id FROM lab_sessions WHERE session_id=?',(session,)).fetchone()[0]
  # Explicit minimal projection. Test fixture assumes authenticated transfer, not a production sync adapter.
  for table in ('policy_versions','lab_sessions','session_groups'):
   rows=t.execute('SELECT * FROM '+table).fetchall();s.executemany('INSERT INTO '+table+' VALUES('+','.join('?' for _ in rows[0])+')',rows)
  for mid,ordinal in t.execute('SELECT member_id,ordinal FROM session_group_members WHERE group_id=?',(group,)):
   self.member(s,group,ordinal,member_id=mid)
  for d in (t,s):
   d.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?',(group,))
   self.put(d,'workstations',workstation_id=worker,installation_id=uid(),status='active')
   self.put(d,'content_references',reference_id=ref,pack_code='synthetic',pack_version='1',pack_digest=H,experiment_code='E5',experiment_version='1',variant_code='test',rubric_ref='test',manifest_ref=H)
   self.put(d,'session_assignments',assignment_id=assignment,group_id=group,content_reference_id=ref,policy_id=policy,policy_version=1,status='active')
   self.put(d,'attempt_grants',grant_id=ag,assignment_id=assignment,attempt_id=at,authorized_owner=worker,policy_id=policy,policy_version=1,status='issued',issued_at=10)
   self.put(d,'recipient_scopes',recipient_scope_id=rec,session_id=session,kind='coordinator',status='active')
   self.put(d,'submission_grants',grant_id=sg,assignment_id=assignment,authorized_attempt_id=at,recipient_scope_id=rec,policy_id=policy,policy_version=1,status='issued',issued_at=10)
   d.commit()
  self.put(s,'experiment_attempts',attempt_id=at,assignment_id=assignment,grant_id=ag,status='in_progress',created_at=10)
  self.put(s,'reports',report_id=report,attempt_id=at);self.put(s,'report_revisions',report_revision_id=rev,report_id=report,attempt_id=at,revision_number=1,status='draft',schema_version=1,body='{}');s.commit()
  envelope,version=x.prepare(s,sender=worker,recipient=rec,message=message,stream=stream,seq=1,submission=submission,grant=sg,assignment=assignment,attempt=at,revision=rev)
  x.submit(s,envelope,version,11);ack=x.receive(t,envelope,authenticated_sender=worker,local_recipient=rec,now=12,sign_receipt=sign);x.acknowledge(s,ack,verify_receipt=verify)
  self.assertEqual(t.execute('SELECT admission_status FROM received_submissions').fetchone(),('pending_review',))
  self.assertEqual(s.execute('SELECT state FROM outbox_messages').fetchone(),('confirmed',))
  self.assertNotIn('simulation_runs',self.tables(t));self.assertNotIn('students',self.tables(s))
  self.assertEqual(t.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(s.execute('PRAGMA foreign_key_check').fetchall(),[])
  t.execute("UPDATE enrollments SET status='ended',ends_at=15 WHERE enrollment_id=?",(r['enrollment'],))
  self.assertEqual(t.execute('SELECT count(*) FROM session_group_members WHERE group_id=?',(group,)).fetchone(),(2,))
if __name__=='__main__':unittest.main(verbosity=2)
