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
- no downgrade, no unknown version, no checksum drift: fail closed;
- journal mode (rollback journal or WAL) is chosen at clean install and then
  preserved: the runner never switches it on an existing database;
- migration connections explicitly require WAL/FULL or DELETE/EXTRA before BEGIN;
- backups are written under a partial name, verified, optionally encrypted to
  an OpenPGP public key (no secret key allowed in that keyring), then renamed;
  publication uses file sync and platform-specific no-overwrite metadata publication;
  rotation keeps the newest N and only ever deletes files named by this runner.
"""
from dataclasses import dataclass
from pathlib import Path
import argparse
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import sqlite3
import sys

import profile_schema as ps
import migration_durability as durability

PROFILES = ('A', 'S', 'T')
JOURNAL_MODES = ('delete', 'wal')
FINGERPRINT = re.compile(r'[0-9A-F]{40}|[0-9A-F]{64}')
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


# 015 (DB-05) tunes indexes that live in different profiles: the two redundant indexes sit on
# simulation_runs / execution_epochs (A, S); the per-student lookup serves vw_official_student_results,
# which only T composes (after 008). Each statement must be assigned, so a new one cannot slip in unplaced.
INDEX_HYGIENE = {'ix_runs_attempt': 'AS', 'ix_epochs_run': 'AS',
                 'ix_group_members_student': 'T', 'ix_individual_results_member': 'T'}
_INDEX_NAME = re.compile(r'\bINDEX\s+(?:IF\s+(?:NOT\s+)?EXISTS\s+)?(\w+)', re.I)


def _index_hygiene(profile):
    out = []
    for sql in ps.body('015_index_hygiene.sql'):
        name = _INDEX_NAME.search(sql)
        if not name or name.group(1) not in INDEX_HYGIENE:
            raise ValueError(f'015: statement without a profile assignment: {sql[:60]}')
        if profile in INDEX_HYGIENE[name.group(1)]:
            out.append(sql)
    return out


MANIFEST = (
    Migration(1, 'profile_core', frozenset(PROFILES), ps.compose),
    Migration(2, 'evaluation', frozenset('T'), _module('008_evaluation.sql')),
    Migration(3, 'session_control', frozenset(PROFILES), _module('009_session_control.sql')),
    Migration(4, 'scientific_journal', frozenset('AS'), _module('010_scientific_journal.sql')),
    Migration(5, 'interop', frozenset('T'), _module('011_interop.sql')),
    Migration(6, 'received_evidence', frozenset('T'), _module('012_received_evidence.sql')),
    Migration(7, 'asset_registry', frozenset(PROFILES), _module('013_asset_registry.sql')),
    Migration(8, 'pack_lifecycle', frozenset(PROFILES), _module('014_pack_lifecycle.sql')),
    Migration(9, 'index_hygiene', frozenset(PROFILES), _index_hygiene),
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
    if not readonly:
        try:
            durability.require_synchronous(db)
        except BaseException:
            db.close()
            raise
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


def _backup_name(stem):
    # stem.v<version>.<UTC stamp>.sqlite[.gpg]: the only names rotation may delete.
    return re.compile(re.escape(stem) + r'\.v(\d+)\.(\d{8}T\d{12}Z)\.sqlite(\.gpg)?')


def _gpg(home, *args, stdin=None, stdout=None, timeout=60):
    exe = shutil.which('gpg')
    if not exe:
        raise MigrationError('gpg not found on PATH; install GnuPG or omit backup_recipient')
    # cwd + '--homedir .' and data on stdin/stdout: no path is handed to gpg, so the
    # same call works with GnuPG on Linux, Gpg4win and MSYS/Git-for-Windows builds.
    r = subprocess.run([exe, '--homedir', '.', '--batch', '--no-tty', '--no-auto-key-retrieve', *args], cwd=home,
                       stdin=stdin or subprocess.DEVNULL, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout)
    if r.returncode:
        raise MigrationError(f'gpg {args[0]} failed (exit {r.returncode})')
    return (r.stdout or b'').decode('utf-8', 'replace')


def _encrypt(plain, out, recipient, gnupg_home):
    """Same policy as deploy/trust-authority/authority_backup.py: approved full fingerprint, public keyring only."""
    if not FINGERPRINT.fullmatch(recipient or ''):
        raise MigrationError('backup_recipient must be a full uppercase OpenPGP fingerprint')
    home = Path(gnupg_home or '')
    if not gnupg_home or not home.is_dir():
        raise MigrationError('backup_recipient requires gnupg_home, a dedicated public keyring directory')
    if os.name == 'posix' and (home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077):
        raise MigrationError(f'gnupg_home {home} must be private to the current user (mode 0700)')
    fprs = [line.split(':')[9] for line in _gpg(home, '--with-colons', '--list-keys', recipient).splitlines() if line.startswith('fpr:')]
    if recipient not in fprs:
        raise MigrationError('backup recipient not found in gnupg_home')
    if any(line.startswith('sec:') for line in _gpg(home, '--with-colons', '--list-secret-keys').splitlines()):
        raise MigrationError('gnupg_home holds a secret key; the backup keyring must contain public keys only')
    with open(plain, 'rb') as src, open(out, 'xb') as dst:
        _gpg(home, '--trust-model', 'always', '--recipient', recipient, '--encrypt', stdin=src, stdout=dst, timeout=300)
    if not out.is_file() or out.stat().st_size == 0:
        raise MigrationError('encryption produced no ciphertext')


def _fsync(path):
    with open(path, 'r+b') as f:  # write access: Windows refuses fsync on read-only handles
        os.fsync(f.fileno())


def _backup(path, backup_dir, current, recipient=None, gnupg_home=None):
    backup_dir = Path(backup_dir)
    durability.prepare_directory(backup_dir)
    stem = Path(path).stem
    # Called under the runner's RESERVED lock: no other runner of this database is
    # writing a backup, so leftovers of a crashed run (*.partial) can be removed.
    for stale in backup_dir.glob(f'{glob_escape(stem)}.v*.partial'):
        if stale.is_file():
            stale.unlink()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    dest = backup_dir / (f'{stem}.v{current}.{stamp}.sqlite' + ('.gpg' if recipient else ''))
    if dest.exists():
        raise MigrationError(f'backup {dest} already exists')
    plain_dir = Path(tempfile.mkdtemp(prefix='.plain-', dir=backup_dir)) if recipient else backup_dir
    plain = plain_dir / f'{stem}.v{current}.{stamp}.sqlite.partial'
    partial = Path(str(dest) + '.partial')
    try:
        src = sqlite3.connect(path, timeout=0)
        out = sqlite3.connect(plain)
        try:
            durability.require_synchronous(out)
            src.backup(out)
            if out.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
                raise MigrationError('backup is not self-contained DELETE')
            durability.require_synchronous(out)
            if out.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or out.execute('PRAGMA user_version').fetchone()[0] != current:
                raise MigrationError(f'backup {dest} failed verification')
        finally:
            out.close()
            src.close()
        if recipient:
            _encrypt(plain, partial, recipient, gnupg_home)
        else:
            plain.replace(partial)
        durability.publish_backup(partial, dest, sync_file=_fsync)
    finally:
        partial.unlink(missing_ok=True)
        plain.unlink(missing_ok=True)
        if recipient:
            shutil.rmtree(plain_dir, ignore_errors=True)
    return dest


def glob_escape(text):
    return re.sub(r'([*?[])', r'[\1]', text)


def rotate(backup_dir, stem, keep):
    """Delete this runner's backups of `stem` beyond the newest `keep`; returns deleted paths."""
    if keep < 1:
        raise MigrationError('backup_keep must be at least 1')
    pattern = _backup_name(stem)
    owned = []
    for f in Path(backup_dir).iterdir():
        m = pattern.fullmatch(f.name)
        if m and f.is_file():
            owned.append((m.group(2), f))
    owned.sort(reverse=True)
    pruned = [f for _, f in owned[keep:]]
    for f in pruned:
        f.unlink()
    return pruned


def _now_ms():
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def _journal(db, journal_mode):
    if journal_mode is None:
        return
    if journal_mode not in JOURNAL_MODES:
        raise ValueError(f'journal_mode must be one of {JOURNAL_MODES}')
    if _user_objects(db):
        actual = db.execute('PRAGMA journal_mode').fetchone()[0]
        if actual != journal_mode:
            raise MigrationError(f'database uses journal mode {actual}; the runner does not switch an existing database')
        return
    try:
        actual = db.execute(f'PRAGMA journal_mode={journal_mode}').fetchone()[0]
    except sqlite3.OperationalError as e:
        raise MigrationLocked('another process holds the database; retry once it has finished') from e
    if actual != journal_mode:
        raise MigrationError(f'could not set journal mode {journal_mode} (got {actual})')


def migrate(path, profile, *, app_version, backup_dir=None, target=None, manifest=MANIFEST, commit_timeout=5.0,
            journal_mode=None, backup_keep=None, backup_recipient=None, gnupg_home=None):
    """Apply pending migrations; returns {'from', 'to', 'applied', 'backup', 'pruned'}."""
    if backup_keep is not None and backup_keep < 1:
        raise MigrationError('backup_keep must be at least 1')
    db = _connect(path)
    try:
        _journal(db, journal_mode)
        durability.require_synchronous(db)  # reapply after journal selection, before BEGIN
        _begin(db)
        try:
            _, current = inspect(db, profile, manifest)
            pending = _pending(profile, manifest, current, target)
            result = {'from': current, 'to': current, 'applied': [], 'backup': None, 'pruned': []}
            if not pending:
                db.execute('ROLLBACK')
                return result
            if current:
                if backup_dir is None:
                    raise MigrationError('upgrade of a non-empty database requires backup_dir')
                result['backup'] = _backup(path, backup_dir, current, backup_recipient, gnupg_home)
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
            if result['backup'] and backup_keep:
                result['pruned'] = rotate(backup_dir, Path(path).stem, backup_keep)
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
    parser.add_argument('--journal-mode', choices=JOURNAL_MODES, help='journal mode set at clean install, checked afterwards')
    parser.add_argument('--backup-keep', type=int, help='keep the newest N backups of this database, delete older ones')
    parser.add_argument('--backup-recipient', help='encrypt backups to this OpenPGP fingerprint')
    parser.add_argument('--gnupg-home', help='public-only keyring holding --backup-recipient')
    parser.add_argument('--plan', action='store_true', help='list pending migrations without writing')
    args = parser.parse_args(argv)
    try:
        if args.plan:
            for m in plan(args.database, args.profile, args.target):
                print(f'{m.version:04d} {m.name} {m.checksum(args.profile)}')
            return 0
        r = migrate(args.database, args.profile, app_version=args.app_version, backup_dir=args.backup_dir, target=args.target,
                    journal_mode=args.journal_mode, backup_keep=args.backup_keep,
                    backup_recipient=args.backup_recipient, gnupg_home=args.gnupg_home)
        print(f"version {r['from']} -> {r['to']}; applied {r['applied'] or 'nothing'}; backup {r['backup'] or 'none'}; "
              f"pruned {len(r['pruned'])}")
        return 0
    except MigrationError as e:
        print(f'refused: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
