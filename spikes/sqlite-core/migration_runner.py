"""Versioned, checksummed SQLite migration runner for profiles A/S/T (DB-06 prototype).

Explicit operator action only: nothing here runs at application start.
Reuse decision: Learn from Flyway/DbUp/yoyo (history table, checksum
validation, baseline adoption, exclusive runner) and Build on the standard
library, because the production runtime stack is not chosen yet and the
spike is stdlib-only; no dependency is justified at this stage.

Contract:
- schema_migrations(version PK, checksum, applied_at, app_version), append-only;
- checksum = SHA-256 of the exact composed SQL of a step, LF-normalized;
- PRAGMA application_id binds a database to one profile, user_version mirrors
  the highest applied version;
- one run = one exclusive transaction: all pending steps commit together or
  nothing changes; foreign_key_check and integrity_check gate the commit;
- an upgrade of a non-empty database requires a verified backup first;
- no downgrade, no unknown version, no checksum drift: fail closed.
"""
from dataclasses import dataclass
from pathlib import Path
import argparse
import datetime
import hashlib
import sqlite3
import sys

import profile_schema as ps

PROFILES = ('A', 'S', 'T')
APPLICATION_ID = {p: int.from_bytes(b'VL\x00' + p.encode(), 'big') for p in PROFILES}
HISTORY = 'schema_migrations'
HISTORY_DDL = (
    f"CREATE TABLE {HISTORY} (\n"
    "  version INTEGER NOT NULL PRIMARY KEY CHECK(version>0),\n"
    "  checksum TEXT NOT NULL CHECK(length(checksum)=64),\n"
    "  applied_at INTEGER NOT NULL CHECK(applied_at>0),\n"
    "  app_version TEXT NOT NULL CHECK(length(CAST(app_version AS BLOB)) BETWEEN 1 AND 64)\n"
    ") STRICT",
    f"CREATE TRIGGER {HISTORY}_no_update BEFORE UPDATE ON {HISTORY} "
    "BEGIN SELECT RAISE(ABORT,'schema_migrations is append-only'); END",
    f"CREATE TRIGGER {HISTORY}_no_delete BEFORE DELETE ON {HISTORY} "
    "BEGIN SELECT RAISE(ABORT,'schema_migrations is append-only'); END",
)


class MigrationError(RuntimeError):
    """Fail-closed refusal; the database was left unchanged."""


class ChecksumMismatch(MigrationError):
    pass


class MigrationLocked(MigrationError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    profiles: frozenset
    source: object  # callable(profile) -> list of SQL statements

    def sql(self, profile):
        return '\n'.join(self.source(profile)).replace('\r\n', '\n')

    def checksum(self, profile):
        return hashlib.sha256(self.sql(profile).encode('utf-8')).hexdigest()


def _module(name):
    return lambda profile: list(ps.body(name))


MANIFEST = (
    Migration(1, 'profile_core', frozenset(PROFILES), ps.compose),
    Migration(2, 'evaluation', frozenset('T'), _module('008_evaluation.sql')),
    Migration(3, 'session_control', frozenset(PROFILES), _module('009_session_control.sql')),
    Migration(4, 'scientific_journal', frozenset('AS'), _module('010_scientific_journal.sql')),
    Migration(5, 'interop', frozenset('T'), _module('011_interop.sql')),
    Migration(6, 'received_evidence', frozenset('T'), _module('012_received_evidence.sql')),
    Migration(7, 'asset_registry', frozenset(PROFILES), _module('013_asset_registry.sql')),
    Migration(8, 'pack_lifecycle', frozenset(PROFILES), _module('014_pack_lifecycle.sql')),
)


def steps(profile, manifest=MANIFEST):
    if profile not in PROFILES:
        raise ValueError(f'unknown profile {profile!r}; expected one of {PROFILES}')
    versions = [m.version for m in manifest]
    if versions != sorted(set(versions)):
        raise ValueError('manifest versions must be unique and ascending')
    return [m for m in manifest if profile in m.profiles]


def _user_objects(db):
    return db.execute("SELECT count(*) FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").fetchone()[0]


def inspect(db, profile, manifest=MANIFEST):
    """Validate recorded history against the manifest; return (applied, current)."""
    expected = steps(profile, manifest)
    if not _user_objects(db):
        return [], 0
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (HISTORY,)).fetchone():
        raise MigrationError('unmanaged schema without schema_migrations; adopt it explicitly with adopt()')
    app_id = db.execute('PRAGMA application_id').fetchone()[0]
    if app_id != APPLICATION_ID[profile]:
        owner = next((p for p, v in APPLICATION_ID.items() if v == app_id), 'unknown')
        raise MigrationError(f'database belongs to profile {owner}, not {profile}')
    rows = db.execute(f'SELECT version, checksum FROM {HISTORY} ORDER BY version').fetchall()
    by_version = {m.version: m for m in expected}
    for i, (version, checksum) in enumerate(rows):
        if version not in by_version:
            raise MigrationError(f'database has version {version} unknown to this runner for profile {profile}; downgrade is not supported')
        if expected[i].version != version:
            raise MigrationError(f'history gap: version {expected[i].version} missing before {version}')
        if by_version[version].checksum(profile) != checksum:
            raise ChecksumMismatch(f'checksum mismatch for version {version} ({by_version[version].name}); applied SQL changed after release')
    current = rows[-1][0] if rows else 0
    if db.execute('PRAGMA user_version').fetchone()[0] != current:
        raise MigrationError('user_version differs from schema_migrations; database edited outside the runner')
    return [r[0] for r in rows], current


def plan(path, profile, target=None, manifest=MANIFEST):
    """Read-only: pending migrations for the database at path."""
    db = _connect(path, readonly=True)
    try:
        _, current = inspect(db, profile, manifest)
        return _pending(profile, manifest, current, target)
    finally:
        db.close()


def _pending(profile, manifest, current, target):
    if target is not None and target < current:
        raise MigrationError(f'target {target} is older than current version {current}; downgrade is not supported')
    return [m for m in steps(profile, manifest) if m.version > current and (target is None or m.version <= target)]


def _connect(path, readonly=False):
    if readonly:
        db = sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=ro', uri=True, isolation_level=None, timeout=0)
    else:
        db = sqlite3.connect(path, isolation_level=None, timeout=0)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    if db.execute('PRAGMA foreign_keys').fetchone() != (1,) or db.execute('PRAGMA recursive_triggers').fetchone() != (1,):
        db.close()
        raise RuntimeError('unsafe connection: foreign keys or recursive triggers unavailable')
    return db


def _begin(db):
    # RESERVED lock: excludes every other writer, including a second runner,
    # while readers (and the backup connection) can still read the committed state.
    try:
        db.execute('BEGIN IMMEDIATE')
    except sqlite3.OperationalError as e:
        if 'locked' in str(e) or 'busy' in str(e):
            raise MigrationLocked('another process holds the database; retry once it has finished') from e
        raise


def _verify(db):
    if db.execute('PRAGMA foreign_key_check').fetchall():
        raise MigrationError('foreign_key_check failed')
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise MigrationError('integrity_check failed')


def _backup(path, backup_dir, current):
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    dest = backup_dir / f'{Path(path).stem}.v{current}.{stamp}.sqlite'
    if dest.exists():
        raise MigrationError(f'backup {dest} already exists')
    src = sqlite3.connect(path, timeout=0)
    out = sqlite3.connect(dest)
    try:
        src.backup(out)
        if out.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or out.execute('PRAGMA user_version').fetchone()[0] != current:
            raise MigrationError(f'backup {dest} failed verification')
    finally:
        out.close()
        src.close()
    return dest


def _now_ms():
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def migrate(path, profile, *, app_version, backup_dir=None, target=None, manifest=MANIFEST, commit_timeout=5.0):
    """Apply pending migrations; returns {'from', 'to', 'applied', 'backup'}."""
    db = _connect(path)
    try:
        _begin(db)
        try:
            _, current = inspect(db, profile, manifest)
            pending = _pending(profile, manifest, current, target)
            result = {'from': current, 'to': current, 'applied': [], 'backup': None}
            if not pending:
                db.execute('ROLLBACK')
                return result
            if current:
                if backup_dir is None:
                    raise MigrationError('upgrade of a non-empty database requires backup_dir')
                result['backup'] = _backup(path, backup_dir, current)
            else:
                if _user_objects(db):
                    raise MigrationError('empty database required for a clean install')
                for ddl in HISTORY_DDL:
                    db.execute(ddl)
                db.execute(f'PRAGMA application_id={APPLICATION_ID[profile]}')
            for m in pending:
                for sql in ps.statements(m.sql(profile)):
                    db.execute(sql)
                db.execute(f'INSERT INTO {HISTORY} VALUES (?,?,?,?)', (m.version, m.checksum(profile), _now_ms(), app_version))
                db.execute(f'PRAGMA user_version={m.version}')
                result['applied'].append(m.version)
            _verify(db)
            db.execute(f'PRAGMA busy_timeout={int(commit_timeout * 1000)}')
            db.execute('COMMIT')
            result['to'] = pending[-1].version
            return result
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
    finally:
        db.close()


def schema_fingerprint(db):
    """Sorted user schema without the history table, for clean-vs-upgrade parity."""
    return db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' "
        f"AND tbl_name<>'{HISTORY}' ORDER BY type, name").fetchall()


def adopt(path, profile, version, *, app_version, manifest=MANIFEST):
    """Baseline an unmanaged database whose schema matches `version` exactly."""
    known = [m for m in steps(profile, manifest) if m.version <= version]
    if not known or known[-1].version != version:
        raise MigrationError(f'version {version} is not a step of profile {profile}')
    reference = sqlite3.connect(':memory:', isolation_level=None)
    try:
        reference.execute('PRAGMA foreign_keys=ON')
        reference.execute('BEGIN')
        for m in known:
            for sql in ps.statements(m.sql(profile)):
                reference.execute(sql)
        expected = schema_fingerprint(reference)
        reference.execute('ROLLBACK')
    finally:
        reference.close()
    db = _connect(path)
    try:
        _begin(db)
        try:
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (HISTORY,)).fetchone():
                raise MigrationError('database is already managed')
            if schema_fingerprint(db) != expected:
                raise MigrationError(f'schema differs from profile {profile} version {version}; refusing to adopt')
            for ddl in HISTORY_DDL:
                db.execute(ddl)
            db.execute(f'PRAGMA application_id={APPLICATION_ID[profile]}')
            for m in known:
                db.execute(f'INSERT INTO {HISTORY} VALUES (?,?,?,?)', (m.version, m.checksum(profile), _now_ms(), app_version))
            db.execute(f'PRAGMA user_version={version}')
            _verify(db)
            db.execute('COMMIT')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('database')
    parser.add_argument('--profile', required=True, choices=PROFILES)
    parser.add_argument('--app-version', required=True)
    parser.add_argument('--backup-dir')
    parser.add_argument('--target', type=int)
    parser.add_argument('--plan', action='store_true', help='list pending migrations without writing')
    args = parser.parse_args(argv)
    try:
        if args.plan:
            for m in plan(args.database, args.profile, args.target):
                print(f'{m.version:04d} {m.name} {m.checksum(args.profile)}')
            return 0
        r = migrate(args.database, args.profile, app_version=args.app_version, backup_dir=args.backup_dir, target=args.target)
        print(f"version {r['from']} -> {r['to']}; applied {r['applied'] or 'nothing'}; backup {r['backup'] or 'none'}")
        return 0
    except MigrationError as e:
        print(f'refused: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
