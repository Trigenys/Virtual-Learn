-- MPD V3.2.1 autonomous persistence spike; not production.
-- Set foreign_keys=ON on EVERY connection, before transactions.

PRAGMA foreign_keys=ON;

PRAGMA recursive_triggers=ON;

BEGIN;

CREATE TABLE policy_versions (
  policy_id BLOB NOT NULL CHECK(length(policy_id)=16 AND policy_id<>zeroblob(16)),
  version INTEGER NOT NULL CHECK(version>=0),
  kind TEXT NOT NULL CHECK(length(CAST(kind AS BLOB)) BETWEEN 1 AND 512),
  scope_id BLOB NOT NULL CHECK(length(scope_id)=16 AND scope_id<>zeroblob(16)),
  settings TEXT NOT NULL CHECK(json_valid(settings)=1),
  digest BLOB NOT NULL CHECK(length(digest)=32),
  created_at INTEGER NOT NULL,
  PRIMARY KEY(policy_id,version)
) STRICT;

CREATE TABLE workstations (
  workstation_id BLOB NOT NULL CHECK(length(workstation_id)=16 AND workstation_id<>zeroblob(16)),
  installation_id BLOB NOT NULL CHECK(length(installation_id)=16 AND installation_id<>zeroblob(16)),
  public_key_ref TEXT CHECK(length(CAST(public_key_ref AS BLOB)) BETWEEN 1 AND 512),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  PRIMARY KEY(workstation_id),
  UNIQUE(installation_id),
  CHECK(status IN ('active','disabled'))
) STRICT;

CREATE TABLE content_releases (
  release_id BLOB NOT NULL CHECK(length(release_id)=16 AND release_id<>zeroblob(16)),
  pack_code TEXT NOT NULL CHECK(length(CAST(pack_code AS BLOB)) BETWEEN 1 AND 512),
  version TEXT NOT NULL CHECK(length(CAST(version AS BLOB)) BETWEEN 1 AND 512),
  manifest_digest BLOB NOT NULL CHECK(length(manifest_digest)=32),
  resolved_dependency_digest BLOB NOT NULL CHECK(length(resolved_dependency_digest)=32),
  schema_version INTEGER NOT NULL CHECK(schema_version>=0),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  PRIMARY KEY(release_id),
  UNIQUE(pack_code,version)
) STRICT;

CREATE TABLE content_references (
  reference_id BLOB NOT NULL CHECK(length(reference_id)=16 AND reference_id<>zeroblob(16)),
  release_id BLOB CHECK(length(release_id)=16 AND release_id<>zeroblob(16)),
  pack_code TEXT NOT NULL CHECK(length(CAST(pack_code AS BLOB)) BETWEEN 1 AND 512),
  pack_version TEXT NOT NULL CHECK(length(CAST(pack_version AS BLOB)) BETWEEN 1 AND 512),
  pack_digest BLOB NOT NULL CHECK(length(pack_digest)=32),
  experiment_code TEXT NOT NULL CHECK(length(CAST(experiment_code AS BLOB)) BETWEEN 1 AND 512),
  experiment_version TEXT NOT NULL CHECK(length(CAST(experiment_version AS BLOB)) BETWEEN 1 AND 512),
  variant_code TEXT NOT NULL CHECK(length(CAST(variant_code AS BLOB)) BETWEEN 1 AND 512),
  rubric_ref TEXT NOT NULL CHECK(length(CAST(rubric_ref AS BLOB)) BETWEEN 1 AND 512),
  manifest_ref BLOB NOT NULL CHECK(length(manifest_ref)=32),
  PRIMARY KEY(reference_id),
  FOREIGN KEY(release_id) REFERENCES content_releases,
  UNIQUE(pack_code,pack_version,pack_digest,experiment_code,experiment_version,variant_code,rubric_ref,manifest_ref)
) STRICT;

CREATE TABLE lab_sessions (
  session_id BLOB NOT NULL CHECK(length(session_id)=16 AND session_id<>zeroblob(16)),
  school_id BLOB CHECK(length(school_id)=16 AND school_id<>zeroblob(16)),
  classroom_id BLOB CHECK(length(classroom_id)=16 AND classroom_id<>zeroblob(16)),
  year_id BLOB CHECK(length(year_id)=16 AND year_id<>zeroblob(16)),
  teacher_membership_id BLOB CHECK(length(teacher_membership_id)=16 AND teacher_membership_id<>zeroblob(16)),
  mode TEXT NOT NULL CHECK(length(CAST(mode AS BLOB)) BETWEEN 1 AND 512),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  policy_id BLOB NOT NULL CHECK(length(policy_id)=16 AND policy_id<>zeroblob(16)),
  policy_version INTEGER NOT NULL CHECK(policy_version>=0),
  started_at INTEGER,
  closed_at INTEGER,
  lock_version INTEGER NOT NULL DEFAULT 0 CHECK(lock_version>=0),
  PRIMARY KEY(session_id),
  FOREIGN KEY(policy_id,policy_version) REFERENCES policy_versions,
  CHECK(mode='autonomous' AND school_id IS NULL AND classroom_id IS NULL AND year_id IS NULL AND teacher_membership_id IS NULL),
  CHECK(status IN ('draft','ready','active','closed','cancelled'))
) STRICT;

CREATE TABLE session_groups (
  group_id BLOB NOT NULL CHECK(length(group_id)=16 AND group_id<>zeroblob(16)),
  session_id BLOB NOT NULL CHECK(length(session_id)=16 AND session_id<>zeroblob(16)),
  label TEXT NOT NULL CHECK(length(CAST(label AS BLOB)) BETWEEN 1 AND 512),
  membership_version INTEGER NOT NULL DEFAULT 0 CHECK(membership_version>=0),
  frozen_at INTEGER,
  PRIMARY KEY(group_id),
  FOREIGN KEY(session_id) REFERENCES lab_sessions,
  UNIQUE(session_id,group_id)
) STRICT;

CREATE TABLE session_group_members (
  member_id BLOB NOT NULL CHECK(length(member_id)=16 AND member_id<>zeroblob(16)),
  group_id BLOB NOT NULL CHECK(length(group_id)=16 AND group_id<>zeroblob(16)),
  enrollment_id BLOB CHECK(length(enrollment_id)=16 AND enrollment_id<>zeroblob(16)),
  student_id BLOB CHECK(length(student_id)=16 AND student_id<>zeroblob(16)),
  participant_snapshot TEXT NOT NULL CHECK(json_valid(participant_snapshot)=1),
  role TEXT NOT NULL CHECK(length(CAST(role AS BLOB)) BETWEEN 1 AND 512),
  ordinal INTEGER NOT NULL CHECK(ordinal>=0),
  PRIMARY KEY(member_id),
  FOREIGN KEY(group_id) REFERENCES session_groups,
  UNIQUE(group_id,member_id),
  UNIQUE(group_id,ordinal),
  CHECK(enrollment_id IS NULL AND student_id IS NULL)
) STRICT;

CREATE TABLE session_assignments (
  assignment_id BLOB NOT NULL CHECK(length(assignment_id)=16 AND assignment_id<>zeroblob(16)),
  group_id BLOB NOT NULL CHECK(length(group_id)=16 AND group_id<>zeroblob(16)),
  content_reference_id BLOB NOT NULL CHECK(length(content_reference_id)=16 AND content_reference_id<>zeroblob(16)),
  policy_id BLOB NOT NULL CHECK(length(policy_id)=16 AND policy_id<>zeroblob(16)),
  policy_version INTEGER NOT NULL CHECK(policy_version>=0),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  lock_version INTEGER NOT NULL DEFAULT 0 CHECK(lock_version>=0),
  PRIMARY KEY(assignment_id),
  FOREIGN KEY(group_id) REFERENCES session_groups,
  FOREIGN KEY(content_reference_id) REFERENCES content_references,
  FOREIGN KEY(policy_id,policy_version) REFERENCES policy_versions,
  UNIQUE(group_id,assignment_id)
) STRICT;

CREATE TABLE attempt_grants (
  grant_id BLOB NOT NULL CHECK(length(grant_id)=16 AND grant_id<>zeroblob(16)),
  assignment_id BLOB NOT NULL CHECK(length(assignment_id)=16 AND assignment_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  authorized_owner BLOB NOT NULL CHECK(length(authorized_owner)=16 AND authorized_owner<>zeroblob(16)),
  policy_id BLOB NOT NULL CHECK(length(policy_id)=16 AND policy_id<>zeroblob(16)),
  policy_version INTEGER NOT NULL CHECK(policy_version>=0),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  issued_at INTEGER NOT NULL,
  PRIMARY KEY(grant_id),
  FOREIGN KEY(assignment_id) REFERENCES session_assignments,
  FOREIGN KEY(authorized_owner) REFERENCES workstations,
  FOREIGN KEY(policy_id,policy_version) REFERENCES policy_versions,
  UNIQUE(attempt_id),
  UNIQUE(assignment_id,attempt_id,grant_id),
  CHECK(status IN ('issued','consumed','revoked'))
) STRICT;

CREATE TABLE experiment_attempts (
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  assignment_id BLOB NOT NULL CHECK(length(assignment_id)=16 AND assignment_id<>zeroblob(16)),
  grant_id BLOB NOT NULL CHECK(length(grant_id)=16 AND grant_id<>zeroblob(16)),
  display_number INTEGER CHECK(display_number>=0),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  lock_version INTEGER NOT NULL DEFAULT 0 CHECK(lock_version>=0),
  created_at INTEGER NOT NULL,
  started_at INTEGER,
  completed_at INTEGER,
  PRIMARY KEY(attempt_id),
  FOREIGN KEY(assignment_id,attempt_id,grant_id) REFERENCES attempt_grants(assignment_id,attempt_id,grant_id),
  UNIQUE(grant_id),
  UNIQUE(assignment_id,attempt_id),
  CHECK(status IN ('created','in_progress','paused','completed','abandoned'))
) STRICT;

CREATE TABLE run_execution_manifests (
  manifest_id BLOB NOT NULL CHECK(length(manifest_id)=16 AND manifest_id<>zeroblob(16)),
  content_reference_id BLOB NOT NULL CHECK(length(content_reference_id)=16 AND content_reference_id<>zeroblob(16)),
  resolved_dependency_digest BLOB NOT NULL CHECK(length(resolved_dependency_digest)=32),
  runtime_version TEXT NOT NULL CHECK(length(CAST(runtime_version AS BLOB)) BETWEEN 1 AND 512),
  schema_version INTEGER NOT NULL CHECK(schema_version>=0),
  payload_digest BLOB NOT NULL CHECK(length(payload_digest)=32),
  immutable_payload BLOB NOT NULL,
  PRIMARY KEY(manifest_id),
  FOREIGN KEY(content_reference_id) REFERENCES content_references
) STRICT;

CREATE TABLE simulation_runs (
  run_id BLOB NOT NULL CHECK(length(run_id)=16 AND run_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  execution_manifest_id BLOB NOT NULL CHECK(length(execution_manifest_id)=16 AND execution_manifest_id<>zeroblob(16)),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  created_at INTEGER NOT NULL,
  ended_at INTEGER,
  recovery_origin_ref TEXT CHECK(json_valid(recovery_origin_ref)=1),
  PRIMARY KEY(run_id),
  FOREIGN KEY(attempt_id) REFERENCES experiment_attempts,
  FOREIGN KEY(execution_manifest_id) REFERENCES run_execution_manifests(manifest_id),
  UNIQUE(attempt_id,run_id),
  UNIQUE(execution_manifest_id),
  CHECK(status IN ('initialized','running','paused','completed','stopped','failed'))
) STRICT;

CREATE TABLE execution_epochs (
  epoch_id BLOB NOT NULL CHECK(length(epoch_id)=16 AND epoch_id<>zeroblob(16)),
  run_id BLOB NOT NULL CHECK(length(run_id)=16 AND run_id<>zeroblob(16)),
  origin_epoch_id BLOB CHECK(length(origin_epoch_id)=16 AND origin_epoch_id<>zeroblob(16)),
  origin_revision INTEGER CHECK(origin_revision>=0),
  origin_checkpoint_digest BLOB CHECK(length(origin_checkpoint_digest)=32),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  created_at INTEGER NOT NULL,
  retired_at INTEGER,
  PRIMARY KEY(epoch_id),
  FOREIGN KEY(run_id) REFERENCES simulation_runs,
  UNIQUE(run_id,epoch_id),
  FOREIGN KEY(run_id,origin_epoch_id) REFERENCES execution_epochs(run_id,epoch_id),
  CHECK((origin_epoch_id IS NULL AND origin_revision IS NULL AND origin_checkpoint_digest IS NULL) OR (origin_epoch_id IS NOT NULL AND origin_revision IS NOT NULL AND origin_checkpoint_digest IS NOT NULL)),
  CHECK(origin_epoch_id IS NULL OR origin_epoch_id<>epoch_id),
  CHECK(status IN ('active','retired'))
) STRICT;

CREATE TABLE state_checkpoints (
  run_id BLOB NOT NULL CHECK(length(run_id)=16 AND run_id<>zeroblob(16)),
  epoch_id BLOB NOT NULL CHECK(length(epoch_id)=16 AND epoch_id<>zeroblob(16)),
  revision_number INTEGER NOT NULL CHECK(revision_number>=0),
  schema_version INTEGER NOT NULL CHECK(schema_version>=0),
  codec TEXT NOT NULL CHECK(length(CAST(codec AS BLOB)) BETWEEN 1 AND 512),
  simulation_time REAL NOT NULL CHECK(abs(simulation_time)<=1.7976931348623157e308),
  payload BLOB NOT NULL,
  payload_digest BLOB NOT NULL CHECK(length(payload_digest)=32),
  byte_size INTEGER NOT NULL CHECK(byte_size>=0),
  created_at INTEGER NOT NULL,
  PRIMARY KEY(run_id,epoch_id,revision_number),
  FOREIGN KEY(run_id,epoch_id) REFERENCES execution_epochs(run_id,epoch_id),
  CHECK(simulation_time>=0),
  CHECK(byte_size=length(payload))
) STRICT;

CREATE TABLE measurement_evidence (
  evidence_id BLOB NOT NULL CHECK(length(evidence_id)=16 AND evidence_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  run_id BLOB NOT NULL CHECK(length(run_id)=16 AND run_id<>zeroblob(16)),
  epoch_id BLOB NOT NULL CHECK(length(epoch_id)=16 AND epoch_id<>zeroblob(16)),
  revision_number INTEGER NOT NULL CHECK(revision_number>=0),
  instrument_entity_id TEXT NOT NULL CHECK(length(CAST(instrument_entity_id AS BLOB)) BETWEEN 1 AND 512),
  component_slot TEXT NOT NULL CHECK(length(CAST(component_slot AS BLOB)) BETWEEN 1 AND 512),
  measurement_channel_id TEXT NOT NULL CHECK(length(CAST(measurement_channel_id AS BLOB)) BETWEEN 1 AND 512),
  reading_sequence INTEGER NOT NULL CHECK(reading_sequence>=0),
  capture_command_id BLOB NOT NULL CHECK(length(capture_command_id)=16 AND capture_command_id<>zeroblob(16)),
  quantity_code TEXT NOT NULL CHECK(length(CAST(quantity_code AS BLOB)) BETWEEN 1 AND 512),
  unit_code TEXT NOT NULL CHECK(length(CAST(unit_code AS BLOB)) BETWEEN 1 AND 512),
  model_value REAL CHECK(abs(model_value)<=1.7976931348623157e308),
  displayed_value REAL CHECK(abs(displayed_value)<=1.7976931348623157e308),
  displayed_text TEXT NOT NULL CHECK(length(CAST(displayed_text AS BLOB)) BETWEEN 1 AND 512),
  reading_status TEXT NOT NULL CHECK(length(CAST(reading_status AS BLOB)) BETWEEN 1 AND 512),
  context_schema_version INTEGER NOT NULL CHECK(context_schema_version>=0),
  instrument_context TEXT NOT NULL CHECK(json_valid(instrument_context)=1),
  simulation_time REAL NOT NULL CHECK(abs(simulation_time)<=1.7976931348623157e308),
  captured_at INTEGER NOT NULL,
  PRIMARY KEY(evidence_id),
  UNIQUE(attempt_id,evidence_id),
  UNIQUE(run_id,epoch_id,capture_command_id),
  FOREIGN KEY(attempt_id,run_id) REFERENCES simulation_runs(attempt_id,run_id),
  FOREIGN KEY(run_id,epoch_id) REFERENCES execution_epochs(run_id,epoch_id),
  CHECK(simulation_time>=0)
) STRICT;

CREATE TABLE student_observations (
  observation_id BLOB NOT NULL CHECK(length(observation_id)=16 AND observation_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  evidence_id BLOB CHECK(length(evidence_id)=16 AND evidence_id<>zeroblob(16)),
  prompt_ref TEXT CHECK(length(CAST(prompt_ref AS BLOB)) BETWEEN 1 AND 512),
  value_type TEXT NOT NULL CHECK(length(CAST(value_type AS BLOB)) BETWEEN 1 AND 512),
  typed_value TEXT CHECK(json_valid(typed_value)=1),
  unit_code TEXT CHECK(length(CAST(unit_code AS BLOB)) BETWEEN 1 AND 512),
  text TEXT CHECK(length(CAST(text AS BLOB))<=32768),
  recorded_at INTEGER NOT NULL,
  lock_version INTEGER NOT NULL DEFAULT 0 CHECK(lock_version>=0),
  PRIMARY KEY(observation_id),
  FOREIGN KEY(attempt_id) REFERENCES experiment_attempts,
  FOREIGN KEY(attempt_id,evidence_id) REFERENCES measurement_evidence(attempt_id,evidence_id)
) STRICT;

CREATE TABLE reports (
  report_id BLOB NOT NULL CHECK(length(report_id)=16 AND report_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  PRIMARY KEY(report_id),
  FOREIGN KEY(attempt_id) REFERENCES experiment_attempts,
  UNIQUE(attempt_id),
  UNIQUE(attempt_id,report_id)
) STRICT;

CREATE TABLE report_revisions (
  report_revision_id BLOB NOT NULL CHECK(length(report_revision_id)=16 AND report_revision_id<>zeroblob(16)),
  report_id BLOB NOT NULL CHECK(length(report_id)=16 AND report_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  revision_number INTEGER NOT NULL CHECK(revision_number>=0),
  status TEXT NOT NULL CHECK(length(CAST(status AS BLOB)) BETWEEN 1 AND 512),
  lock_version INTEGER NOT NULL DEFAULT 0 CHECK(lock_version>=0),
  schema_version INTEGER NOT NULL CHECK(schema_version>=0),
  body TEXT NOT NULL CHECK(json_valid(body)=1),
  body_digest BLOB CHECK(length(body_digest)=32),
  frozen_at INTEGER,
  PRIMARY KEY(report_revision_id),
  FOREIGN KEY(attempt_id,report_id) REFERENCES reports(attempt_id,report_id),
  UNIQUE(report_id,revision_number),
  UNIQUE(attempt_id,report_revision_id),
  CHECK((status='draft' AND body_digest IS NULL AND frozen_at IS NULL) OR (status='frozen' AND body_digest IS NOT NULL AND frozen_at IS NOT NULL))
) STRICT;

CREATE TABLE report_evidence (
  report_revision_id BLOB NOT NULL CHECK(length(report_revision_id)=16 AND report_revision_id<>zeroblob(16)),
  attempt_id BLOB NOT NULL CHECK(length(attempt_id)=16 AND attempt_id<>zeroblob(16)),
  evidence_id BLOB NOT NULL CHECK(length(evidence_id)=16 AND evidence_id<>zeroblob(16)),
  purpose TEXT NOT NULL CHECK(length(CAST(purpose AS BLOB)) BETWEEN 1 AND 512),
  ordinal INTEGER NOT NULL CHECK(ordinal>=0),
  PRIMARY KEY(report_revision_id,evidence_id,purpose),
  FOREIGN KEY(attempt_id,report_revision_id) REFERENCES report_revisions(attempt_id,report_revision_id),
  FOREIGN KEY(attempt_id,evidence_id) REFERENCES measurement_evidence(attempt_id,evidence_id),
  UNIQUE(report_revision_id,ordinal)
) STRICT;

CREATE UNIQUE INDEX ux_active_run ON simulation_runs(attempt_id) WHERE status IN ('initialized','running','paused');

CREATE UNIQUE INDEX ux_active_epoch ON execution_epochs(run_id) WHERE status='active';

CREATE UNIQUE INDEX ux_report_draft ON report_revisions(report_id) WHERE status='draft';

CREATE INDEX ix_evidence_attempt_time ON measurement_evidence(attempt_id,captured_at,evidence_id);

CREATE INDEX ix_runs_attempt ON simulation_runs(attempt_id);

CREATE INDEX ix_epochs_run ON execution_epochs(run_id);

CREATE INDEX ix_report_evidence_evidence ON report_evidence(attempt_id,evidence_id);

CREATE TRIGGER protect_policy_versions_update BEFORE UPDATE ON policy_versions BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_policy_versions_delete BEFORE DELETE ON policy_versions BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_content_references_update BEFORE UPDATE ON content_references BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_content_references_delete BEFORE DELETE ON content_references BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_run_execution_manifests_update BEFORE UPDATE ON run_execution_manifests BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_run_execution_manifests_delete BEFORE DELETE ON run_execution_manifests BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_measurement_evidence_update BEFORE UPDATE ON measurement_evidence BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER protect_measurement_evidence_delete BEFORE DELETE ON measurement_evidence BEGIN SELECT RAISE(ABORT,'immutable record'); END;

CREATE TRIGGER report_frozen_update BEFORE UPDATE ON report_revisions WHEN OLD.status='frozen' BEGIN SELECT RAISE(ABORT,'frozen report'); END;

CREATE TRIGGER report_frozen_delete BEFORE DELETE ON report_revisions WHEN OLD.status='frozen' BEGIN SELECT RAISE(ABORT,'frozen report'); END;

CREATE TRIGGER report_insert_draft BEFORE INSERT ON report_revisions WHEN NEW.status<>'draft' BEGIN SELECT RAISE(ABORT,'create draft first'); END;

CREATE TRIGGER report_evidence_insert BEFORE INSERT ON report_evidence WHEN EXISTS(SELECT 1 FROM report_revisions WHERE report_revision_id=NEW.report_revision_id AND status='frozen') BEGIN SELECT RAISE(ABORT,'frozen evidence set'); END;

CREATE TRIGGER group_member_insert BEFORE INSERT ON session_group_members WHEN EXISTS(SELECT 1 FROM session_groups WHERE group_id=NEW.group_id AND frozen_at IS NOT NULL) BEGIN SELECT RAISE(ABORT,'frozen group'); END;

CREATE TRIGGER report_evidence_update BEFORE UPDATE ON report_evidence WHEN EXISTS(SELECT 1 FROM report_revisions WHERE report_revision_id=OLD.report_revision_id AND status='frozen') OR EXISTS(SELECT 1 FROM report_revisions WHERE report_revision_id=NEW.report_revision_id AND status='frozen') BEGIN SELECT RAISE(ABORT,'frozen evidence set'); END;

CREATE TRIGGER group_member_update BEFORE UPDATE ON session_group_members WHEN EXISTS(SELECT 1 FROM session_groups WHERE group_id=OLD.group_id AND frozen_at IS NOT NULL) OR EXISTS(SELECT 1 FROM session_groups WHERE group_id=NEW.group_id AND frozen_at IS NOT NULL) BEGIN SELECT RAISE(ABORT,'frozen group'); END;

CREATE TRIGGER report_evidence_delete BEFORE DELETE ON report_evidence WHEN EXISTS(SELECT 1 FROM report_revisions WHERE report_revision_id=OLD.report_revision_id AND status='frozen') BEGIN SELECT RAISE(ABORT,'frozen evidence set'); END;

CREATE TRIGGER group_member_delete BEFORE DELETE ON session_group_members WHEN EXISTS(SELECT 1 FROM session_groups WHERE group_id=OLD.group_id AND frozen_at IS NOT NULL) BEGIN SELECT RAISE(ABORT,'frozen group'); END;

CREATE TRIGGER group_no_unfreeze BEFORE UPDATE ON session_groups WHEN OLD.frozen_at IS NOT NULL AND (NEW.frozen_at IS NOT OLD.frozen_at OR NEW.session_id<>OLD.session_id OR NEW.group_id<>OLD.group_id OR NEW.membership_version<>OLD.membership_version) BEGIN SELECT RAISE(ABORT,'frozen group identity'); END;

CREATE TRIGGER grant_requires_frozen_group BEFORE INSERT ON attempt_grants WHEN NOT EXISTS(SELECT 1 FROM session_assignments a JOIN session_groups g ON g.group_id=a.group_id WHERE a.assignment_id=NEW.assignment_id AND g.frozen_at IS NOT NULL) BEGIN SELECT RAISE(ABORT,'group not frozen'); END;

CREATE TRIGGER attempt_grant_check BEFORE INSERT ON experiment_attempts WHEN NOT EXISTS(SELECT 1 FROM attempt_grants g WHERE g.grant_id=NEW.grant_id AND g.status='issued') BEGIN SELECT RAISE(ABORT,'grant not issued'); END;

CREATE TRIGGER attempt_grant_consume AFTER INSERT ON experiment_attempts BEGIN UPDATE attempt_grants SET status='consumed' WHERE grant_id=NEW.grant_id; END;

CREATE TRIGGER run_manifest_scope BEFORE INSERT ON simulation_runs WHEN NOT EXISTS(SELECT 1 FROM experiment_attempts a JOIN session_assignments s ON s.assignment_id=a.assignment_id JOIN run_execution_manifests m ON m.manifest_id=NEW.execution_manifest_id WHERE a.attempt_id=NEW.attempt_id AND s.content_reference_id=m.content_reference_id) BEGIN SELECT RAISE(ABORT,'manifest scope mismatch'); END;

CREATE TRIGGER fixed_attempt_grants BEFORE UPDATE ON attempt_grants WHEN NEW.grant_id IS NOT OLD.grant_id OR NEW.assignment_id IS NOT OLD.assignment_id OR NEW.attempt_id IS NOT OLD.attempt_id OR NEW.authorized_owner IS NOT OLD.authorized_owner OR NEW.policy_id IS NOT OLD.policy_id OR NEW.policy_version IS NOT OLD.policy_version OR NEW.issued_at IS NOT OLD.issued_at BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER fixed_session_assignments BEFORE UPDATE ON session_assignments WHEN NEW.assignment_id IS NOT OLD.assignment_id OR NEW.group_id IS NOT OLD.group_id OR NEW.content_reference_id IS NOT OLD.content_reference_id OR NEW.policy_id IS NOT OLD.policy_id OR NEW.policy_version IS NOT OLD.policy_version BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER fixed_experiment_attempts BEFORE UPDATE ON experiment_attempts WHEN NEW.attempt_id IS NOT OLD.attempt_id OR NEW.assignment_id IS NOT OLD.assignment_id OR NEW.grant_id IS NOT OLD.grant_id OR NEW.created_at IS NOT OLD.created_at BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER fixed_simulation_runs BEFORE UPDATE ON simulation_runs WHEN NEW.run_id IS NOT OLD.run_id OR NEW.attempt_id IS NOT OLD.attempt_id OR NEW.execution_manifest_id IS NOT OLD.execution_manifest_id OR NEW.created_at IS NOT OLD.created_at BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER fixed_execution_epochs BEFORE UPDATE ON execution_epochs WHEN NEW.epoch_id IS NOT OLD.epoch_id OR NEW.run_id IS NOT OLD.run_id OR NEW.origin_epoch_id IS NOT OLD.origin_epoch_id OR NEW.origin_revision IS NOT OLD.origin_revision OR NEW.origin_checkpoint_digest IS NOT OLD.origin_checkpoint_digest OR NEW.created_at IS NOT OLD.created_at BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER fixed_reports BEFORE UPDATE ON reports WHEN NEW.report_id IS NOT OLD.report_id OR NEW.attempt_id IS NOT OLD.attempt_id BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER fixed_report_revisions BEFORE UPDATE ON report_revisions WHEN NEW.report_revision_id IS NOT OLD.report_revision_id OR NEW.report_id IS NOT OLD.report_id OR NEW.attempt_id IS NOT OLD.attempt_id OR NEW.revision_number IS NOT OLD.revision_number OR NEW.schema_version IS NOT OLD.schema_version BEGIN SELECT RAISE(ABORT,'immutable identity'); END;

CREATE TRIGGER grant_transition BEFORE UPDATE ON attempt_grants WHEN NOT (NEW.status=OLD.status OR (OLD.status='issued' AND NEW.status IN ('consumed','revoked'))) BEGIN SELECT RAISE(ABORT,'invalid grant transition'); END;

CREATE TRIGGER epoch_transition BEFORE UPDATE ON execution_epochs WHEN NOT (NEW.status=OLD.status OR (OLD.status='active' AND NEW.status='retired')) BEGIN SELECT RAISE(ABORT,'invalid epoch transition'); END;

COMMIT;
