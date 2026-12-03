-- Receiver T with 008; projection of verified portable v2 bytes, not scientific truth.
BEGIN;
CREATE TABLE received_evidence (
 received_id BLOB NOT NULL REFERENCES received_submissions(received_id), evidence_id BLOB NOT NULL CHECK(length(evidence_id)=16 AND evidence_id<>zeroblob(16)),
 quantity_code TEXT NOT NULL, unit_code TEXT NOT NULL, displayed_text TEXT NOT NULL, reading_status TEXT NOT NULL,
 ordinal INTEGER NOT NULL CHECK(ordinal>=0), proof_json TEXT NOT NULL CHECK(json_valid(proof_json)=1 AND length(CAST(proof_json AS BLOB))<=65536),
 PRIMARY KEY(received_id,evidence_id), UNIQUE(received_id,ordinal)
) STRICT;
CREATE TRIGGER received_evidence_insert_guard BEFORE INSERT ON received_evidence
WHEN NOT EXISTS(SELECT 1 FROM received_submissions r WHERE r.received_id=NEW.received_id AND r.schema_version=2 AND r.admission_status='pending_review')
BEGIN SELECT RAISE(ABORT,'verified v2 projection required'); END;
CREATE TRIGGER received_evidence_no_update BEFORE UPDATE ON received_evidence BEGIN SELECT RAISE(ABORT,'immutable evidence projection'); END;
CREATE TRIGGER received_evidence_no_delete BEFORE DELETE ON received_evidence BEGIN SELECT RAISE(ABORT,'retain evidence projection'); END;
CREATE TRIGGER admission_v2_evidence_count BEFORE INSERT ON admission_decisions
WHEN NEW.decision='admitted' AND EXISTS(SELECT 1 FROM received_submissions r JOIN received_bundles b USING(received_id)
 WHERE r.received_id=NEW.received_id AND r.schema_version=2 AND (json_array_length(CAST(b.exact_payload AS TEXT),'$.evidence') IS NULL OR json_array_length(CAST(b.exact_payload AS TEXT),'$.evidence')<>(SELECT count(*) FROM received_evidence WHERE received_id=NEW.received_id)))
BEGIN SELECT RAISE(ABORT,'incomplete evidence projection'); END;
ALTER TABLE evaluation_items ADD COLUMN evidence_id BLOB CHECK(length(evidence_id)=16 AND evidence_id<>zeroblob(16));
CREATE TRIGGER evaluation_evidence_insert BEFORE INSERT ON evaluation_items
WHEN NEW.evidence_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM evaluation_revisions v JOIN evaluations e USING(evaluation_id) JOIN received_evidence p USING(received_id) WHERE v.evaluation_revision_id=NEW.evaluation_revision_id AND p.evidence_id=NEW.evidence_id)
BEGIN SELECT RAISE(ABORT,'evidence outside evaluated receipt'); END;
CREATE TRIGGER evaluation_evidence_update BEFORE UPDATE ON evaluation_items
WHEN NEW.evidence_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM evaluation_revisions v JOIN evaluations e USING(evaluation_id) JOIN received_evidence p USING(received_id) WHERE v.evaluation_revision_id=NEW.evaluation_revision_id AND p.evidence_id=NEW.evidence_id)
BEGIN SELECT RAISE(ABORT,'evidence outside evaluated receipt'); END;
CREATE VIEW vw_received_evidence AS SELECT received_id,evidence_id,quantity_code,unit_code,displayed_text,reading_status,ordinal FROM received_evidence;
COMMIT;
