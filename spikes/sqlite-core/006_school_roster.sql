-- Experimental teacher-only roster. No identities or credentials on student PCs.
CREATE TABLE organizations (
 org_id BLOB NOT NULL PRIMARY KEY CHECK(length(org_id)=16 AND org_id<>zeroblob(16)),
 name TEXT NOT NULL CHECK(length(CAST(name AS BLOB)) BETWEEN 1 AND 512), source_scope TEXT
) STRICT;
CREATE TABLE schools (
 school_id BLOB NOT NULL PRIMARY KEY CHECK(length(school_id)=16 AND school_id<>zeroblob(16)),
 org_id BLOB NOT NULL REFERENCES organizations(org_id), name TEXT NOT NULL CHECK(length(CAST(name AS BLOB)) BETWEEN 1 AND 512),
 UNIQUE(org_id,school_id)
) STRICT;
CREATE TABLE campuses (
 campus_id BLOB NOT NULL PRIMARY KEY CHECK(length(campus_id)=16 AND campus_id<>zeroblob(16)),
 school_id BLOB NOT NULL REFERENCES schools(school_id), label TEXT NOT NULL CHECK(length(CAST(label AS BLOB)) BETWEEN 1 AND 512),
 UNIQUE(school_id,campus_id)
) STRICT;
CREATE TABLE academic_years (
 year_id BLOB NOT NULL PRIMARY KEY CHECK(length(year_id)=16 AND year_id<>zeroblob(16)),
 school_id BLOB NOT NULL REFERENCES schools(school_id), label TEXT NOT NULL,
 starts_at INTEGER NOT NULL, ends_at INTEGER NOT NULL CHECK(ends_at>starts_at),
 status TEXT NOT NULL CHECK(status IN ('active','closed')), UNIQUE(school_id,year_id)
) STRICT;
CREATE TABLE classrooms (
 classroom_id BLOB NOT NULL PRIMARY KEY CHECK(length(classroom_id)=16 AND classroom_id<>zeroblob(16)),
 year_id BLOB NOT NULL, school_id BLOB NOT NULL, campus_id BLOB,
 grade_code TEXT NOT NULL, name TEXT NOT NULL,
 FOREIGN KEY(school_id,year_id) REFERENCES academic_years(school_id,year_id),
 FOREIGN KEY(school_id,campus_id) REFERENCES campuses(school_id,campus_id),
 UNIQUE(school_id,year_id,classroom_id)
) STRICT;
CREATE TABLE users (
 user_id BLOB NOT NULL PRIMARY KEY CHECK(length(user_id)=16 AND user_id<>zeroblob(16)),
 status TEXT NOT NULL CHECK(status IN ('active','disabled')), credential_ref TEXT
) STRICT;
CREATE TABLE teacher_memberships (
 teacher_membership_id BLOB NOT NULL PRIMARY KEY CHECK(length(teacher_membership_id)=16 AND teacher_membership_id<>zeroblob(16)),
 user_id BLOB NOT NULL REFERENCES users(user_id), school_id BLOB NOT NULL REFERENCES schools(school_id),
 starts_at INTEGER NOT NULL, ends_at INTEGER CHECK(ends_at>starts_at), role TEXT NOT NULL CHECK(role='teacher'),
 status TEXT NOT NULL CHECK(status IN ('active','ended')), UNIQUE(school_id,teacher_membership_id)
) STRICT;
CREATE TABLE students (
 student_id BLOB NOT NULL PRIMARY KEY CHECK(length(student_id)=16 AND student_id<>zeroblob(16)),
 org_id BLOB NOT NULL REFERENCES organizations(org_id), display_name TEXT NOT NULL CHECK(length(CAST(display_name AS BLOB)) BETWEEN 1 AND 512),
 status TEXT NOT NULL CHECK(status IN ('active','inactive')), UNIQUE(org_id,student_id)
) STRICT;
CREATE TABLE enrollments (
 enrollment_id BLOB NOT NULL PRIMARY KEY CHECK(length(enrollment_id)=16 AND enrollment_id<>zeroblob(16)),
 student_id BLOB NOT NULL, org_id BLOB NOT NULL, classroom_id BLOB NOT NULL, school_id BLOB NOT NULL, year_id BLOB NOT NULL,
 starts_at INTEGER NOT NULL, ends_at INTEGER CHECK(ends_at>starts_at), status TEXT NOT NULL CHECK(status IN ('active','ended')),
 FOREIGN KEY(org_id,student_id) REFERENCES students(org_id,student_id),
 FOREIGN KEY(org_id,school_id) REFERENCES schools(org_id,school_id),
 FOREIGN KEY(school_id,year_id,classroom_id) REFERENCES classrooms(school_id,year_id,classroom_id),
 UNIQUE(enrollment_id,student_id), UNIQUE(classroom_id,enrollment_id)
) STRICT;
CREATE UNIQUE INDEX ux_active_class_enrollment ON enrollments(student_id,classroom_id) WHERE status='active';
CREATE INDEX ix_enrollment_class ON enrollments(classroom_id,status,enrollment_id);
CREATE TABLE classroom_teachers (
 classroom_teacher_id BLOB NOT NULL PRIMARY KEY CHECK(length(classroom_teacher_id)=16 AND classroom_teacher_id<>zeroblob(16)),
 classroom_id BLOB NOT NULL, school_id BLOB NOT NULL, year_id BLOB NOT NULL, teacher_membership_id BLOB NOT NULL,
 starts_at INTEGER NOT NULL, ends_at INTEGER CHECK(ends_at>starts_at),
 FOREIGN KEY(school_id,year_id,classroom_id) REFERENCES classrooms(school_id,year_id,classroom_id),
 FOREIGN KEY(school_id,teacher_membership_id) REFERENCES teacher_memberships(school_id,teacher_membership_id),
 UNIQUE(classroom_id,teacher_membership_id,starts_at)
) STRICT;
CREATE TRIGGER enrollment_identity BEFORE UPDATE ON enrollments
WHEN NEW.enrollment_id IS NOT OLD.enrollment_id OR NEW.student_id IS NOT OLD.student_id OR NEW.org_id IS NOT OLD.org_id
 OR NEW.classroom_id IS NOT OLD.classroom_id OR NEW.school_id IS NOT OLD.school_id OR NEW.year_id IS NOT OLD.year_id OR NEW.starts_at IS NOT OLD.starts_at
 OR (OLD.status='ended' AND NEW.status<>'ended')
BEGIN SELECT RAISE(ABORT,'enrollment history requires new row'); END;
CREATE TRIGGER teacher_membership_identity BEFORE UPDATE ON teacher_memberships
WHEN NEW.teacher_membership_id IS NOT OLD.teacher_membership_id OR NEW.user_id IS NOT OLD.user_id OR NEW.school_id IS NOT OLD.school_id OR NEW.role IS NOT OLD.role OR NEW.starts_at IS NOT OLD.starts_at OR (OLD.status='ended' AND NEW.status<>'ended')
BEGIN SELECT RAISE(ABORT,'immutable teacher membership identity'); END;
CREATE TRIGGER classroom_teacher_identity BEFORE UPDATE ON classroom_teachers
WHEN NEW.classroom_teacher_id IS NOT OLD.classroom_teacher_id OR NEW.classroom_id IS NOT OLD.classroom_id OR NEW.school_id IS NOT OLD.school_id OR NEW.year_id IS NOT OLD.year_id OR NEW.teacher_membership_id IS NOT OLD.teacher_membership_id OR NEW.starts_at IS NOT OLD.starts_at
BEGIN SELECT RAISE(ABORT,'immutable class teacher identity'); END;
-- Scope and interval verified at binding. Future changes to membership are rechecked by active use cases.
CREATE TRIGGER classroom_teacher_period_insert BEFORE INSERT ON classroom_teachers
WHEN NOT EXISTS(SELECT 1 FROM teacher_memberships m WHERE m.teacher_membership_id=NEW.teacher_membership_id AND m.school_id=NEW.school_id AND m.starts_at<=NEW.starts_at AND (m.ends_at IS NULL OR (NEW.ends_at IS NOT NULL AND NEW.ends_at<=m.ends_at)))
BEGIN SELECT RAISE(ABORT,'teacher interval outside membership'); END;
CREATE TRIGGER classroom_teacher_period_update BEFORE UPDATE ON classroom_teachers
WHEN NOT EXISTS(SELECT 1 FROM teacher_memberships m WHERE m.teacher_membership_id=NEW.teacher_membership_id AND m.school_id=NEW.school_id AND m.starts_at<=NEW.starts_at AND (m.ends_at IS NULL OR (NEW.ends_at IS NOT NULL AND NEW.ends_at<=m.ends_at)))
BEGIN SELECT RAISE(ABORT,'teacher interval outside membership'); END;
