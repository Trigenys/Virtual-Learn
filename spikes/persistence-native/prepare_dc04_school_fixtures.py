"""DC04 test-only school fixtures; reuse the DB06 reference's canonical helpers."""
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from test_core import uid
from test_profiles import Profiles

root = Path(os.environ["VL_DB06_FIXTURES"])
assert root.is_absolute() and root.is_dir()
helpers = Profiles()
for profile in ("S", "T"):
    for journal in ("wal", "delete"):
        case = root / f"{profile}-{journal}"
        assert case.is_dir() and (case / "candidate.sqlite").is_file()
        marker = case / "dc04-session.bin"
        assert not marker.exists()
        with closing(sqlite3.connect(case / "candidate.sqlite")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA recursive_triggers=ON")
            assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
            assert db.execute("PRAGMA recursive_triggers").fetchone() == (1,)
            assert db.execute("PRAGMA user_version").fetchone() == (9,)
            assert db.execute("PRAGMA journal_mode").fetchone() == (journal,)
            roster = helpers.roster(db) if profile == "T" else {
                field: uid() for field in ("school", "year", "room", "teacher")
            }
            session, _ = helpers.context(db, roster)
            db.commit()
            assert db.execute("SELECT lock_version FROM lab_sessions WHERE session_id=?", (session,)).fetchone() == (0,)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert len(session) == 16
        with marker.open("xb") as stream:
            stream.write(session)
        print(f"DC04 fixture {profile}/{journal}: PASS")
