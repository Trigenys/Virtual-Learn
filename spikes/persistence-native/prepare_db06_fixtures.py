"""Produce disposable independent clean and upgraded DB-06 fixtures for Rust tests.
Run with exact DB-06 checkout first on PYTHONPATH; never point at an installation.
"""
import os
from pathlib import Path
import sqlite3
from contextlib import closing
import migration_runner as runner

root=Path(os.environ["VL_DB06_FIXTURES"])
assert root.is_absolute() and not root.exists()
root.mkdir(mode=0o700)
for profile in ("A","S","T"):
    for journal in ("wal","delete"):
        case=root / f"{profile}-{journal}"
        case.mkdir(mode=0o700)
        marker=case/".virtual-learn-owner.lock"
        marker.write_bytes(b"0")
        marker.chmod(0o600)
        candidate=case/"candidate.sqlite"
        reference=case/"reference.sqlite"
        runner.migrate(reference,profile,app_version="native-fixture",journal_mode=journal)
        runner.migrate(candidate,profile,app_version="native-fixture",target=1,journal_mode=journal)
        with closing(sqlite3.connect(candidate,autocommit=True)) as db:
            db.execute("INSERT INTO policy_versions VALUES (?,?,?,?,?,?,?)",
                       (b"p"*16,1,"fixture",b"s"*16,"{}",b"d"*32,1))
        result=runner.migrate(candidate,profile,app_version="native-fixture",backup_dir=case/"backups")
        assert result["to"]==runner.steps(profile)[-1].version==9
        assert Path(result["backup"]).is_file()
        with closing(sqlite3.connect(reference)) as db, closing(sqlite3.connect(candidate)) as actual:
            assert runner.inspect(db,profile)==runner.inspect(actual,profile)
            assert runner.schema_fingerprint(db)==runner.schema_fingerprint(actual)
        print(f"DB-06 fixture {profile}/{journal} v1 -> v9: PASS")
