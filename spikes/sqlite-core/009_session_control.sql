-- Local control ledger; no network or authentication implementation.
BEGIN;
CREATE TABLE session_authorities (
 authority_id BLOB NOT NULL PRIMARY KEY CHECK(length(authority_id)=16 AND authority_id<>zeroblob(16)),
 session_id BLOB NOT NULL REFERENCES lab_sessions(session_id), owner_workstation_id BLOB NOT NULL REFERENCES workstations(workstation_id),
 generation INTEGER NOT NULL CHECK(generation>=0), status TEXT NOT NULL CHECK(status IN ('active','transferring','retired')),
 issued_at INTEGER NOT NULL, retired_at INTEGER, predecessor_id BLOB,
 UNIQUE(session_id,authority_id), UNIQUE(session_id,generation), UNIQUE(predecessor_id),
 FOREIGN KEY(session_id,predecessor_id) REFERENCES session_authorities(session_id,authority_id),
 CHECK((status='retired' AND retired_at IS NOT NULL AND retired_at>=issued_at) OR (status<>'retired' AND retired_at IS NULL))
) STRICT;
CREATE UNIQUE INDEX ux_session_live_authority ON session_authorities(session_id) WHERE status IN ('active','transferring');
CREATE TRIGGER session_authority_insert BEFORE INSERT ON session_authorities
WHEN NEW.status<>'active' OR NOT EXISTS(SELECT 1 FROM workstations w WHERE w.workstation_id=NEW.owner_workstation_id AND w.status='active')
 OR NOT ((NEW.generation=0 AND NEW.predecessor_id IS NULL) OR EXISTS(SELECT 1 FROM session_authorities p WHERE p.authority_id=NEW.predecessor_id AND p.session_id=NEW.session_id AND p.status='retired' AND p.generation=NEW.generation-1 AND p.retired_at<=NEW.issued_at))
BEGIN SELECT RAISE(ABORT,'authority requires retired predecessor'); END;
CREATE TRIGGER session_authority_transition BEFORE UPDATE ON session_authorities
WHEN NEW.authority_id IS NOT OLD.authority_id OR NEW.session_id IS NOT OLD.session_id OR NEW.owner_workstation_id IS NOT OLD.owner_workstation_id OR NEW.generation IS NOT OLD.generation OR NEW.issued_at IS NOT OLD.issued_at OR NEW.predecessor_id IS NOT OLD.predecessor_id
 OR NOT ((OLD.status='active' AND NEW.status='transferring') OR (OLD.status='transferring' AND NEW.status='retired'))
BEGIN SELECT RAISE(ABORT,'invalid authority transition'); END;
CREATE TRIGGER session_authority_no_delete BEFORE DELETE ON session_authorities BEGIN SELECT RAISE(ABORT,'retain authority ledger'); END;
CREATE TABLE session_commands (
 command_id BLOB NOT NULL PRIMARY KEY CHECK(length(command_id)=16 AND command_id<>zeroblob(16)),
 session_id BLOB NOT NULL, authority_id BLOB NOT NULL, target_workstation_id BLOB NOT NULL REFERENCES workstations(workstation_id),
 sequence INTEGER NOT NULL CHECK(sequence>=0), command_type TEXT NOT NULL CHECK(command_type IN ('start_tp','lock_interaction','unlock_interaction','request_report')),
 payload TEXT NOT NULL CHECK(json_valid(payload)=1 AND length(CAST(payload AS BLOB))<=16384), issued_at INTEGER NOT NULL, expires_at INTEGER NOT NULL CHECK(expires_at>issued_at),
 FOREIGN KEY(session_id,authority_id) REFERENCES session_authorities(session_id,authority_id), UNIQUE(authority_id,sequence)
) STRICT;
CREATE TRIGGER session_command_guard BEFORE INSERT ON session_commands
WHEN NOT EXISTS(SELECT 1 FROM session_authorities a JOIN workstations w ON w.workstation_id=a.owner_workstation_id JOIN lab_sessions s ON s.session_id=a.session_id WHERE a.authority_id=NEW.authority_id AND a.session_id=NEW.session_id AND a.status='active' AND w.status='active' AND s.status='active' AND NEW.issued_at>=a.issued_at)
 OR NOT EXISTS(SELECT 1 FROM workstations w WHERE w.workstation_id=NEW.target_workstation_id AND w.status='active')
 OR NOT EXISTS(SELECT 1 FROM attempt_grants g JOIN session_assignments a USING(assignment_id) JOIN session_groups sg USING(group_id) WHERE sg.session_id=NEW.session_id AND g.authorized_owner=NEW.target_workstation_id AND g.status IN ('issued','consumed'))
 OR EXISTS(SELECT 1 FROM session_commands c WHERE c.authority_id=NEW.authority_id AND c.sequence>=NEW.sequence)
BEGIN SELECT RAISE(ABORT,'inactive authority or stale command'); END;
CREATE TABLE command_executions (
 command_id BLOB NOT NULL REFERENCES session_commands(command_id), workstation_id BLOB NOT NULL REFERENCES workstations(workstation_id),
 outcome TEXT NOT NULL CHECK(outcome IN ('applied','rejected','failed')), executed_at INTEGER NOT NULL, result_ref TEXT CHECK(length(CAST(result_ref AS BLOB))<=1024),
 PRIMARY KEY(command_id,workstation_id)
) STRICT;
CREATE INDEX ix_command_target_sequence ON session_commands(authority_id,target_workstation_id,sequence);
CREATE TRIGGER command_execution_guard BEFORE INSERT ON command_executions
WHEN NOT EXISTS(SELECT 1 FROM session_commands c WHERE c.command_id=NEW.command_id AND c.target_workstation_id=NEW.workstation_id AND NEW.executed_at>=c.issued_at)
 OR (NEW.outcome='applied' AND NOT EXISTS(SELECT 1 FROM session_commands c JOIN session_authorities a USING(authority_id) JOIN lab_sessions s ON s.session_id=c.session_id JOIN workstations w ON w.workstation_id=NEW.workstation_id JOIN workstations owner ON owner.workstation_id=a.owner_workstation_id
 WHERE c.command_id=NEW.command_id AND a.status='active' AND s.status='active' AND w.status='active' AND owner.status='active' AND NEW.executed_at<c.expires_at
 AND EXISTS(SELECT 1 FROM attempt_grants g JOIN session_assignments sa USING(assignment_id) JOIN session_groups sg USING(group_id) WHERE sg.session_id=c.session_id AND g.authorized_owner=NEW.workstation_id AND g.status IN ('issued','consumed'))
 AND NOT EXISTS(SELECT 1 FROM session_commands n JOIN command_executions e USING(command_id) WHERE n.authority_id=c.authority_id AND n.target_workstation_id=c.target_workstation_id AND n.sequence>c.sequence AND e.outcome='applied')))
BEGIN SELECT RAISE(ABORT,'command not applicable to destination/current authority/time'); END;
CREATE TRIGGER session_command_no_update BEFORE UPDATE ON session_commands BEGIN SELECT RAISE(ABORT,'immutable command'); END;
CREATE TRIGGER session_command_no_delete BEFORE DELETE ON session_commands BEGIN SELECT RAISE(ABORT,'retain command ledger'); END;
CREATE TRIGGER command_execution_no_update BEFORE UPDATE ON command_executions BEGIN SELECT RAISE(ABORT,'immutable execution result'); END;
CREATE TRIGGER command_execution_no_delete BEFORE DELETE ON command_executions BEGIN SELECT RAISE(ABORT,'retain execution ledger'); END;
COMMIT;
