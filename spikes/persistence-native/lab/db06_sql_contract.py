"""Independent SQL oracle on exact DB06 table/trigger definitions, not native runtime."""
import json
import sqlite3
import tempfile
from pathlib import Path

DDL = '''CREATE TABLE policy_versions (
  policy_id BLOB NOT NULL CHECK(length(policy_id)=16 AND policy_id<>zeroblob(16)),
  version INTEGER NOT NULL CHECK(version>=0),
  kind TEXT NOT NULL CHECK(length(CAST(kind AS BLOB)) BETWEEN 1 AND 512),
  scope_id BLOB NOT NULL CHECK(length(scope_id)=16 AND scope_id<>zeroblob(16)),
  settings TEXT NOT NULL CHECK(json_valid(settings)=1),
  digest BLOB NOT NULL CHECK(length(digest)=32),
  created_at INTEGER NOT NULL,
  PRIMARY KEY(policy_id,version)
) STRICT;
CREATE TRIGGER protect_policy_versions_update BEFORE UPDATE ON policy_versions BEGIN SELECT RAISE(ABORT,'immutable record'); END;
CREATE TRIGGER protect_policy_versions_delete BEFORE DELETE ON policy_versions BEGIN SELECT RAISE(ABORT,'immutable record'); END;
CREATE TABLE asset_objects (
 sha256 BLOB NOT NULL PRIMARY KEY CHECK(length(sha256)=32),
 byte_size INTEGER NOT NULL CHECK(byte_size>=0), verified_at INTEGER NOT NULL
) STRICT;
CREATE TRIGGER asset_no_update BEFORE UPDATE ON asset_objects BEGIN SELECT RAISE(ABORT,'immutable asset'); END;
CREATE TRIGGER asset_no_delete BEFORE DELETE ON asset_objects BEGIN SELECT RAISE(ABORT,'GC not enabled'); END;'''


def connect(path, mode):
    db = sqlite3.connect(path, isolation_level=None, timeout=2)
    assert db.execute('PRAGMA journal_mode='+mode).fetchone()[0] == mode.lower()
    db.execute('PRAGMA synchronous='+('FULL' if mode=='WAL' else 'EXTRA'))
    assert db.execute('PRAGMA synchronous').fetchone()[0] == (2 if mode=='WAL' else 3)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    return db


def pair(db, i):
    db.execute('INSERT INTO asset_objects VALUES(?,4096,1)', (bytes([i])*32,))
    db.execute('INSERT INTO policy_versions VALUES(?,1,\'contract\',?,?,?,1)',
               (bytes([i])*16, b's'*16, json.dumps({'id': i}), b'd'*32))


def oracle(db, ids):
    assets = [(bytes([i])*32,4096,1) for i in sorted(ids)]
    policies = [(bytes([i])*16,1,'contract',b's'*16,json.dumps({'id': i}),b'd'*32,1) for i in sorted(ids)]
    assert db.execute('SELECT * FROM asset_objects ORDER BY sha256').fetchall() == assets
    assert db.execute('SELECT * FROM policy_versions ORDER BY policy_id').fetchall() == policies
    assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    assert not db.execute('PRAGMA foreign_key_check').fetchall()


def fail(db, kind):
    if kind=='duplicate_asset':
        db.execute('INSERT INTO asset_objects VALUES(?,4096,1)',(b'\x01'*32,))
    elif kind=='duplicate_policy':
        db.execute('INSERT INTO policy_versions SELECT * FROM policy_versions WHERE policy_id=?',(b'\x01'*16,))
    elif kind=='bad_json':
        db.execute('INSERT INTO policy_versions VALUES(?,1,\'contract\',?,?,?,1)',(b'z'*16,b's'*16,'{',b'd'*32))
    elif kind=='bad_hash':
        db.execute('INSERT INTO asset_objects VALUES(?,4096,1)',(b'x',))
    elif kind=='asset_update':
        db.execute('UPDATE asset_objects SET byte_size=2 WHERE sha256=?',(b'\x01'*32,))
    elif kind=='asset_delete':
        db.execute('DELETE FROM asset_objects WHERE sha256=?',(b'\x01'*32,))
    elif kind=='policy_update':
        db.execute('UPDATE policy_versions SET settings=\'{}\' WHERE policy_id=?',(b'\x01'*16,))
    elif kind=='policy_delete':
        db.execute('DELETE FROM policy_versions WHERE policy_id=?',(b'\x01'*16,))
    else:
        raise ValueError(kind)


def trial(path, mode, size, kind):
    db = connect(path, mode)
    db.executescript(DDL)
    db.execute('BEGIN IMMEDIATE'); pair(db,1); db.execute('COMMIT')
    ids = list(range(1,size+2))
    reader = connect(path,mode) if mode=='WAL' else None
    if reader:
        reader.execute('BEGIN'); oracle(reader,[1])
    db.execute('BEGIN IMMEDIATE')
    for i in ids[1:]: pair(db,i)
    db.execute('COMMIT')
    if reader:
        oracle(reader,[1]); reader.execute('COMMIT'); oracle(reader,ids); reader.close()
    oracle(db,ids)
    db.execute('BEGIN IMMEDIATE'); pair(db,99)
    try:
        fail(db,kind)
    except sqlite3.IntegrityError as e:
        code = e.sqlite_errorname
        assert db.in_transaction
        # ABORT did not roll back earlier SQL statements in this transaction.
        oracle(db,ids+[99])
        db.execute('ROLLBACK')
    else:
        raise AssertionError('expected constraint failure')
    assert not db.in_transaction
    oracle(db,ids); db.close()
    db = connect(path,mode); oracle(db,ids)
    db.execute('BEGIN IMMEDIATE'); pair(db,100); db.execute('COMMIT'); db.close()
    db = connect(path,mode); oracle(db,ids+[100]); db.close()
    return dict(mode=mode,size=size,fault=kind,sqlite_error=code,snapshot=mode=='WAL',passed=True)


def main():
    faults = ('duplicate_asset','duplicate_policy','bad_json','bad_hash','asset_update','asset_delete','policy_update','policy_delete')
    results = []
    with tempfile.TemporaryDirectory(prefix='vl-ddl-contract-') as tmp:
        for mode in ('WAL','DELETE'):
            for size in (1,4,8):
                for kind in faults:
                    results.append(trial(Path(tmp)/f'{mode}-{size}-{kind}.sqlite',mode,size,kind))
    print(json.dumps(dict(sqlite=sqlite3.sqlite_version,scope='two exact DB06 tables and four triggers only',records=results),indent=2))


if __name__ == '__main__':
    main()
