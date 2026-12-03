-- Experimental clean-install module after 013. One installation, one trusted writer.
BEGIN;
CREATE UNIQUE INDEX ux_release_manifest ON content_releases(manifest_digest);
CREATE TABLE pack_manifests (
 release_id BLOB NOT NULL PRIMARY KEY REFERENCES content_releases(release_id),
 pack_code TEXT NOT NULL, platform TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence>=1),
 exact_manifest BLOB NOT NULL CHECK(length(exact_manifest) BETWEEN 1 AND 262144),
 UNIQUE(pack_code,platform,sequence), UNIQUE(release_id,pack_code,platform)
) STRICT;
CREATE TRIGGER manifest_scope BEFORE INSERT ON pack_manifests
WHEN NOT EXISTS(SELECT 1 FROM content_releases r WHERE r.release_id=NEW.release_id AND r.pack_code=NEW.pack_code)
BEGIN SELECT RAISE(ABORT,'manifest scope mismatch'); END;
CREATE TABLE pack_dependencies (
 release_id BLOB NOT NULL REFERENCES pack_manifests(release_id), dependency_release_id BLOB NOT NULL REFERENCES pack_manifests(release_id),
 PRIMARY KEY(release_id,dependency_release_id), CHECK(release_id<>dependency_release_id)
) STRICT;
CREATE TABLE installed_packs (
 installation_pack_id BLOB NOT NULL PRIMARY KEY CHECK(length(installation_pack_id)=16 AND installation_pack_id<>zeroblob(16)),
 release_id BLOB NOT NULL UNIQUE, pack_code TEXT NOT NULL, platform TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('verified','active','superseded')), activated_at INTEGER,
 FOREIGN KEY(release_id,pack_code,platform) REFERENCES pack_manifests(release_id,pack_code,platform),
 CHECK((state='verified' AND activated_at IS NULL) OR (state<>'verified' AND activated_at IS NOT NULL))
) STRICT;
CREATE UNIQUE INDEX ux_active_pack ON installed_packs(pack_code,platform) WHERE state='active';
CREATE TRIGGER pack_initial_state BEFORE INSERT ON installed_packs WHEN NEW.state<>'verified'
BEGIN SELECT RAISE(ABORT,'initial verification required'); END;
CREATE TRIGGER pack_transition BEFORE UPDATE ON installed_packs
WHEN NEW.installation_pack_id IS NOT OLD.installation_pack_id OR NEW.release_id IS NOT OLD.release_id OR NEW.pack_code IS NOT OLD.pack_code OR NEW.platform IS NOT OLD.platform
 OR NOT ((OLD.state='verified' AND NEW.state='active') OR (OLD.state='active' AND NEW.state='superseded' AND NEW.activated_at IS OLD.activated_at))
 OR (NEW.state='active' AND EXISTS(SELECT 1 FROM installed_packs p JOIN pack_manifests m USING(release_id) JOIN pack_manifests n ON n.release_id=NEW.release_id WHERE p.pack_code=NEW.pack_code AND p.platform=NEW.platform AND p.activated_at IS NOT NULL AND m.sequence>=n.sequence))
BEGIN SELECT RAISE(ABORT,'invalid activation or rollback'); END;
CREATE TABLE installation_operations (
 operation_id BLOB NOT NULL PRIMARY KEY CHECK(length(operation_id)=16 AND operation_id<>zeroblob(16)), release_id BLOB NOT NULL REFERENCES pack_manifests(release_id),
 action TEXT NOT NULL CHECK(action IN ('verified','activated')), created_at INTEGER NOT NULL, UNIQUE(release_id,action)
) STRICT;
CREATE VIEW vw_active_packs AS SELECT p.release_id,p.pack_code,p.platform,m.sequence,r.version,r.manifest_digest,p.activated_at FROM installed_packs p JOIN pack_manifests m USING(release_id) JOIN content_releases r USING(release_id) WHERE p.state='active';
CREATE TRIGGER release_immutable_update BEFORE UPDATE ON content_releases WHEN EXISTS(SELECT 1 FROM pack_manifests WHERE release_id=OLD.release_id) BEGIN SELECT RAISE(ABORT,'immutable verified release'); END;
CREATE TRIGGER release_immutable_delete BEFORE DELETE ON content_releases WHEN EXISTS(SELECT 1 FROM pack_manifests WHERE release_id=OLD.release_id) BEGIN SELECT RAISE(ABORT,'retain verified release'); END;
CREATE TRIGGER pack_dependency_sealed BEFORE INSERT ON pack_dependencies WHEN EXISTS(SELECT 1 FROM installed_packs WHERE release_id=NEW.release_id) BEGIN SELECT RAISE(ABORT,'sealed dependencies'); END;
CREATE TRIGGER pack_asset_sealed BEFORE INSERT ON pack_asset_references WHEN EXISTS(SELECT 1 FROM installed_packs WHERE release_id=NEW.release_id) BEGIN SELECT RAISE(ABORT,'sealed assets'); END;
CREATE TRIGGER pack_manifests_no_update BEFORE UPDATE ON pack_manifests BEGIN SELECT RAISE(ABORT,'immutable manifest'); END;
CREATE TRIGGER pack_manifests_no_delete BEFORE DELETE ON pack_manifests BEGIN SELECT RAISE(ABORT,'retain manifest'); END;
CREATE TRIGGER pack_dependencies_no_update BEFORE UPDATE ON pack_dependencies BEGIN SELECT RAISE(ABORT,'immutable dependency'); END;
CREATE TRIGGER pack_dependencies_no_delete BEFORE DELETE ON pack_dependencies BEGIN SELECT RAISE(ABORT,'retain dependency'); END;
CREATE TRIGGER installed_packs_no_delete BEFORE DELETE ON installed_packs BEGIN SELECT RAISE(ABORT,'retain installed pack'); END;
CREATE TRIGGER installation_operations_no_update BEFORE UPDATE ON installation_operations BEGIN SELECT RAISE(ABORT,'immutable operation'); END;
CREATE TRIGGER installation_operations_no_delete BEFORE DELETE ON installation_operations BEGIN SELECT RAISE(ABORT,'retain operation'); END;
COMMIT;
