-- Experimental read model. Views do not enforce authorization.
BEGIN;
CREATE VIEW vw_active_simulation_runs AS
SELECT run_id, attempt_id, execution_manifest_id, status, created_at
FROM simulation_runs WHERE status IN ('initialized','running','paused');

CREATE VIEW vw_latest_checkpoints AS
SELECT c.run_id,c.epoch_id,c.revision_number,c.schema_version,c.codec,
       c.simulation_time,c.payload_digest,c.byte_size,c.created_at
FROM state_checkpoints c
WHERE c.revision_number=(SELECT max(x.revision_number) FROM state_checkpoints x
 WHERE x.run_id=c.run_id AND x.epoch_id=c.epoch_id);

CREATE VIEW vw_latest_frozen_reports AS
SELECT r.report_id,r.attempt_id,r.report_revision_id,r.revision_number,r.frozen_at,r.body_digest
FROM report_revisions r WHERE r.status='frozen' AND r.revision_number=(
 SELECT max(x.revision_number) FROM report_revisions x
 WHERE x.report_id=r.report_id AND x.status='frozen');

CREATE VIEW vw_attempt_summary AS
SELECT a.attempt_id,a.assignment_id,a.status,a.created_at,
 (SELECT count(*) FROM simulation_runs r WHERE r.attempt_id=a.attempt_id) AS run_count,
 (SELECT count(*) FROM measurement_evidence e WHERE e.attempt_id=a.attempt_id) AS evidence_count,
 (SELECT count(*) FROM reports r WHERE r.attempt_id=a.attempt_id) AS report_count
FROM experiment_attempts a;
COMMIT;
