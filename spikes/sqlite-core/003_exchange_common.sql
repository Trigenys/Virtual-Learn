-- Experimental shared grant/scope module; install after 001, on either ledger.
BEGIN;
CREATE UNIQUE INDEX ux_attempt_grant_scope ON attempt_grants(assignment_id,attempt_id);
CREATE TABLE recipient_scopes (
 recipient_scope_id BLOB NOT NULL PRIMARY KEY CHECK(length(recipient_scope_id)=16 AND recipient_scope_id<>zeroblob(16)),
 session_id BLOB NOT NULL REFERENCES lab_sessions(session_id),
 kind TEXT NOT NULL CHECK(kind IN ('coordinator','local')),
 status TEXT NOT NULL CHECK(status IN ('active','retired'))
) STRICT;
CREATE TABLE submission_grants (
 grant_id BLOB NOT NULL PRIMARY KEY CHECK(length(grant_id)=16 AND grant_id<>zeroblob(16)),
 assignment_id BLOB NOT NULL,
 authorized_attempt_id BLOB NOT NULL,
 recipient_scope_id BLOB NOT NULL REFERENCES recipient_scopes(recipient_scope_id),
 policy_id BLOB NOT NULL,
 policy_version INTEGER NOT NULL,
 supersedes_submission_id BLOB CHECK(length(supersedes_submission_id)=16 AND supersedes_submission_id<>zeroblob(16)),
 status TEXT NOT NULL CHECK(status IN ('issued','consumed','revoked')),
 issued_at INTEGER NOT NULL,
 FOREIGN KEY(assignment_id,authorized_attempt_id) REFERENCES attempt_grants(assignment_id,attempt_id),
 FOREIGN KEY(policy_id,policy_version) REFERENCES policy_versions(policy_id,version),
 UNIQUE(grant_id,assignment_id,authorized_attempt_id,recipient_scope_id)
) STRICT;
CREATE TRIGGER exchange_grant_scope BEFORE INSERT ON submission_grants
WHEN NEW.status<>'issued' OR NOT EXISTS(
 SELECT 1 FROM session_assignments a JOIN session_groups g ON g.group_id=a.group_id
 JOIN recipient_scopes r ON r.session_id=g.session_id
 WHERE a.assignment_id=NEW.assignment_id AND r.recipient_scope_id=NEW.recipient_scope_id
 AND r.status='active' AND a.policy_id=NEW.policy_id AND a.policy_version=NEW.policy_version
 AND g.frozen_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT,'invalid submission grant scope'); END;
CREATE TRIGGER exchange_grant_transition BEFORE UPDATE ON submission_grants
WHEN NEW.grant_id IS NOT OLD.grant_id OR NEW.assignment_id IS NOT OLD.assignment_id
 OR NEW.authorized_attempt_id IS NOT OLD.authorized_attempt_id OR NEW.recipient_scope_id IS NOT OLD.recipient_scope_id
 OR NEW.policy_id IS NOT OLD.policy_id OR NEW.policy_version IS NOT OLD.policy_version
 OR NEW.supersedes_submission_id IS NOT OLD.supersedes_submission_id OR NEW.issued_at IS NOT OLD.issued_at
 OR NOT (NEW.status=OLD.status OR (OLD.status='issued' AND NEW.status IN ('consumed','revoked')))
BEGIN SELECT RAISE(ABORT,'immutable grant or invalid transition'); END;
CREATE TRIGGER exchange_grant_no_delete BEFORE DELETE ON submission_grants
BEGIN SELECT RAISE(ABORT,'retain grant ledger'); END;
CREATE TRIGGER recipient_scope_identity BEFORE UPDATE ON recipient_scopes
WHEN NEW.recipient_scope_id IS NOT OLD.recipient_scope_id OR NEW.session_id IS NOT OLD.session_id OR NEW.kind IS NOT OLD.kind
 OR NOT (NEW.status=OLD.status OR (OLD.status='active' AND NEW.status='retired'))
BEGIN SELECT RAISE(ABORT,'immutable recipient scope'); END;
COMMIT;
