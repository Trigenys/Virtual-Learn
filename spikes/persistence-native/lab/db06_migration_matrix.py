"""Disposable clean/upgrade/backup parity matrix for the exact DB06 reference.
Usage: python -B db06_migration_matrix.py /path/to/pinned/spikes/sqlite-core
No network, installation discovery or writes to the source directory.
"""
import argparse
import collections
import contextlib
import hashlib
import json
import shutil
from pathlib import Path
import sqlite3
import sys
import tempfile
import types

REF = 'c9a16a03d26fddfc43736dc021069a18f5ff82cd'
LOCK = {
    '001_autonomous_core.sql': '56f0e0b5f8e006af110bd67951fbe291447d4fce',
    '002_read_models.sql': 'f2db4ac46b98cbd81ad930123df83062a3e2932a',
    '003_exchange_common.sql': '7e654e052d0187177989c0ff57a49aeb272e4f5a',
    '004_exchange_sender.sql': '407f9a1f6189c6947f2b8d52fd2c5c17b74e953e',
    '005_exchange_receiver.sql': 'aa69571214cdb761ff44d39de2a51537557bc1d9',
    '006_school_roster.sql': '40c4103ef81d39ff0e3dfed92063ba5d0972d432',
    '007_teacher_profile_guards.sql': '8c7e224f5b3df6ff8242eced4685735e1bb890ed',
    '008_evaluation.sql': '09d223d86404d744eda6062a3209c7426a8c3c85',
    '009_session_control.sql': '9f5384e9a3bc6deb89d15b1757455a5151041d6a',
    '010_scientific_journal.sql': 'f12413689c0635103544c549c1d96e9b465b15a8',
    '011_interop.sql': '0e648f39ac8fcd0b5ac153fb9fe4fe7511088ea7',
    '012_received_evidence.sql': 'c086ea3f72c6e9b2060b5dea4a3fc7eff896d424',
    '013_asset_registry.sql': 'e1a12d44fe1adbee969b65b1233b7af014ce8777',
    '014_pack_lifecycle.sql': 'd0d4cdc155171237cb137c00e44e98117d3d00c7',
    '015_index_hygiene.sql': 'c22946caf7fe5860783ddaee6a4d48692a9f7317',
    'migration_runner.py': 'c80f2535e47ee5897496e97faec87e931e725f94',
    'profile_schema.py': 'c39a888dfc7cb804ea01c6466bcb5292e98ed5d2',
}
VERSIONS = {'A': (1, 3, 4, 7, 8, 9), 'S': (1, 3, 4, 7, 8, 9),
            'T': (1, 2, 3, 5, 6, 7, 8, 9)}
MODES = ('wal', 'delete')
SEED = (b'p'*16, 1, 'matrix', b's'*16, '{"fixture":true}', b'd'*32, 1)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git_blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode('ascii') + data).hexdigest()


def verified_sources(source, lock=LOCK):
    result = {}
    for name, sha in lock.items():
        path = source / name
        require(path.is_file() and not path.is_symlink(), f'missing or unsafe source: {name}')
        data = path.read_bytes()
        require(git_blob(data) == sha, f'source blob mismatch: {name}')
        result[name] = data
    return result


def load_runner(source, scratch):
    files = verified_sources(source)
    scratch.mkdir(mode=0o700)
    for name, data in files.items():
        (scratch / name).write_bytes(data)
    # Execute only the verified pinned source, not a bytecode cache or arbitrary
    # module resolved from another checkout. profile_schema reads SQL here.
    for name in ('profile_schema', 'migration_runner'):
        module = types.ModuleType(name)
        module.__file__ = str(scratch / (name + '.py'))
        sys.modules[name] = module
        exec(compile(files[name + '.py'], module.__file__, 'exec'), module.__dict__)
    return sys.modules['migration_runner']


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def snapshot(path):
    require(path.is_file(), f'missing database: {path.name}')
    uri = path.resolve().as_uri() + '?mode=ro'
    with contextlib.closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)], 'integrity_check failed')
        require(not db.execute('PRAGMA foreign_key_check').fetchall(), 'foreign_key_check failed')
        schema = tuple(db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                                  "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"))
        tables = {name: collections.Counter(db.execute('SELECT * FROM ' + quote(name)))
                  for typ, name, _, _ in schema if typ == 'table' and name != 'schema_migrations'}
        history = tuple(db.execute('SELECT version,checksum,applied_at,app_version '
                                   'FROM schema_migrations ORDER BY version'))
        return dict(schema=schema, tables=tables, history=history,
                    user_version=db.execute('PRAGMA user_version').fetchone()[0],
                    application_id=db.execute('PRAGMA application_id').fetchone()[0],
                    journal=db.execute('PRAGMA journal_mode').fetchone()[0])


def compare(actual, expected, *, history_exact=True, journal_exact=True):
    for key in ('schema', 'tables', 'user_version', 'application_id'):
        require(actual[key] == expected[key], f'state mismatch: {key}')
    history = lambda s: s['history'] if history_exact else tuple(r[:2] for r in s['history'])
    require(history(actual) == history(expected), 'state mismatch: history')
    if journal_exact:
        require(actual['journal'] == expected['journal'], 'state mismatch: journal')


def check_version(state, runner, profile, mode, version):
    expected = tuple(v for v in VERSIONS[profile] if v <= version)
    steps = runner.steps(profile)
    require(tuple(m.version for m in steps) == VERSIONS[profile], 'profile manifest mismatch')
    require(state['user_version'] == version, 'user_version mismatch')
    require(state['application_id'] == int.from_bytes(b'VL\0' + profile.encode(), 'big'), 'profile identity mismatch')
    require(state['journal'] == mode, 'journal mismatch')
    require(tuple(r[0] for r in state['history']) == expected, 'history versions mismatch')
    checksums = {m.version: hashlib.sha256(m.sql(profile).encode('utf-8')).hexdigest() for m in steps}
    require(all(r[1] == checksums[r[0]] for r in state['history']), 'history checksum mismatch')
    require(all(r[2] > 0 and r[3] == 'matrix' for r in state['history']), 'history metadata mismatch')
    require(state['tables']['policy_versions'][SEED] == 1, 'seed missing')


def seed(path):
    with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA recursive_triggers=ON')
        db.execute('INSERT INTO policy_versions VALUES(?,?,?,?,?,?,?)', SEED)


def no_op(runner, path, profile, mode, expected):
    result = runner.migrate(path, profile, app_version='matrix', journal_mode=mode)
    require(result['from'] == result['to'] == 9 and result['applied'] == []
            and result['backup'] is None, 'non-idempotent migration')
    compare(snapshot(path), expected)


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def restore_copy(backup, destination, mode):
    """Restore a closed standalone backup into a NEW disposable database only."""
    require(mode in MODES, 'unknown restored journal mode')
    require(backup.is_file() and not backup.is_symlink(), 'invalid backup source')
    require(not any(Path(str(backup)+s).exists() for s in ('-wal','-shm','-journal')),
            'backup has sidecars')
    require(not any(Path(str(destination)+s).exists() for s in ('-wal','-shm','-journal')),
            'destination has sidecars')
    original = digest(backup)
    with backup.open('rb') as src, destination.open('xb') as out:
        shutil.copyfileobj(src, out)
    require(digest(destination) == original, 'restore copy digest mismatch')
    with contextlib.closing(sqlite3.connect(destination, isolation_level=None)) as db:
        require(db.execute('PRAGMA journal_mode='+mode).fetchone()[0] == mode,
                'restore journal mode mismatch')
        db.execute('PRAGMA synchronous='+('FULL' if mode=='wal' else 'EXTRA'))
        require(db.execute('PRAGMA synchronous').fetchone()[0] == (2 if mode=='wal' else 3),
                'restore connection synchronous mismatch')
        require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)], 'restored integrity failed')
        require(not db.execute('PRAGMA foreign_key_check').fetchall(), 'restored foreign keys failed')
    require(digest(backup) == original, 'backup modified during restore')
    return original


def verify_restore(runner, case, backup, before, after, profile, mode, version):
    restore_dir = case / 'restore'
    restore_dir.mkdir(mode=0o700)
    restored = restore_dir / 'restored.sqlite'
    original = restore_copy(backup, restored, mode)
    compare(snapshot(restored), before)
    result = runner.migrate(restored, profile, app_version='matrix',
                            backup_dir=restore_dir/'backups', journal_mode=mode)
    require(result['from'] == version and result['to'] == 9 and
            tuple(result['applied']) == tuple(v for v in VERSIONS[profile] if v > version),
            'restored upgrade result mismatch')
    final = snapshot(restored)
    check_version(final, runner, profile, mode, 9)
    compare(final, after, history_exact=False)
    no_op(runner, restored, profile, mode, final)
    # Prove a new application-level write is possible on the restored copy.
    extra = (b'r'*16, 1, 'matrix-restore', b's'*16, '{"restored":true}', b'd'*32, 1)
    with contextlib.closing(sqlite3.connect(restored, isolation_level=None)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA recursive_triggers=ON')
        db.execute('PRAGMA synchronous='+('FULL' if mode=='wal' else 'EXTRA'))
        db.execute('INSERT INTO policy_versions VALUES(?,?,?,?,?,?,?)', extra)
    final['tables']['policy_versions'][extra] += 1
    compare(snapshot(restored), final)
    require(digest(backup) == original, 'original backup modified after restored upgrade')
    compare(snapshot(case/'candidate.sqlite'), after)


def case_matrix(runner, work):
    records = []
    for profile, versions in VERSIONS.items():
        for mode in MODES:
            clean = work / f'{profile}-{mode}-clean.sqlite'
            result = runner.migrate(clean, profile, app_version='matrix', journal_mode=mode)
            require(result['from'] == 0 and result['to'] == 9 and tuple(result['applied']) == versions,
                    'clean migration result mismatch')
            require(result['backup'] is None, 'unexpected clean backup')
            seed(clean)
            expected = snapshot(clean)
            check_version(expected, runner, profile, mode, 9)
            no_op(runner, clean, profile, mode, expected)
            records.append(dict(profile=profile, journal=mode, start=0, end=9,
                                schema_objects=len(expected['schema']), tables=len(expected['tables']),
                                idempotent=True, backup_verified=None, restore_verified=None, passed=True))
            for version in versions[:-1]:
                case = work / f'{profile}-{mode}-{version}'
                case.mkdir()
                path = case / 'candidate.sqlite'
                runner.migrate(path, profile, app_version='matrix', target=version, journal_mode=mode)
                seed(path)
                before = snapshot(path)
                check_version(before, runner, profile, mode, version)
                result = runner.migrate(path, profile, app_version='matrix', backup_dir=case/'backups',
                                        journal_mode=mode)
                require(result['from'] == version and result['to'] == 9 and
                        tuple(result['applied']) == tuple(v for v in versions if v > version),
                        'upgrade result mismatch')
                require(result['backup'] is not None, 'missing migration backup')
                backup = Path(result['backup'])
                require(backup.parent.resolve() == (case/'backups').resolve(), 'unexpected backup location')
                saved = snapshot(backup)
                require(saved['journal'] == 'delete', 'backup not self-contained DELETE')
                require(not any(Path(str(backup)+s).exists() for s in ('-wal','-shm','-journal')),
                        'unexpected backup sidecar')
                compare(saved, before, journal_exact=False)
                after = snapshot(path)
                check_version(after, runner, profile, mode, 9)
                compare(after, expected, history_exact=False)
                no_op(runner, path, profile, mode, after)
                verify_restore(runner, case, backup, before, after, profile, mode, version)
                records.append(dict(profile=profile, journal=mode, start=version, end=9,
                                    schema_objects=len(after['schema']), tables=len(after['tables']),
                                    idempotent=True, backup_verified=True, restore_verified=True, passed=True))
    require(len(records) == 40 and sum(r['backup_verified'] is True for r in records) == 34,
            'incomplete case matrix')
    require(sum(r['restore_verified'] is True for r in records) == 34, 'incomplete restore matrix')
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='exact pinned spikes/sqlite-core directory')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='vl-db06-matrix-') as tmp:
        root = Path(tmp)
        runner = load_runner(args.source.resolve(), root/'source')
        work = root/'cases'; work.mkdir(mode=0o700)
        records = case_matrix(runner, work)
    print(json.dumps(dict(reference=REF, source_blobs=LOCK, sqlite=sqlite3.sqlite_version,
                          scope='full pinned Python migration runner; not Rust/QEMU', records=records),
                     indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
