-- Experimental source ledger. Atomic writes are owned by the use case.
BEGIN;
CREATE TABLE submissions (
 submission_id BLOB NOT NULL PRIMARY KEY CHECK(length(submission_id)=16 AND submission_id<>zeroblob(16)),
 grant_id BLOB NOT NULL, recipient_scope_id BLOB NOT NULL, assignment_id BLOB NOT NULL,
 attempt_id BLOB NOT NULL, report_revision_id BLOB NOT NULL,
 bundle_digest BLOB NOT NULL CHECK(length(bundle_digest)=32), created_at INTEGER NOT NULL,
 delivery_status TEXT NOT NULL CHECK(delivery_status IN ('pending_delivery','received')),
 FOREIGN KEY(grant_id,assignment_id,attempt_id,recipient_scope_id) REFERENCES submission_grants(grant_id,assignment_id,authorized_attempt_id,recipient_scope_id),
 FOREIGN KEY(assignment_id,attempt_id) REFERENCES experiment_attempts(assignment_id,attempt_id),
 FOREIGN KEY(attempt_id,report_revision_id) REFERENCES report_revisions(attempt_id,report_revision_id),
 UNIQUE(recipient_scope_id,grant_id), UNIQUE(submission_id,recipient_scope_id,bundle_digest)
) STRICT;
CREATE TABLE submission_bundles (
 submission_id BLOB NOT NULL PRIMARY KEY REFERENCES submissions(submission_id),
 schema_version INTEGER NOT NULL CHECK(schema_version IN (1,2)),
 byte_size INTEGER NOT NULL CHECK(byte_size BETWEEN 1 AND 8388608),
 exact_payload BLOB NOT NULL CHECK(length(exact_payload)=byte_size)
) STRICT;
CREATE TABLE outbox_messages (
 message_id BLOB NOT NULL PRIMARY KEY CHECK(length(message_id)=16 AND message_id<>zeroblob(16)),
 sender_scope BLOB NOT NULL REFERENCES workstations(workstation_id),
 recipient_scope BLOB NOT NULL REFERENCES recipient_scopes(recipient_scope_id),
 stream_id BLOB NOT NULL CHECK(length(stream_id)=16 AND stream_id<>zeroblob(16)),
 seq INTEGER NOT NULL CHECK(seq>=0),
 message_type TEXT NOT NULL CHECK(message_type='submission'),
 submission_id BLOB NOT NULL UNIQUE REFERENCES submission_bundles(submission_id),
 state TEXT NOT NULL CHECK(state IN ('pending','in_flight','blocked','confirmed')),
 next_attempt_at INTEGER, attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count>=0), created_at INTEGER NOT NULL,
 CHECK(state<>'pending' OR next_attempt_at IS NOT NULL), UNIQUE(sender_scope,stream_id,seq)
) STRICT;
CREATE INDEX ix_outbox_due ON outbox_messages(next_attempt_at,message_id) WHERE state='pending';
CREATE VIEW vw_pending_submissions AS SELECT o.message_id,o.submission_id,o.recipient_scope,o.next_attempt_at,o.attempt_count,o.state
 FROM outbox_messages o WHERE o.state IN ('pending','in_flight','blocked');
CREATE TABLE delivery_receipts (
 receipt_id BLOB NOT NULL PRIMARY KEY CHECK(length(receipt_id)=16 AND receipt_id<>zeroblob(16)),
 submission_id BLOB NOT NULL UNIQUE, recipient_scope BLOB NOT NULL,
 digest BLOB NOT NULL CHECK(length(digest)=32), accepted_at INTEGER NOT NULL,
 authenticated_receipt BLOB NOT NULL CHECK(length(authenticated_receipt) BETWEEN 1 AND 65536),
 FOREIGN KEY(submission_id,recipient_scope,digest) REFERENCES submissions(submission_id,recipient_scope_id,bundle_digest)
) STRICT;
CREATE TRIGGER source_submission_guard BEFORE INSERT ON submissions
WHEN NEW.delivery_status<>'pending_delivery' OR NOT EXISTS(SELECT 1 FROM report_revisions WHERE report_revision_id=NEW.report_revision_id AND attempt_id=NEW.attempt_id AND status='frozen')
 OR NOT EXISTS(SELECT 1 FROM submission_grants g JOIN recipient_scopes r ON r.recipient_scope_id=g.recipient_scope_id WHERE g.grant_id=NEW.grant_id AND g.status='issued' AND r.status='active')
BEGIN SELECT RAISE(ABORT,'submission requires frozen revision and issued grant'); END;
CREATE TRIGGER source_consume_grant AFTER INSERT ON submissions
BEGIN UPDATE submission_grants SET status='consumed' WHERE grant_id=NEW.grant_id; END;
CREATE TRIGGER source_submission_identity BEFORE UPDATE ON submissions
WHEN NEW.submission_id IS NOT OLD.submission_id OR NEW.grant_id IS NOT OLD.grant_id OR NEW.recipient_scope_id IS NOT OLD.recipient_scope_id
 OR NEW.assignment_id IS NOT OLD.assignment_id OR NEW.attempt_id IS NOT OLD.attempt_id OR NEW.report_revision_id IS NOT OLD.report_revision_id
 OR NEW.bundle_digest IS NOT OLD.bundle_digest OR NEW.created_at IS NOT OLD.created_at
 OR NOT (NEW.delivery_status=OLD.delivery_status OR (OLD.delivery_status='pending_delivery' AND NEW.delivery_status='received' AND EXISTS(SELECT 1 FROM delivery_receipts WHERE submission_id=NEW.submission_id)))
BEGIN SELECT RAISE(ABORT,'immutable submission or missing receipt'); END;
CREATE TRIGGER source_outbox_scope BEFORE INSERT ON outbox_messages
WHEN NEW.state<>'pending' OR NOT EXISTS(SELECT 1 FROM submissions s JOIN attempt_grants a ON a.attempt_id=s.attempt_id WHERE s.submission_id=NEW.submission_id AND s.recipient_scope_id=NEW.recipient_scope AND a.authorized_owner=NEW.sender_scope)
BEGIN SELECT RAISE(ABORT,'outbox scope mismatch'); END;
CREATE TRIGGER source_outbox_identity BEFORE UPDATE ON outbox_messages
WHEN NEW.message_id IS NOT OLD.message_id OR NEW.sender_scope IS NOT OLD.sender_scope OR NEW.recipient_scope IS NOT OLD.recipient_scope OR NEW.stream_id IS NOT OLD.stream_id OR NEW.seq IS NOT OLD.seq OR NEW.message_type IS NOT OLD.message_type OR NEW.submission_id IS NOT OLD.submission_id OR NEW.created_at IS NOT OLD.created_at
 OR NEW.attempt_count<OLD.attempt_count OR (OLD.state='confirmed' AND NEW.state<>'confirmed')
 OR (NEW.state='confirmed' AND NOT EXISTS(SELECT 1 FROM delivery_receipts WHERE submission_id=NEW.submission_id))
BEGIN SELECT RAISE(ABORT,'immutable envelope or invalid confirmation'); END;
CREATE TRIGGER source_bundle_immutable BEFORE UPDATE ON submission_bundles BEGIN SELECT RAISE(ABORT,'immutable bundle'); END;
CREATE TRIGGER source_receipt_immutable BEFORE UPDATE ON delivery_receipts BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
CREATE TRIGGER source_no_submission_delete BEFORE DELETE ON submissions BEGIN SELECT RAISE(ABORT,'retain submission'); END;
CREATE TRIGGER source_no_bundle_delete BEFORE DELETE ON submission_bundles BEGIN SELECT RAISE(ABORT,'retain bundle'); END;
CREATE TRIGGER source_no_outbox_delete BEFORE DELETE ON outbox_messages BEGIN SELECT RAISE(ABORT,'retain outbox'); END;
CREATE TRIGGER source_no_receipt_delete BEFORE DELETE ON delivery_receipts BEGIN SELECT RAISE(ABORT,'retain receipt'); END;
COMMIT;
