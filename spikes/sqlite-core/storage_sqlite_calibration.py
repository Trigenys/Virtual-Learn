"""ST-08 descriptive calibration on the pack registry SQL schema.

Direct fixture SQL mirrors Packs.stage; no ZIP, CAS, TUF or VFS quota claim.
Run in disposable private databases only. Report sampled logical file sizes.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import platform
import re
import sqlite3
import tempfile
from contextlib import closing

HERE = Path(__file__).resolve().parent
PATTERNS = ((1, 1), (32, 32), (256, 1000))
MODES = ('DELETE', 'WAL', 'WAL-reader')


def schema(root):
    core = (root / '001_autonomous_core.sql').read_text(encoding='utf-8')
    release = re.search(r'CREATE TABLE content_releases \([\s\S]*?\) STRICT;', core).group()
    return [release] + [(root / n).read_text(encoding='utf-8') for n in
                        ('013_asset_registry.sql', '014_pack_lifecycle.sql')]


def sizes(path):
    def size(suffix):
        p = path.with_name(path.name + suffix)
        return p.stat().st_size if p.exists() else 0
    return dict(db=size(''), wal=size('-wal'), journal=size('-journal') + size('-shm'))


def fixture(db, serial, unique, refs, sample=lambda: None):
    rid = serial.to_bytes(16, 'big')
    code = 'calibration'
    assets = [dict(sha256=hashlib.sha256(f'{serial}:{i % unique}'.encode()).hexdigest(),
                   size=64, purpose=f'asset-{i:04d}', media_type='application/octet-stream')
              for i in range(refs)]
    raw = json.dumps(dict(v=1, pack=code, version=str(serial), platform='win-x64',
                          sequence=serial, assets=assets, dependencies=[]),
                     separators=(',', ':')).encode()
    assert len(raw) <= 262144
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute("INSERT INTO content_releases VALUES(?,?,?,?,?,1,'verified')",
                   (rid, code, str(serial), hashlib.sha256(raw).digest(), hashlib.sha256(b'[]').digest()))
        db.execute('INSERT INTO pack_manifests VALUES(?,?,?,?,?)', (rid, code, 'win-x64', serial, raw))
        sample()
        for i, a in enumerate(assets):
            digest = bytes.fromhex(a['sha256'])
            db.execute('INSERT INTO asset_objects VALUES(?,?,?) ON CONFLICT(sha256) DO NOTHING', (digest, 64, serial))
            db.execute('INSERT INTO pack_asset_references VALUES(?,?,?)', (rid, digest, a['purpose']))
            if i % 16 == 15:
                sample()
        db.execute("INSERT INTO installed_packs VALUES(?,?,?,?,'verified',NULL)", (rid, rid, code, 'win-x64'))
        db.execute("INSERT INTO installation_operations VALUES(?,?,'verified',?)", (rid, rid, serial))
        sample()
        db.commit()
        sample()
    except BaseException:
        db.rollback()
        raise
    return len(raw)


def run_case(scripts, page, mode, history, unique, refs, repeat):
    with tempfile.TemporaryDirectory(prefix='vl-st08-sql-') as tmp:
        path = Path(tmp) / 'pack.db'
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute(f'PRAGMA page_size={page}')
            journal = mode.split('-')[0]
            assert db.execute(f'PRAGMA journal_mode={journal}').fetchone()[0] == journal.lower()
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA recursive_triggers=ON')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('PRAGMA cache_size=32')
            if journal == 'WAL':
                db.execute('PRAGMA wal_autocheckpoint=0')
            for sql in scripts:
                db.executescript(sql)
            for serial in range(1, history + 1):
                fixture(db, serial, 8, 8)
            if journal == 'WAL':
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            with closing(sqlite3.connect(path, isolation_level=None)) as reader:
                if mode == 'WAL-reader':
                    reader.execute('BEGIN')
                    assert reader.execute('SELECT count(*) FROM installed_packs').fetchone()[0] == history
                before = sizes(path)
                samples = [before]
                manifest_bytes = fixture(db, history + 1, unique, refs, lambda: samples.append(sizes(path)))
                committed = sizes(path)
                checkpoint = None
                if journal == 'WAL':
                    checkpoint = db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone()
                    samples.append(sizes(path))
                if mode == 'WAL-reader':
                    assert reader.execute('SELECT count(*) FROM installed_packs').fetchone()[0] == history
                    reader.rollback()
                if journal == 'WAL':
                    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                    samples.append(sizes(path))
                assert db.execute('SELECT count(*) FROM installed_packs').fetchone()[0] == history + 1
                assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
                assert not db.execute('PRAGMA foreign_key_check').fetchall()
                growth = {k: max(0, max(s[k] for s in samples) - before[k]) for k in before}
                return dict(page=page, mode=mode, history=history, unique=unique, refs=refs,
                            repeat=repeat, manifest_bytes=manifest_bytes, before=before,
                            committed=committed, growth=growth, samples=len(samples),
                            checkpoint=checkpoint)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--schema-dir', type=Path, default=HERE)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    scripts = schema(args.schema_dir)
    rows = [run_case(scripts, page, mode, history, *pattern, repeat)
            for page, mode, history, pattern, repeat in itertools.product(
                (1024, 4096), MODES, (0, 32), PATTERNS, (1, 2))]
    result = dict(schema='vl-st08-sql-calibration/1', sqlite=sqlite3.sqlite_version,
                  python=platform.python_version(), platform=platform.platform(),
                  ddl_sha256=[hashlib.sha256(s.encode()).hexdigest() for s in scripts],
                  cases=rows, scope='sampled logical growth; not hard bounds or physical peaks')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    for mode in MODES:
        subset = [r for r in rows if r['mode'] == mode]
        print(mode, len(subset), {k: max(r['growth'][k] for r in subset) for k in ('db','wal','journal')})


if __name__ == '__main__':
    main()
