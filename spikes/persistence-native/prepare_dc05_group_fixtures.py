"""DC05 independent group fixtures; reuse the DB06 school helpers."""
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from test_core import uid
from test_profiles import Profiles

root = Path(os.environ["VL_DB06_FIXTURES"])
assert root.is_absolute() and root.is_dir()
helpers = Profiles()
for profile in ("A", "S", "T"):
    for journal in ("wal", "delete"):
        case = root / f"{profile}-{journal}"
        assert case.is_dir() and (case / "candidate.sqlite").is_file()
        group_marker = case / "dc05-group.bin"
        invalid_marker = case / "dc05-invalid-group.bin"
        lost_marker = case / "dc05-lost-receipt-group.bin"
        assert not group_marker.exists() and not invalid_marker.exists() and not lost_marker.exists()
        with closing(sqlite3.connect(case / "candidate.sqlite")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA recursive_triggers=ON")
            assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
            assert db.execute("PRAGMA recursive_triggers").fetchone() == (1,)
            if profile == "A":
                session = bytes([0x71]) * 16
                group = uid()
                helpers.put(db, "lab_sessions", session_id=session, mode="autonomous",
                            status="draft", policy_id=b"p"*16, policy_version=1)
                helpers.put(db, "session_groups", group_id=group, session_id=session, label="synthetic")
            else:
                session = (case / "dc04-session.bin").read_bytes()
                group, = db.execute("SELECT group_id FROM session_groups WHERE session_id=?", (session,)).fetchone()
            if profile == "T":
                # Reuse the valid classroom fixture roster; add a second eligible enrollment.
                student, enrollment, org, school, room, year = db.execute(
                    "SELECT e.student_id,e.enrollment_id,e.org_id,e.school_id,e.classroom_id,e.year_id "
                    "FROM enrollments e JOIN lab_sessions s ON s.school_id=e.school_id "
                    "AND s.classroom_id=e.classroom_id AND s.year_id=e.year_id WHERE s.session_id=?",
                    (session,)).fetchone()
                helpers.member(db, group, student_id=student, enrollment_id=enrollment)
                student2, enrollment2 = uid(), uid()
                helpers.put(db, "students", student_id=student2, org_id=org,
                            display_name="synthetic 2", status="active")
                helpers.put(db, "enrollments", enrollment_id=enrollment2, student_id=student2,
                            org_id=org, classroom_id=room, school_id=school, year_id=year,
                            starts_at=0, status="active")
                helpers.member(db, group, 1, student_id=student2, enrollment_id=enrollment2)
            else:
                helpers.member(db, group)
                helpers.member(db, group, 1)
            # Separate group for the discarded-receipt case; reuse the existing
            # eligible membership fixture, with fresh row IDs (unique per group).
            lost = uid()
            helpers.put(db, "session_groups", group_id=lost, session_id=session, label="lost receipt synthetic")
            if profile == "T":
                helpers.member(db, lost, student_id=student, enrollment_id=enrollment)
                helpers.member(db, lost, 1, student_id=student2, enrollment_id=enrollment2)
            else:
                helpers.member(db, lost)
                helpers.member(db, lost, 1)
            invalid = uid()
            helpers.put(db, "session_groups", group_id=invalid, session_id=session, label="empty synthetic")
            db.commit()
            assert db.execute("SELECT count(*) FROM session_group_members WHERE group_id=?", (group,)).fetchone() == (2,)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        with group_marker.open("xb") as stream:
            stream.write(group)
        with invalid_marker.open("xb") as stream:
            stream.write(invalid)
        with lost_marker.open("xb") as stream:
            stream.write(lost)
        print(f"DC05 group fixture {profile}/{journal}: PASS")
