-- T-only offline interoperability ledger. No external connector, no transmission.
BEGIN;
CREATE TABLE external_systems (
 system_id BLOB NOT NULL PRIMARY KEY CHECK(length(system_id)=16 AND system_id<>zeroblob(16)),
 kind TEXT NOT NULL CHECK(kind IN ('schoolos','other_sis')), trust_ref TEXT, config_ref TEXT,
 status TEXT NOT NULL CHECK(status IN ('configured','disabled'))
) STRICT;
CREATE TABLE external_scopes (
 scope_id BLOB NOT NULL PRIMARY KEY CHECK(length(scope_id)=16 AND scope_id<>zeroblob(16)),
 system_id BLOB NOT NULL REFERENCES external_systems(system_id), source_tenant_id TEXT NOT NULL CHECK(length(CAST(source_tenant_id AS BLOB)) BETWEEN 1 AND 512),
 namespace_scope TEXT NOT NULL CHECK(length(CAST(namespace_scope AS BLOB)) BETWEEN 1 AND 512), org_id BLOB NOT NULL, school_id BLOB NOT NULL,
 FOREIGN KEY(org_id,school_id) REFERENCES schools(org_id,school_id), UNIQUE(system_id,source_tenant_id,namespace_scope)
) STRICT;
CREATE TABLE identity_mappings (
 mapping_id BLOB NOT NULL PRIMARY KEY CHECK(length(mapping_id)=16 AND mapping_id<>zeroblob(16)), scope_id BLOB NOT NULL REFERENCES external_scopes(scope_id),
 entity_type TEXT NOT NULL CHECK(entity_type IN ('student','enrollment','classroom','school')),
 external_id TEXT NOT NULL CHECK(length(CAST(external_id AS BLOB)) BETWEEN 1 AND 512), local_id BLOB NOT NULL CHECK(length(local_id)=16 AND local_id<>zeroblob(16)),
 mapping_version INTEGER NOT NULL CHECK(mapping_version>=1), status TEXT NOT NULL CHECK(status IN ('active','superseded','revoked')),
 UNIQUE(scope_id,entity_type,external_id,mapping_version)
) STRICT;
CREATE UNIQUE INDEX ux_mapping_active_source ON identity_mappings(scope_id,entity_type,external_id) WHERE status='active';
CREATE UNIQUE INDEX ux_mapping_active_target ON identity_mappings(scope_id,entity_type,local_id) WHERE status='active';
CREATE TRIGGER mapping_scope_insert BEFORE INSERT ON identity_mappings
WHEN NEW.status<>'active' OR NOT EXISTS(SELECT 1 FROM external_scopes s JOIN external_systems x USING(system_id) WHERE s.scope_id=NEW.scope_id AND x.status='configured' AND (
 (NEW.entity_type='school' AND NEW.local_id=s.school_id) OR
 (NEW.entity_type='classroom' AND EXISTS(SELECT 1 FROM classrooms c WHERE c.classroom_id=NEW.local_id AND c.school_id=s.school_id)) OR
 (NEW.entity_type='enrollment' AND EXISTS(SELECT 1 FROM enrollments e WHERE e.enrollment_id=NEW.local_id AND e.org_id=s.org_id AND e.school_id=s.school_id)) OR
 (NEW.entity_type='student' AND EXISTS(SELECT 1 FROM students t JOIN enrollments e USING(student_id,org_id) WHERE t.student_id=NEW.local_id AND t.org_id=s.org_id AND e.school_id=s.school_id))))
 OR NEW.mapping_version<>1+coalesce((SELECT max(mapping_version) FROM identity_mappings WHERE scope_id=NEW.scope_id AND entity_type=NEW.entity_type AND external_id=NEW.external_id),0)
BEGIN SELECT RAISE(ABORT,'invalid mapping scope or version'); END;
CREATE TRIGGER mapping_transition BEFORE UPDATE ON identity_mappings
WHEN NEW.mapping_id IS NOT OLD.mapping_id OR NEW.scope_id IS NOT OLD.scope_id OR NEW.entity_type IS NOT OLD.entity_type OR NEW.external_id IS NOT OLD.external_id OR NEW.local_id IS NOT OLD.local_id OR NEW.mapping_version IS NOT OLD.mapping_version OR NOT (OLD.status='active' AND NEW.status IN ('superseded','revoked'))
BEGIN SELECT RAISE(ABORT,'mapping history is immutable'); END;
CREATE TRIGGER mapping_no_delete BEFORE DELETE ON identity_mappings BEGIN SELECT RAISE(ABORT,'retain mapping history'); END;
CREATE TRIGGER external_scope_no_update BEFORE UPDATE ON external_scopes BEGIN SELECT RAISE(ABORT,'immutable source scope'); END;
CREATE TRIGGER external_scope_no_delete BEFORE DELETE ON external_scopes BEGIN SELECT RAISE(ABORT,'retain source scope'); END;
CREATE TRIGGER external_system_identity BEFORE UPDATE ON external_systems WHEN NEW.system_id IS NOT OLD.system_id OR NEW.kind IS NOT OLD.kind BEGIN SELECT RAISE(ABORT,'immutable system identity'); END;
CREATE TABLE roster_imports (
 import_id BLOB NOT NULL PRIMARY KEY CHECK(length(import_id)=16 AND import_id<>zeroblob(16)), scope_id BLOB NOT NULL REFERENCES external_scopes(scope_id),
 snapshot_id TEXT NOT NULL CHECK(length(CAST(snapshot_id AS BLOB)) BETWEEN 1 AND 512), source_revision INTEGER NOT NULL CHECK(source_revision>=0),
 digest BLOB NOT NULL CHECK(length(digest)=32), status TEXT NOT NULL CHECK(status IN ('staged','validated','rejected')),
 created_at INTEGER NOT NULL, mode TEXT NOT NULL CHECK(mode IN ('complete','delta')), UNIQUE(scope_id,snapshot_id), UNIQUE(scope_id,source_revision)
) STRICT;
CREATE TRIGGER roster_import_insert BEFORE INSERT ON roster_imports
WHEN NEW.status<>'staged' OR NOT EXISTS(SELECT 1 FROM external_scopes s JOIN external_systems x USING(system_id) WHERE s.scope_id=NEW.scope_id AND x.status='configured')
 OR EXISTS(SELECT 1 FROM roster_imports r WHERE r.scope_id=NEW.scope_id AND r.source_revision>=NEW.source_revision)
BEGIN SELECT RAISE(ABORT,'stale or disabled import scope'); END;
CREATE TRIGGER roster_import_transition BEFORE UPDATE ON roster_imports
WHEN NEW.import_id IS NOT OLD.import_id OR NEW.scope_id IS NOT OLD.scope_id OR NEW.snapshot_id IS NOT OLD.snapshot_id OR NEW.source_revision IS NOT OLD.source_revision OR NEW.digest IS NOT OLD.digest OR NEW.created_at IS NOT OLD.created_at OR NEW.mode IS NOT OLD.mode OR NOT (OLD.status='staged' AND NEW.status IN ('validated','rejected'))
BEGIN SELECT RAISE(ABORT,'immutable import metadata or invalid transition'); END;
CREATE TRIGGER roster_import_no_delete BEFORE DELETE ON roster_imports BEGIN SELECT RAISE(ABORT,'retain import ledger'); END;
CREATE TABLE grade_publications (
 publication_id BLOB NOT NULL PRIMARY KEY CHECK(length(publication_id)=16 AND publication_id<>zeroblob(16)), result_id BLOB NOT NULL REFERENCES individual_results(result_id),
 scope_id BLOB NOT NULL REFERENCES external_scopes(scope_id), student_mapping_id BLOB NOT NULL REFERENCES identity_mappings(mapping_id), enrollment_mapping_id BLOB NOT NULL REFERENCES identity_mappings(mapping_id),
 external_assessment_ref TEXT NOT NULL CHECK(length(CAST(external_assessment_ref AS BLOB)) BETWEEN 1 AND 512), publication_version INTEGER NOT NULL CHECK(publication_version>=1),
 idempotency_key BLOB NOT NULL CHECK(length(idempotency_key)=32), payload BLOB NOT NULL CHECK(length(payload) BETWEEN 1 AND 65536),
 state TEXT NOT NULL CHECK(state='blocked'), created_at INTEGER NOT NULL, supersedes_publication_id BLOB UNIQUE REFERENCES grade_publications(publication_id),
 UNIQUE(scope_id,idempotency_key), UNIQUE(scope_id,result_id,external_assessment_ref), CHECK(supersedes_publication_id IS NULL OR supersedes_publication_id<>publication_id)
) STRICT;
CREATE TRIGGER grade_publication_guard BEFORE INSERT ON grade_publications
WHEN NOT EXISTS(SELECT 1 FROM vw_official_student_results r JOIN vw_assignment_scope a USING(assignment_id) JOIN external_scopes s ON s.scope_id=NEW.scope_id JOIN external_systems x USING(system_id)
 JOIN identity_mappings sm ON sm.mapping_id=NEW.student_mapping_id JOIN identity_mappings em ON em.mapping_id=NEW.enrollment_mapping_id
 WHERE r.result_id=NEW.result_id AND a.school_id=s.school_id AND x.status='configured' AND NEW.created_at>=r.authorized_at
 AND sm.scope_id=s.scope_id AND sm.entity_type='student' AND sm.local_id=r.student_id AND sm.status='active'
 AND em.scope_id=s.scope_id AND em.entity_type='enrollment' AND em.local_id=r.enrollment_id AND em.status='active')
 OR NOT ((NEW.publication_version=1 AND NEW.supersedes_publication_id IS NULL AND NOT EXISTS(
 SELECT 1 FROM grade_publications p JOIN individual_results i ON i.result_id=p.result_id JOIN evaluation_revisions v USING(evaluation_revision_id) JOIN evaluations e USING(evaluation_id) JOIN received_submissions r USING(received_id)
 JOIN vw_official_student_results n ON n.result_id=NEW.result_id WHERE p.scope_id=NEW.scope_id AND p.external_assessment_ref=NEW.external_assessment_ref AND i.group_member_id=n.group_member_id AND r.assignment_id=n.assignment_id))
 OR EXISTS(SELECT 1 FROM grade_publications p JOIN individual_results i ON i.result_id=p.result_id JOIN evaluation_revisions v USING(evaluation_revision_id) JOIN evaluations e USING(evaluation_id) JOIN received_submissions r USING(received_id)
 JOIN vw_official_student_results n ON n.result_id=NEW.result_id WHERE p.publication_id=NEW.supersedes_publication_id AND p.scope_id=NEW.scope_id AND p.external_assessment_ref=NEW.external_assessment_ref AND p.publication_version=NEW.publication_version-1 AND i.group_member_id=n.group_member_id AND r.assignment_id=n.assignment_id AND p.result_id<>NEW.result_id AND p.created_at<=NEW.created_at AND NOT EXISTS(SELECT 1 FROM grade_publications z WHERE z.supersedes_publication_id=p.publication_id)))
BEGIN SELECT RAISE(ABORT,'publication requires current authorized result and scoped mapping/lineage'); END;
CREATE TRIGGER grade_publication_no_update BEFORE UPDATE ON grade_publications BEGIN SELECT RAISE(ABORT,'publication blocked until contract approved'); END;
CREATE TRIGGER grade_publication_no_delete BEFORE DELETE ON grade_publications BEGIN SELECT RAISE(ABORT,'retain publication history'); END;
CREATE VIEW vw_blocked_grade_publications AS SELECT publication_id,result_id,scope_id,external_assessment_ref,publication_version,created_at,state FROM grade_publications;
COMMIT;
