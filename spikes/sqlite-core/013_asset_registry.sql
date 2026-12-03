-- Experimental immutable asset registry; files are published before DB references.
BEGIN;
CREATE TABLE asset_objects (
 sha256 BLOB NOT NULL PRIMARY KEY CHECK(length(sha256)=32),
 byte_size INTEGER NOT NULL CHECK(byte_size>=0), verified_at INTEGER NOT NULL
) STRICT;
CREATE TABLE pack_asset_references (
 release_id BLOB NOT NULL REFERENCES content_releases(release_id),
 asset_digest BLOB NOT NULL REFERENCES asset_objects(sha256),
 purpose TEXT NOT NULL CHECK(length(CAST(purpose AS BLOB)) BETWEEN 1 AND 128),
 PRIMARY KEY(release_id,asset_digest,purpose)
) STRICT;
CREATE INDEX ix_pack_asset_reverse ON pack_asset_references(asset_digest,release_id);
CREATE TRIGGER asset_no_update BEFORE UPDATE ON asset_objects BEGIN SELECT RAISE(ABORT,'immutable asset'); END;
CREATE TRIGGER asset_no_delete BEFORE DELETE ON asset_objects BEGIN SELECT RAISE(ABORT,'GC not enabled'); END;
CREATE TRIGGER pack_asset_no_update BEFORE UPDATE ON pack_asset_references BEGIN SELECT RAISE(ABORT,'immutable reference'); END;
CREATE TRIGGER pack_asset_no_delete BEFORE DELETE ON pack_asset_references BEGIN SELECT RAISE(ABORT,'GC not enabled'); END;
COMMIT;
