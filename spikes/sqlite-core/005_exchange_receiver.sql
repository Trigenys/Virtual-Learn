-- Receiver ledger: references grants/assignments, never remote attempts or runs.
BEGIN;
CREATE TABLE received_submissions (
 received_id BLOB NOT NULL PRIMARY KEY CHECK(length(received_id)=16 AND received_id<>zeroblob(16)),
 recipient_scope_id BLOB NOT NULL,
 submission_id BLOB NOT NULL CHECK(length(submission_id)=16 AND submission_id<>zeroblob(16)),
 grant_id BLOB NOT NULL, assignment_id BLOB NOT NULL, remote_attempt_id BLOB NOT NULL,
 digest BLOB NOT NULL CHECK(length(digest)=32), schema_version INTEGER NOT NULL CHECK(schema_version IN (1,2)),
 received_at INTEGER NOT NULL, admission_status TEXT NOT NULL CHECK(admission_status IN ('pending_review','admitted','rejected')),
 FOREIGN KEY(grant_id,assignment_id,remote_attempt_id,recipient_scope_id) REFERENCES submission_grants(grant_id,assignment_id,authorized_attempt_id,recipient_scope_id),
 UNIQUE(recipient_scope_id,submission_id), UNIQUE(recipient_scope_id,grant_id), UNIQUE(assignment_id,received_id), UNIQUE(received_id,recipient_scope_id,digest)
) STRICT;
CREATE TABLE received_bundles (
 received_id BLOB NOT NULL PRIMARY KEY REFERENCES received_submissions(received_id),
 exact_payload BLOB NOT NULL, byte_size INTEGER NOT NULL CHECK(byte_size BETWEEN 1 AND 8388608 AND length(exact_payload)=byte_size)
) STRICT;
CREATE TABLE acceptance_receipts (
 receipt_id BLOB NOT NULL PRIMARY KEY CHECK(length(receipt_id)=16 AND receipt_id<>zeroblob(16)),
 received_id BLOB NOT NULL UNIQUE REFERENCES received_bundles(received_id),
 recipient_scope BLOB NOT NULL, digest BLOB NOT NULL CHECK(length(digest)=32), committed_at INTEGER NOT NULL,
 signed_receipt BLOB NOT NULL CHECK(length(signed_receipt) BETWEEN 1 AND 65536),
 FOREIGN KEY(received_id,recipient_scope,digest) REFERENCES received_submissions(received_id,recipient_scope_id,digest)
) STRICT;
CREATE TABLE inbox_messages (
 receiver_scope BLOB NOT NULL REFERENCES recipient_scopes(recipient_scope_id),
 sender_scope BLOB NOT NULL REFERENCES workstations(workstation_id),
 message_id BLOB NOT NULL CHECK(length(message_id)=16 AND message_id<>zeroblob(16)),
 stream_id BLOB NOT NULL CHECK(length(stream_id)=16 AND stream_id<>zeroblob(16)), seq INTEGER NOT NULL CHECK(seq>=0),
 digest BLOB NOT NULL CHECK(length(digest)=32), received_at INTEGER NOT NULL,
 outcome TEXT NOT NULL CHECK(outcome='accepted'), outcome_ref BLOB NOT NULL REFERENCES acceptance_receipts(received_id),
 PRIMARY KEY(receiver_scope,sender_scope,message_id), UNIQUE(receiver_scope,sender_scope,stream_id,seq),
 FOREIGN KEY(outcome_ref,receiver_scope,digest) REFERENCES received_submissions(received_id,recipient_scope_id,digest)
) STRICT;
CREATE INDEX ix_received_review ON received_submissions(recipient_scope_id,received_at,received_id) WHERE admission_status='pending_review';
CREATE VIEW vw_received_pending_review AS SELECT received_id,recipient_scope_id,assignment_id,submission_id,received_at FROM received_submissions WHERE admission_status='pending_review';
CREATE TRIGGER receiver_grant_guard BEFORE INSERT ON received_submissions
WHEN NEW.admission_status<>'pending_review' OR NOT EXISTS(SELECT 1 FROM submission_grants g JOIN recipient_scopes r ON r.recipient_scope_id=g.recipient_scope_id WHERE g.grant_id=NEW.grant_id AND g.status='issued' AND r.status='active')
BEGIN SELECT RAISE(ABORT,'received slot not authorized'); END;
CREATE TRIGGER receiver_consume_grant AFTER INSERT ON received_submissions BEGIN UPDATE submission_grants SET status='consumed' WHERE grant_id=NEW.grant_id; END;
CREATE TRIGGER receiver_identity BEFORE UPDATE ON received_submissions
WHEN NEW.received_id IS NOT OLD.received_id OR NEW.recipient_scope_id IS NOT OLD.recipient_scope_id OR NEW.submission_id IS NOT OLD.submission_id OR NEW.grant_id IS NOT OLD.grant_id OR NEW.assignment_id IS NOT OLD.assignment_id OR NEW.remote_attempt_id IS NOT OLD.remote_attempt_id OR NEW.digest IS NOT OLD.digest OR NEW.schema_version IS NOT OLD.schema_version OR NEW.received_at IS NOT OLD.received_at
 OR NOT(NEW.admission_status=OLD.admission_status OR (OLD.admission_status='pending_review' AND NEW.admission_status IN ('admitted','rejected')))
BEGIN SELECT RAISE(ABORT,'immutable received record or invalid admission'); END;
CREATE TRIGGER inbox_scope_guard BEFORE INSERT ON inbox_messages
WHEN NOT EXISTS(SELECT 1 FROM received_submissions s JOIN attempt_grants a ON a.attempt_id=s.remote_attempt_id WHERE s.received_id=NEW.outcome_ref AND a.authorized_owner=NEW.sender_scope)
BEGIN SELECT RAISE(ABORT,'inbox sender scope mismatch'); END;
CREATE TRIGGER receiver_bundle_immutable BEFORE UPDATE ON received_bundles BEGIN SELECT RAISE(ABORT,'immutable received bundle'); END;
CREATE TRIGGER receiver_receipt_immutable BEFORE UPDATE ON acceptance_receipts BEGIN SELECT RAISE(ABORT,'immutable acceptance receipt'); END;
CREATE TRIGGER receiver_inbox_immutable BEFORE UPDATE ON inbox_messages BEGIN SELECT RAISE(ABORT,'immutable inbox'); END;
CREATE TRIGGER receiver_no_received_delete BEFORE DELETE ON received_submissions BEGIN SELECT RAISE(ABORT,'retain received ledger'); END;
CREATE TRIGGER receiver_no_bundle_delete BEFORE DELETE ON received_bundles BEGIN SELECT RAISE(ABORT,'retain received bundle'); END;
CREATE TRIGGER receiver_no_receipt_delete BEFORE DELETE ON acceptance_receipts BEGIN SELECT RAISE(ABORT,'retain acceptance receipt'); END;
CREATE TRIGGER receiver_no_inbox_delete BEFORE DELETE ON inbox_messages BEGIN SELECT RAISE(ABORT,'retain inbox ledger'); END;
COMMIT;
