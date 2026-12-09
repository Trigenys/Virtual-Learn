"""Produce disposable independent clean and upgraded DB-06 fixtures for Rust tests.
Run with exact DB-06 checkout first on PYTHONPATH; never point at an installation.
"""
import os
import sys
import csv
import subprocess
from pathlib import Path
import sqlite3
from contextlib import closing
import migration_runner as runner

assert sys.argv[1:] in ([],["--defer-upgrade"])
defer_upgrade = sys.argv[1:] == ["--defer-upgrade"]
root=Path(os.environ["VL_DB06_FIXTURES"])
assert root.is_absolute() and not root.exists()
root.mkdir(mode=0o700)
def private_fixture(path):
    if os.name!="nt":
        return
    who=subprocess.check_output(["whoami","/user","/fo","csv","/nh"],text=True)
    sid=next(csv.reader(who.splitlines()))[1]
    subprocess.run(["icacls",str(path),"/reset"],check=True,capture_output=True)
    subprocess.run(["icacls",str(path),"/inheritance:r","/grant:r",f"*{sid}:(OI)(CI)F",
                    "*S-1-5-18:(OI)(CI)F","*S-1-5-32-544:(OI)(CI)F"],check=True,capture_output=True)

for profile in ("A","S","T"):
    for journal in ("wal","delete"):
        case=root / f"{profile}-{journal}"
        case.mkdir(mode=0o700)
        private_fixture(case)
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
        if defer_upgrade:
            runner.migrate(case/"reference-v1.sqlite",profile,app_version="native-fixture",target=1,journal_mode=journal)
            print(f"DB-06 maintenance fixture {profile}/{journal} v1 + independent v9: PASS")
            continue
        result=runner.migrate(candidate,profile,app_version="native-fixture",backup_dir=case/"backups")
        assert result["to"]==runner.steps(profile)[-1].version==9
        assert Path(result["backup"]).is_file()
        with closing(sqlite3.connect(reference)) as db, closing(sqlite3.connect(candidate)) as actual:
            assert runner.inspect(db,profile)==runner.inspect(actual,profile)
            assert runner.schema_fingerprint(db)==runner.schema_fingerprint(actual)
        print(f"DB-06 fixture {profile}/{journal} v1 -> v9: PASS")
