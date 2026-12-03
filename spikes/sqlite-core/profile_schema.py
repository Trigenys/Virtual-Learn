"""Experimental clean-install composition only; not the production migration runner."""
from pathlib import Path
import re
import sqlite3
ROOT = Path(__file__).parent
COMMON = {'policy_versions','workstations','content_releases','content_references','lab_sessions','session_groups','session_group_members','session_assignments','attempt_grants'}
ROSTER = {'organizations','schools','campuses','academic_years','classrooms','users','teacher_memberships','students','enrollments','classroom_teachers'}
CLASS_CHECK = "CHECK(mode='autonomous' AND school_id IS NULL AND classroom_id IS NULL AND year_id IS NULL AND teacher_membership_id IS NULL)"
CLASS_REPLACEMENT = "CHECK(mode='classroom' AND school_id IS NOT NULL AND classroom_id IS NOT NULL AND year_id IS NOT NULL AND teacher_membership_id IS NOT NULL)"
MEMBER_CHECK = 'CHECK(enrollment_id IS NULL AND student_id IS NULL)'
CLASS_GUARDS = """
CREATE TRIGGER class_session_scope_immutable BEFORE UPDATE ON lab_sessions
WHEN NEW.session_id IS NOT OLD.session_id OR NEW.school_id IS NOT OLD.school_id OR NEW.classroom_id IS NOT OLD.classroom_id OR NEW.year_id IS NOT OLD.year_id OR NEW.teacher_membership_id IS NOT OLD.teacher_membership_id OR NEW.mode IS NOT OLD.mode
BEGIN SELECT RAISE(ABORT,'immutable class scope'); END;
CREATE TRIGGER classroom_group_no_prefreeze BEFORE INSERT ON session_groups
WHEN NEW.frozen_at IS NOT NULL BEGIN SELECT RAISE(ABORT,'create group before freeze'); END;
CREATE TRIGGER classroom_group_size BEFORE UPDATE OF frozen_at ON session_groups
WHEN OLD.frozen_at IS NULL AND NEW.frozen_at IS NOT NULL AND (SELECT count(*) FROM session_group_members WHERE group_id=NEW.group_id) NOT BETWEEN 2 AND 3
BEGIN SELECT RAISE(ABORT,'classroom group requires 2 to 3 members'); END;
CREATE TRIGGER classroom_group_scope BEFORE UPDATE ON session_groups
WHEN NEW.group_id IS NOT OLD.group_id OR NEW.session_id IS NOT OLD.session_id
BEGIN SELECT RAISE(ABORT,'immutable group scope'); END;
"""

def statements(raw):
    pending = ''
    for line in raw.splitlines(keepends=True):
        if not line.strip() or line.lstrip().startswith('--'): continue
        pending += line
        if sqlite3.complete_statement(pending):
            yield pending.strip(); pending = ''
    if pending.strip(): raise ValueError('incomplete SQL')

def body(name):
    for sql in statements((ROOT/name).read_text()):
        if sql.upper() in ('BEGIN;', 'COMMIT;'): continue
        if sql.upper().startswith('PRAGMA '): continue
        yield sql

def replace_once(s,old,new):
    if s.count(old)!=1: raise ValueError('unexpected base schema anchor')
    return s.replace(old,new)

def core(profile):
    for sql in body('001_autonomous_core.sql'):
        table = re.match(r'CREATE TABLE (\w+) ', sql)
        target = re.match(r'CREATE (?:UNIQUE )?INDEX \w+ ON (\w+)\(', sql) or re.match(r'CREATE TRIGGER \w+ (?:BEFORE|AFTER) \w+ ON (\w+)',sql)
        if not table and not target: raise ValueError('unclassified base SQL statement')
        if profile=='T' and (table or target)[1] not in COMMON: continue
        if profile in ('T','S') and table:
            if table[1]=='lab_sessions':
                replacement=CLASS_REPLACEMENT
                if profile=='T': replacement+=',\n  FOREIGN KEY(school_id,year_id,classroom_id) REFERENCES classrooms(school_id,year_id,classroom_id),\n  FOREIGN KEY(school_id,teacher_membership_id) REFERENCES teacher_memberships(school_id,teacher_membership_id)'
                sql=replace_once(sql,CLASS_CHECK,replacement)
            if table[1]=='session_group_members' and profile=='T':
                sql=replace_once(sql,MEMBER_CHECK,'CHECK(enrollment_id IS NOT NULL AND student_id IS NOT NULL),\n  FOREIGN KEY(enrollment_id,student_id) REFERENCES enrollments(enrollment_id,student_id)')
        yield sql

def install(db,profile):
    if profile not in ('A','S','T'): raise ValueError('unknown profile')
    if db.in_transaction or db.execute("SELECT 1 FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' LIMIT 1").fetchone(): raise ValueError('empty database required')
    db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA recursive_triggers=ON')
    if db.execute('PRAGMA foreign_keys').fetchone()!=(1,) or db.execute('PRAGMA recursive_triggers').fetchone()!=(1,): raise RuntimeError('unsafe connection')
    sql=compose(profile)
    try:
        db.executescript('BEGIN IMMEDIATE;\n'+'\n'.join(sql)+'\nCOMMIT;')
    except BaseException:
        db.rollback(); raise

def compose(profile):
    """Ordered base statements of one profile; shared by install() and the migration runner."""
    if profile not in ('A','S','T'): raise ValueError('unknown profile')
    sql=[]
    if profile=='T': sql.extend(body('006_school_roster.sql'))
    sql.extend(core(profile))
    if profile in ('T','S'): sql.append(CLASS_GUARDS)
    if profile=='T': sql.extend(body('007_teacher_profile_guards.sql'))
    if profile in ('A','S'): sql.extend(body('002_read_models.sql'))
    sql.extend(body('003_exchange_common.sql'))
    if profile in ('A','S'): sql.extend(body('004_exchange_sender.sql'))
    if profile in ('A','T'): sql.extend(body('005_exchange_receiver.sql'))
    return sql
