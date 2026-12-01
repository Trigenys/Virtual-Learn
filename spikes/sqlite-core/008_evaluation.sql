-- T-only experimental module; install after roster and receiver. No external publication.
BEGIN;
CREATE VIEW vw_current_student_enrollments AS
SELECT e.enrollment_id,e.student_id,e.org_id,e.school_id,e.classroom_id,e.year_id,e.starts_at,e.ends_at
FROM enrollments e JOIN academic_years y ON y.year_id=e.year_id
WHERE e.status='active' AND y.status='active';
-- Caller must additionally filter by authorized org/school and as-of timestamp.
CREATE VIEW vw_assignment_scope AS
SELECT a.assignment_id,g.group_id,s.school_id,s.year_id,s.classroom_id,s.teacher_membership_id,c.rubric_ref
FROM session_assignments a JOIN session_groups g USING(group_id) JOIN lab_sessions s USING(session_id)
JOIN content_references c ON c.reference_id=a.content_reference_id;
CREATE VIEW vw_assignment_teacher_scope AS
SELECT a.assignment_id,m.user_id,max(t.starts_at,m.starts_at) AS starts_at,
 CASE WHEN t.ends_at IS NULL THEN m.ends_at WHEN m.ends_at IS NULL THEN t.ends_at ELSE min(t.ends_at,m.ends_at) END AS ends_at
FROM vw_assignment_scope a JOIN classroom_teachers t ON t.classroom_id=a.classroom_id AND t.school_id=a.school_id AND t.year_id=a.year_id
JOIN teacher_memberships m ON m.teacher_membership_id=t.teacher_membership_id AND m.school_id=a.school_id
JOIN users u ON u.user_id=m.user_id WHERE m.status='active' AND u.status='active';
CREATE TABLE admission_decisions (
 received_id BLOB NOT NULL PRIMARY KEY REFERENCES received_submissions(received_id),
 actor_id BLOB NOT NULL REFERENCES users(user_id), decision TEXT NOT NULL CHECK(decision IN ('admitted','rejected')), at INTEGER NOT NULL,
 reason TEXT NOT NULL CHECK(length(CAST(reason AS BLOB)) BETWEEN 1 AND 4096)
) STRICT;
CREATE TRIGGER admission_guard BEFORE INSERT ON admission_decisions
WHEN NOT EXISTS(SELECT 1 FROM received_submissions r JOIN acceptance_receipts k USING(received_id) JOIN vw_assignment_teacher_scope t ON t.assignment_id=r.assignment_id
 WHERE r.received_id=NEW.received_id AND r.admission_status='pending_review' AND t.user_id=NEW.actor_id AND NEW.at>=max(t.starts_at,r.received_at) AND (t.ends_at IS NULL OR NEW.at<t.ends_at))
 OR (NEW.decision='admitted' AND (SELECT count(*) FROM received_participants p WHERE p.received_id=NEW.received_id)<>(SELECT count(*) FROM received_submissions r JOIN vw_assignment_scope a USING(assignment_id) JOIN session_group_members m ON m.group_id=a.group_id WHERE r.received_id=NEW.received_id))
BEGIN SELECT RAISE(ABORT,'invalid admission actor, receipt or participant set'); END;
CREATE TRIGGER admission_apply AFTER INSERT ON admission_decisions
BEGIN UPDATE received_submissions SET admission_status=NEW.decision WHERE received_id=NEW.received_id; END;
CREATE TRIGGER admission_requires_history BEFORE UPDATE OF admission_status ON received_submissions
WHEN NEW.admission_status<>OLD.admission_status AND NOT EXISTS(SELECT 1 FROM admission_decisions WHERE received_id=NEW.received_id AND decision=NEW.admission_status)
BEGIN SELECT RAISE(ABORT,'admission requires decision'); END;
CREATE TABLE received_participants (
 received_id BLOB NOT NULL REFERENCES received_submissions(received_id), member_id BLOB NOT NULL REFERENCES session_group_members(member_id),
 participant_snapshot TEXT NOT NULL CHECK(json_valid(participant_snapshot)=1), PRIMARY KEY(received_id,member_id)
) STRICT;
CREATE TRIGGER received_participant_guard BEFORE INSERT ON received_participants
WHEN NOT EXISTS(SELECT 1 FROM received_submissions r JOIN vw_assignment_scope a USING(assignment_id) JOIN session_group_members m ON m.group_id=a.group_id
 WHERE r.received_id=NEW.received_id AND r.admission_status='pending_review' AND m.member_id=NEW.member_id AND m.participant_snapshot=NEW.participant_snapshot)
BEGIN SELECT RAISE(ABORT,'participant outside frozen group'); END;
CREATE TABLE selection_history (
 selection_id BLOB NOT NULL PRIMARY KEY CHECK(length(selection_id)=16 AND selection_id<>zeroblob(16)), assignment_id BLOB NOT NULL REFERENCES session_assignments(assignment_id),
 received_id BLOB, supersedes_id BLOB, decision TEXT NOT NULL CHECK(decision IN ('select','replace','withdraw')), at INTEGER NOT NULL, actor_id BLOB NOT NULL REFERENCES users(user_id),
 FOREIGN KEY(assignment_id,received_id) REFERENCES received_submissions(assignment_id,received_id), FOREIGN KEY(assignment_id,supersedes_id) REFERENCES selection_history(assignment_id,selection_id),
 UNIQUE(assignment_id,selection_id), UNIQUE(supersedes_id), CHECK((decision='withdraw' AND received_id IS NULL) OR (decision<>'withdraw' AND received_id IS NOT NULL))
) STRICT;
CREATE UNIQUE INDEX ux_selection_root ON selection_history(assignment_id) WHERE supersedes_id IS NULL;
CREATE VIEW vw_selection_head AS SELECT h.* FROM selection_history h WHERE NOT EXISTS(SELECT 1 FROM selection_history n WHERE n.supersedes_id=h.selection_id);
CREATE VIEW official_submission_selections AS SELECT assignment_id,received_id,selection_id,actor_id AS selected_by,at AS selected_at FROM vw_selection_head WHERE decision<>'withdraw';
CREATE TRIGGER selection_guard BEFORE INSERT ON selection_history
WHEN NOT EXISTS(SELECT 1 FROM vw_assignment_teacher_scope t WHERE t.assignment_id=NEW.assignment_id AND t.user_id=NEW.actor_id AND NEW.at>=t.starts_at AND (t.ends_at IS NULL OR NEW.at<t.ends_at))
 OR (NEW.received_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM received_submissions r WHERE r.received_id=NEW.received_id AND r.assignment_id=NEW.assignment_id AND r.admission_status='admitted'))
 OR NOT ((NEW.supersedes_id IS NULL AND NEW.decision='select' AND NOT EXISTS(SELECT 1 FROM vw_selection_head WHERE assignment_id=NEW.assignment_id)) OR EXISTS(
 SELECT 1 FROM vw_selection_head h WHERE h.assignment_id=NEW.assignment_id AND h.selection_id=NEW.supersedes_id AND NEW.at>=h.at AND ((h.decision='withdraw' AND NEW.decision='select') OR (h.decision<>'withdraw' AND (NEW.decision='withdraw' OR (NEW.decision='replace' AND NEW.received_id<>h.received_id))))))
BEGIN SELECT RAISE(ABORT,'invalid selection decision or stale head'); END;
CREATE TABLE evaluations (
 evaluation_id BLOB NOT NULL PRIMARY KEY CHECK(length(evaluation_id)=16 AND evaluation_id<>zeroblob(16)), received_id BLOB NOT NULL UNIQUE REFERENCES received_submissions(received_id), rubric_ref TEXT NOT NULL
) STRICT;
CREATE TRIGGER evaluation_guard BEFORE INSERT ON evaluations
WHEN NOT EXISTS(SELECT 1 FROM received_submissions r JOIN vw_assignment_scope a USING(assignment_id) WHERE r.received_id=NEW.received_id AND r.admission_status='admitted' AND a.rubric_ref=NEW.rubric_ref)
BEGIN SELECT RAISE(ABORT,'evaluation requires admitted receipt and exact rubric'); END;
CREATE TABLE evaluation_revisions (
 evaluation_revision_id BLOB NOT NULL PRIMARY KEY CHECK(length(evaluation_revision_id)=16 AND evaluation_revision_id<>zeroblob(16)), evaluation_id BLOB NOT NULL REFERENCES evaluations(evaluation_id), revision_no INTEGER NOT NULL CHECK(revision_no>=1),
 status TEXT NOT NULL CHECK(status IN ('draft','finalized')), author_id BLOB NOT NULL REFERENCES users(user_id), created_at INTEGER NOT NULL,
 score_scaled INTEGER, scale INTEGER, max_score_scaled INTEGER, finalized_at INTEGER, supersedes_revision_id BLOB, lock_version INTEGER NOT NULL DEFAULT 0 CHECK(lock_version>=0),
 UNIQUE(evaluation_id,revision_no), UNIQUE(evaluation_id,evaluation_revision_id), UNIQUE(supersedes_revision_id), FOREIGN KEY(evaluation_id,supersedes_revision_id) REFERENCES evaluation_revisions(evaluation_id,evaluation_revision_id),
 CHECK((score_scaled IS NULL AND scale IS NULL AND max_score_scaled IS NULL) OR (score_scaled IS NOT NULL AND scale IS NOT NULL AND max_score_scaled IS NOT NULL AND score_scaled BETWEEN 0 AND max_score_scaled AND scale>0 AND max_score_scaled>0)),
 CHECK((status='draft' AND finalized_at IS NULL) OR (status='finalized' AND finalized_at IS NOT NULL AND finalized_at>=created_at))
) STRICT;
CREATE UNIQUE INDEX ux_evaluation_draft ON evaluation_revisions(evaluation_id) WHERE status='draft';
CREATE TRIGGER evaluation_revision_insert BEFORE INSERT ON evaluation_revisions
WHEN NEW.status<>'draft' OR NOT EXISTS(SELECT 1 FROM evaluations e JOIN received_submissions r USING(received_id) JOIN vw_assignment_teacher_scope t USING(assignment_id) WHERE e.evaluation_id=NEW.evaluation_id AND t.user_id=NEW.author_id AND NEW.created_at>=t.starts_at AND (t.ends_at IS NULL OR NEW.created_at<t.ends_at))
 OR NOT ((NEW.revision_no=1 AND NEW.supersedes_revision_id IS NULL) OR EXISTS(SELECT 1 FROM evaluation_revisions p WHERE p.evaluation_id=NEW.evaluation_id AND p.evaluation_revision_id=NEW.supersedes_revision_id AND p.status='finalized' AND p.revision_no=NEW.revision_no-1 AND p.finalized_at<=NEW.created_at))
BEGIN SELECT RAISE(ABORT,'invalid evaluation revision'); END;
CREATE TABLE evaluation_items (
 evaluation_revision_id BLOB NOT NULL REFERENCES evaluation_revisions(evaluation_revision_id), criterion_code TEXT NOT NULL CHECK(length(CAST(criterion_code AS BLOB)) BETWEEN 1 AND 128),
 score_scaled INTEGER, scale INTEGER, max_score_scaled INTEGER, feedback TEXT CHECK(length(CAST(feedback AS BLOB))<=32768), PRIMARY KEY(evaluation_revision_id,criterion_code),
 CHECK((score_scaled IS NULL AND scale IS NULL AND max_score_scaled IS NULL) OR (score_scaled IS NOT NULL AND scale IS NOT NULL AND max_score_scaled IS NOT NULL AND score_scaled BETWEEN 0 AND max_score_scaled AND scale>0 AND max_score_scaled>0))
) STRICT;
CREATE TABLE individual_results (
 result_id BLOB NOT NULL PRIMARY KEY CHECK(length(result_id)=16 AND result_id<>zeroblob(16)), evaluation_revision_id BLOB NOT NULL REFERENCES evaluation_revisions(evaluation_revision_id), group_member_id BLOB NOT NULL REFERENCES session_group_members(member_id),
 score_scaled INTEGER, scale INTEGER, max_score_scaled INTEGER, attribution_policy_id BLOB NOT NULL, attribution_policy_version INTEGER NOT NULL,
 FOREIGN KEY(attribution_policy_id,attribution_policy_version) REFERENCES policy_versions(policy_id,version), UNIQUE(evaluation_revision_id,group_member_id),
 CHECK((score_scaled IS NULL AND scale IS NULL AND max_score_scaled IS NULL) OR (score_scaled IS NOT NULL AND scale IS NOT NULL AND max_score_scaled IS NOT NULL AND score_scaled BETWEEN 0 AND max_score_scaled AND scale>0 AND max_score_scaled>0))
) STRICT;
CREATE TRIGGER evaluation_item_identity BEFORE UPDATE ON evaluation_items WHEN NEW.evaluation_revision_id IS NOT OLD.evaluation_revision_id OR NEW.criterion_code IS NOT OLD.criterion_code BEGIN SELECT RAISE(ABORT,'immutable criterion identity'); END;
CREATE TRIGGER individual_result_scope BEFORE INSERT ON individual_results
WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions v JOIN evaluations e USING(evaluation_id) JOIN received_participants p USING(received_id) JOIN received_submissions r USING(received_id) JOIN policy_versions q ON q.policy_id=NEW.attribution_policy_id AND q.version=NEW.attribution_policy_version WHERE v.evaluation_revision_id=NEW.evaluation_revision_id AND v.status='draft' AND p.member_id=NEW.group_member_id AND q.kind='attribution' AND q.scope_id=r.assignment_id)
BEGIN SELECT RAISE(ABORT,'invalid participant or attribution policy'); END;
-- Change drafts by delete+insert, not mutable identity or scope.
CREATE TRIGGER individual_result_no_update BEFORE UPDATE ON individual_results BEGIN SELECT RAISE(ABORT,'replace draft result explicitly'); END;
CREATE TRIGGER evaluation_finalize BEFORE UPDATE ON evaluation_revisions
WHEN OLD.status='finalized' OR NEW.evaluation_revision_id IS NOT OLD.evaluation_revision_id OR NEW.evaluation_id IS NOT OLD.evaluation_id OR NEW.revision_no IS NOT OLD.revision_no OR NEW.author_id IS NOT OLD.author_id OR NEW.created_at IS NOT OLD.created_at OR NEW.supersedes_revision_id IS NOT OLD.supersedes_revision_id OR NEW.lock_version<>OLD.lock_version+1
 OR (NEW.status='finalized' AND (NOT EXISTS(SELECT 1 FROM evaluations e JOIN received_submissions r USING(received_id) JOIN vw_assignment_teacher_scope t USING(assignment_id) WHERE e.evaluation_id=NEW.evaluation_id AND t.user_id=NEW.author_id AND NEW.finalized_at>=t.starts_at AND (t.ends_at IS NULL OR NEW.finalized_at<t.ends_at))
 OR NOT EXISTS(SELECT 1 FROM evaluation_items WHERE evaluation_revision_id=NEW.evaluation_revision_id)
 OR NOT EXISTS(SELECT 1 FROM individual_results WHERE evaluation_revision_id=NEW.evaluation_revision_id)
 OR EXISTS(SELECT 1 FROM evaluations e JOIN received_participants p USING(received_id) WHERE e.evaluation_id=NEW.evaluation_id AND NOT EXISTS(SELECT 1 FROM individual_results i WHERE i.evaluation_revision_id=NEW.evaluation_revision_id AND i.group_member_id=p.member_id))))
BEGIN SELECT RAISE(ABORT,'invalid or incomplete evaluation finalization'); END;
CREATE TABLE result_decisions (
 decision_id BLOB NOT NULL PRIMARY KEY CHECK(length(decision_id)=16 AND decision_id<>zeroblob(16)), result_id BLOB NOT NULL REFERENCES individual_results(result_id), actor_id BLOB NOT NULL REFERENCES users(user_id),
 decision TEXT NOT NULL CHECK(decision IN ('authorized','withdrawn')), at INTEGER NOT NULL, selection_id BLOB NOT NULL REFERENCES selection_history(selection_id), supersedes_id BLOB, UNIQUE(result_id,decision_id), UNIQUE(supersedes_id), FOREIGN KEY(result_id,supersedes_id) REFERENCES result_decisions(result_id,decision_id)
) STRICT;
CREATE UNIQUE INDEX ux_result_decision_root ON result_decisions(result_id) WHERE supersedes_id IS NULL;
CREATE VIEW vw_result_decision_head AS SELECT d.* FROM result_decisions d WHERE NOT EXISTS(SELECT 1 FROM result_decisions n WHERE n.supersedes_id=d.decision_id);
CREATE VIEW vw_latest_finalized_evaluations AS SELECT v.* FROM evaluation_revisions v WHERE status='finalized' AND revision_no=(SELECT max(n.revision_no) FROM evaluation_revisions n WHERE n.evaluation_id=v.evaluation_id AND n.status='finalized');
CREATE VIEW vw_official_student_results AS SELECT s.assignment_id,i.result_id,i.group_member_id,m.student_id,m.enrollment_id,i.score_scaled,i.scale,i.max_score_scaled,v.revision_no,d.at AS authorized_at
FROM official_submission_selections s JOIN evaluations e USING(received_id) JOIN vw_latest_finalized_evaluations v USING(evaluation_id) JOIN individual_results i USING(evaluation_revision_id) JOIN vw_result_decision_head d USING(result_id) JOIN session_group_members m ON m.member_id=i.group_member_id WHERE d.decision='authorized' AND d.selection_id=s.selection_id;
CREATE TRIGGER result_decision_guard BEFORE INSERT ON result_decisions
WHEN NOT EXISTS(SELECT 1 FROM individual_results i JOIN evaluation_revisions v USING(evaluation_revision_id) JOIN evaluations e USING(evaluation_id) JOIN received_submissions r USING(received_id) JOIN vw_assignment_teacher_scope t USING(assignment_id) WHERE i.result_id=NEW.result_id AND v.status='finalized' AND NEW.at>=max(v.finalized_at,t.starts_at) AND t.user_id=NEW.actor_id AND (t.ends_at IS NULL OR NEW.at<t.ends_at) AND (NEW.decision='withdrawn' OR (i.score_scaled IS NOT NULL AND EXISTS(SELECT 1 FROM official_submission_selections s JOIN vw_latest_finalized_evaluations z ON z.evaluation_id=e.evaluation_id WHERE s.received_id=e.received_id AND s.selection_id=NEW.selection_id AND z.evaluation_revision_id=v.evaluation_revision_id))))
 OR NOT ((NEW.supersedes_id IS NULL AND NEW.decision='authorized' AND NOT EXISTS(SELECT 1 FROM vw_result_decision_head WHERE result_id=NEW.result_id)) OR EXISTS(SELECT 1 FROM vw_result_decision_head d WHERE d.result_id=NEW.result_id AND d.decision_id=NEW.supersedes_id AND d.decision='authorized' AND NEW.decision='withdrawn' AND NEW.selection_id=d.selection_id AND NEW.at>=d.at))
BEGIN SELECT RAISE(ABORT,'invalid result officialization'); END;
CREATE TRIGGER admission_decisions_no_update BEFORE UPDATE ON admission_decisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER admission_decisions_no_delete BEFORE DELETE ON admission_decisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER received_participants_no_update BEFORE UPDATE ON received_participants BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER received_participants_no_delete BEFORE DELETE ON received_participants BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER selection_history_no_update BEFORE UPDATE ON selection_history BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER selection_history_no_delete BEFORE DELETE ON selection_history BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER evaluations_no_update BEFORE UPDATE ON evaluations BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER evaluations_no_delete BEFORE DELETE ON evaluations BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER result_decisions_no_update BEFORE UPDATE ON result_decisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER result_decisions_no_delete BEFORE DELETE ON result_decisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER evaluation_revision_no_delete BEFORE DELETE ON evaluation_revisions BEGIN SELECT RAISE(ABORT,'retain revision history'); END;
CREATE TRIGGER evaluation_items_draft_insert BEFORE INSERT ON evaluation_items WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=NEW.evaluation_revision_id AND status='draft') BEGIN SELECT RAISE(ABORT,'frozen evaluation children'); END;
CREATE TRIGGER evaluation_items_draft_update BEFORE UPDATE ON evaluation_items WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=OLD.evaluation_revision_id AND status='draft') OR NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=NEW.evaluation_revision_id AND status='draft') BEGIN SELECT RAISE(ABORT,'frozen evaluation children'); END;
CREATE TRIGGER evaluation_items_draft_delete BEFORE DELETE ON evaluation_items WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=OLD.evaluation_revision_id AND status='draft') BEGIN SELECT RAISE(ABORT,'frozen evaluation children'); END;
CREATE TRIGGER individual_results_draft_insert BEFORE INSERT ON individual_results WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=NEW.evaluation_revision_id AND status='draft') BEGIN SELECT RAISE(ABORT,'frozen evaluation children'); END;
CREATE TRIGGER individual_results_draft_update BEFORE UPDATE ON individual_results WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=OLD.evaluation_revision_id AND status='draft') OR NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=NEW.evaluation_revision_id AND status='draft') BEGIN SELECT RAISE(ABORT,'frozen evaluation children'); END;
CREATE TRIGGER individual_results_draft_delete BEFORE DELETE ON individual_results WHEN NOT EXISTS(SELECT 1 FROM evaluation_revisions WHERE evaluation_revision_id=OLD.evaluation_revision_id AND status='draft') BEGIN SELECT RAISE(ABORT,'frozen evaluation children'); END;
COMMIT;
