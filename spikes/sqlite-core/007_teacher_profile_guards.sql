-- Teacher profile: physical roster scope. Authorization remains a domain responsibility.
CREATE TRIGGER class_session_active_insert BEFORE INSERT ON lab_sessions
WHEN NEW.status IN ('ready','active') AND NOT EXISTS(
 SELECT 1 FROM classroom_teachers c JOIN teacher_memberships m USING(teacher_membership_id) JOIN users u ON u.user_id=m.user_id
 JOIN academic_years y ON y.year_id=NEW.year_id
 WHERE c.classroom_id=NEW.classroom_id AND c.school_id=NEW.school_id AND c.year_id=NEW.year_id AND c.teacher_membership_id=NEW.teacher_membership_id
 AND m.status='active' AND u.status='active' AND y.status='active' AND NEW.started_at IS NOT NULL
 AND NEW.started_at>=max(c.starts_at,m.starts_at,y.starts_at) AND NEW.started_at<y.ends_at
 AND (c.ends_at IS NULL OR NEW.started_at<c.ends_at) AND (m.ends_at IS NULL OR NEW.started_at<m.ends_at))
BEGIN SELECT RAISE(ABORT,'invalid class teacher or time scope'); END;
CREATE TRIGGER class_session_active_update BEFORE UPDATE ON lab_sessions
WHEN NEW.status IN ('ready','active') AND NOT EXISTS(
 SELECT 1 FROM classroom_teachers c JOIN teacher_memberships m USING(teacher_membership_id) JOIN users u ON u.user_id=m.user_id
 JOIN academic_years y ON y.year_id=NEW.year_id
 WHERE c.classroom_id=NEW.classroom_id AND c.school_id=NEW.school_id AND c.year_id=NEW.year_id AND c.teacher_membership_id=NEW.teacher_membership_id
 AND m.status='active' AND u.status='active' AND y.status='active' AND NEW.started_at IS NOT NULL
 AND NEW.started_at>=max(c.starts_at,m.starts_at,y.starts_at) AND NEW.started_at<y.ends_at
 AND (c.ends_at IS NULL OR NEW.started_at<c.ends_at) AND (m.ends_at IS NULL OR NEW.started_at<m.ends_at))
BEGIN SELECT RAISE(ABORT,'invalid class teacher or time scope'); END;
CREATE TRIGGER teacher_member_scope_insert BEFORE INSERT ON session_group_members
WHEN NOT EXISTS(SELECT 1 FROM session_groups g JOIN lab_sessions s USING(session_id) JOIN enrollments e ON e.enrollment_id=NEW.enrollment_id
 WHERE g.group_id=NEW.group_id AND e.student_id=NEW.student_id AND e.school_id=s.school_id AND e.year_id=s.year_id AND e.classroom_id=s.classroom_id AND e.status='active')
BEGIN SELECT RAISE(ABORT,'member enrollment scope mismatch'); END;
CREATE TRIGGER teacher_member_scope_update BEFORE UPDATE ON session_group_members
WHEN NOT EXISTS(SELECT 1 FROM session_groups g JOIN lab_sessions s USING(session_id) JOIN enrollments e ON e.enrollment_id=NEW.enrollment_id
 WHERE g.group_id=NEW.group_id AND e.student_id=NEW.student_id AND e.school_id=s.school_id AND e.year_id=s.year_id AND e.classroom_id=s.classroom_id AND e.status='active')
BEGIN SELECT RAISE(ABORT,'member enrollment scope mismatch'); END;
CREATE TRIGGER teacher_group_freeze_scope BEFORE UPDATE OF frozen_at ON session_groups
WHEN OLD.frozen_at IS NULL AND NEW.frozen_at IS NOT NULL AND EXISTS(
 SELECT 1 FROM session_group_members m JOIN enrollments e ON e.enrollment_id=m.enrollment_id JOIN lab_sessions s ON s.session_id=NEW.session_id
 WHERE m.group_id=NEW.group_id AND (e.status<>'active' OR e.classroom_id<>s.classroom_id OR e.school_id<>s.school_id OR e.year_id<>s.year_id OR e.starts_at>NEW.frozen_at OR (e.ends_at IS NOT NULL AND NEW.frozen_at>=e.ends_at)))
BEGIN SELECT RAISE(ABORT,'enrollment invalid at freeze'); END;
CREATE UNIQUE INDEX ux_group_enrollment ON session_group_members(group_id,enrollment_id);
