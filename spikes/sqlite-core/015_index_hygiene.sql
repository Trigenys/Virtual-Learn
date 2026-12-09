-- Experimental index tuning after 014 (DB-05/DT-05).
-- 1. Drop indexes that are a leading prefix of a unique key:
--    simulation_runs(attempt_id,run_id) and execution_epochs(run_id,epoch_id) are UNIQUE and already serve these lookups.
-- 2. Index the per-student results lookup (vw_official_student_results WHERE student_id=?):
--    without them the view scans result_decisions; DT-05 measured 50 ms p95 after 1 year and 1.13 s after 5 years.
BEGIN;
DROP INDEX IF EXISTS ix_runs_attempt;
DROP INDEX IF EXISTS ix_epochs_run;
CREATE INDEX IF NOT EXISTS ix_group_members_student ON session_group_members(student_id);
CREATE INDEX IF NOT EXISTS ix_individual_results_member ON individual_results(group_member_id);
COMMIT;
