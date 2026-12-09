"""Local restore exercise on the two exact DB06 tables, not full migration or QEMU."""
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import db06_sql_contract as contract
from db06_migration_matrix import restore_copy, digest, require


def trial(root, mode, size, boundary):
    root.mkdir()
    path, backup, restored = (root/name for name in ('source.sqlite','backup.sqlite','restored.sqlite'))
    start = time.monotonic_ns()
    with contextlib.closing(contract.connect(path, mode.upper())) as db:
        db.executescript(contract.DDL)
        if mode == 'wal':
            db.execute('PRAGMA wal_autocheckpoint=0')  # fixture only, retain committed WAL pages
        db.execute('BEGIN IMMEDIATE'); contract.pair(db,1); db.execute('COMMIT')
        db.execute('BEGIN IMMEDIATE')
        for i in range(2,size+2):
            contract.pair(db,i)
        if boundary == 'after':
            db.execute('COMMIT')
        expected = [1] if boundary == 'before' else list(range(1,size+2))
        wal_bytes = Path(str(path)+'-wal').stat().st_size if mode=='wal' else None
        if mode=='wal':
            require(wal_bytes>0,'expected nonempty source WAL')
        deadline = time.monotonic()+5
        def progress(status, remaining, total):
            if time.monotonic()>deadline:
                raise TimeoutError('backup exceeded pilot deadline')
        with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as source:
            with contextlib.closing(sqlite3.connect(backup,isolation_level=None)) as out:
                source.backup(out,pages=16,progress=progress,sleep=.01)
                require(out.execute('PRAGMA journal_mode=DELETE').fetchone()[0]=='delete','backup not standalone')
                contract.oracle(out,expected)
        original = restore_copy(backup, restored, mode)
        with contextlib.closing(contract.connect(restored,mode.upper())) as copy:
            contract.oracle(copy,expected)
            copy.execute('BEGIN IMMEDIATE'); contract.pair(copy,100); copy.execute('COMMIT')
        with contextlib.closing(contract.connect(restored,mode.upper())) as copy:
            contract.oracle(copy,expected+[100])
        require(digest(backup)==original,'backup altered')
        require(db.in_transaction==(boundary=='before'),'source transaction state changed')
        if db.in_transaction:
            contract.oracle(db,list(range(1,size+2)))
            db.execute('ROLLBACK')
        contract.oracle(db,expected)
    with contextlib.closing(contract.connect(path,mode.upper())) as db:
        contract.oracle(db,expected)
    return dict(mode=mode,size=size,boundary=boundary,source_wal_bytes=wal_bytes,
                backup_rows=len(expected),elapsed_us=(time.monotonic_ns()-start)//1000,
                isolated_restore=True,source_unchanged=True,backup_unchanged=True,passed=True)


def main():
    records=[]
    with tempfile.TemporaryDirectory(prefix='vl-restore-pilot-') as tmp:
        for repeat in range(3):
            for mode in ('wal','delete'):
                for size in (1,4,8):
                    for boundary in ('before','after'):
                        records.append(dict(repeat=repeat,**trial(Path(tmp)/f'{repeat}-{mode}-{size}-{boundary}',mode,size,boundary)))
    print(json.dumps(dict(sqlite=sqlite3.sqlite_version,scope='two exact DB06 tables and four triggers; not full migrations',records=records),indent=2))


if __name__=='__main__':
    main()
