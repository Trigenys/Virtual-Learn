-- Source profiles A/S only; no remote scientific tables on T.
BEGIN;
CREATE TABLE attempt_authorities (
 authority_id BLOB NOT NULL PRIMARY KEY CHECK(length(authority_id)=16 AND authority_id<>zeroblob(16)),
 attempt_id BLOB NOT NULL REFERENCES experiment_attempts(attempt_id), owner_workstation_id BLOB NOT NULL REFERENCES workstations(workstation_id),
 generation INTEGER NOT NULL CHECK(generation>=0), status TEXT NOT NULL CHECK(status IN ('active','transferring','retired')),
 issued_at INTEGER NOT NULL, retired_at INTEGER, predecessor_id BLOB,
 UNIQUE(attempt_id,authority_id), UNIQUE(attempt_id,generation), UNIQUE(predecessor_id),
 FOREIGN KEY(attempt_id,predecessor_id) REFERENCES attempt_authorities(attempt_id,authority_id),
 CHECK((status='retired' AND retired_at IS NOT NULL AND retired_at>=issued_at) OR (status<>'retired' AND retired_at IS NULL))
) STRICT;
CREATE UNIQUE INDEX ux_attempt_live_authority ON attempt_authorities(attempt_id) WHERE status IN ('active','transferring');
CREATE TRIGGER attempt_authority_insert BEFORE INSERT ON attempt_authorities
WHEN NEW.status<>'active' OR NOT EXISTS(SELECT 1 FROM experiment_attempts t JOIN attempt_grants g ON g.grant_id=t.grant_id JOIN workstations w ON w.workstation_id=g.authorized_owner WHERE t.attempt_id=NEW.attempt_id AND g.authorized_owner=NEW.owner_workstation_id AND g.status='consumed' AND w.status='active')
 OR NOT ((NEW.generation=0 AND NEW.predecessor_id IS NULL) OR EXISTS(SELECT 1 FROM attempt_authorities p WHERE p.authority_id=NEW.predecessor_id AND p.attempt_id=NEW.attempt_id AND p.status='retired' AND p.generation=NEW.generation-1 AND p.retired_at<=NEW.issued_at))
BEGIN SELECT RAISE(ABORT,'attempt owner or predecessor invalid'); END;
CREATE TRIGGER attempt_authority_transition BEFORE UPDATE ON attempt_authorities
WHEN NEW.authority_id IS NOT OLD.authority_id OR NEW.attempt_id IS NOT OLD.attempt_id OR NEW.owner_workstation_id IS NOT OLD.owner_workstation_id OR NEW.generation IS NOT OLD.generation OR NEW.issued_at IS NOT OLD.issued_at OR NEW.predecessor_id IS NOT OLD.predecessor_id
 OR NOT ((OLD.status='active' AND NEW.status='transferring') OR (OLD.status='transferring' AND NEW.status='retired'))
BEGIN SELECT RAISE(ABORT,'invalid attempt authority transition'); END;
CREATE TRIGGER attempt_authority_no_delete BEFORE DELETE ON attempt_authorities BEGIN SELECT RAISE(ABORT,'retain authority ledger'); END;
CREATE TABLE scientific_journal (
 run_id BLOB NOT NULL, epoch_id BLOB NOT NULL, event_sequence INTEGER NOT NULL CHECK(event_sequence>=0),
 event_type TEXT NOT NULL CHECK(event_type IN ('fixture_state_change','fixture_capture','fixture_recovery')),
 command_id BLOB CHECK(length(command_id)=16 AND command_id<>zeroblob(16)), revision INTEGER NOT NULL CHECK(revision>=0),
 simulation_time REAL NOT NULL CHECK(simulation_time>=0 AND simulation_time<=1.7976931348623157e308), schema_version INTEGER NOT NULL CHECK(schema_version=1),
 payload TEXT NOT NULL CHECK(json_valid(payload)=1 AND length(CAST(payload AS BLOB))<=32768),
 PRIMARY KEY(run_id,epoch_id,event_sequence), FOREIGN KEY(run_id,epoch_id) REFERENCES execution_epochs(run_id,epoch_id)
) STRICT;
CREATE TRIGGER journal_append_guard BEFORE INSERT ON scientific_journal
WHEN NOT EXISTS(SELECT 1 FROM execution_epochs e JOIN simulation_runs r USING(run_id) JOIN attempt_authorities a USING(attempt_id) JOIN workstations w ON w.workstation_id=a.owner_workstation_id WHERE e.run_id=NEW.run_id AND e.epoch_id=NEW.epoch_id AND e.status='active' AND r.status IN ('initialized','running','paused') AND a.status='active' AND w.status='active')
 OR EXISTS(SELECT 1 FROM (SELECT event_sequence,revision,simulation_time FROM scientific_journal WHERE run_id=NEW.run_id AND epoch_id=NEW.epoch_id ORDER BY event_sequence DESC LIMIT 1) j WHERE j.event_sequence>=NEW.event_sequence OR j.revision>NEW.revision OR j.simulation_time>NEW.simulation_time)
BEGIN SELECT RAISE(ABORT,'inactive or nonmonotone journal append'); END;
CREATE TRIGGER journal_no_update BEFORE UPDATE ON scientific_journal BEGIN SELECT RAISE(ABORT,'immutable scientific journal'); END;
CREATE TRIGGER journal_no_delete BEFORE DELETE ON scientific_journal BEGIN SELECT RAISE(ABORT,'retention not yet implemented'); END;
COMMIT;
