"""DT-02: clean install, A/S/T upgrades, older data, interruption, checksum drift, recovery."""
from pathlib import Path
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import migration_runner as mr
import profile_schema as ps

HERE = Path(__file__).parent
LATEST = mr.MANIFEST[-1].version
PRE_ASSETS = 6  # last version before 013/014: composition documented in the physical model
COUNTS = {  # (tables, views) without schema_migrations
    PRE_ASSETS: {'A': (34, 6), 'S': (30, 5), 'T': (42, 11)},
    LATEST: {'A': (40, 7), 'S': (36, 6), 'T': (48, 12)},
}
WS = bytes(range(1, 17))
INST = bytes(range(17, 33))


def counts(path):
    db = sqlite3.connect(path)
    try:
        return tuple(db.execute(
            "SELECT count(*) FROM sqlite_schema WHERE type=? AND name NOT LIKE 'sqlite_%' AND name<>'schema_migrations'",
            (t,)).fetchone()[0] for t in ('table', 'view'))
    finally:
        db.close()


def fingerprint(path):
    db = sqlite3.connect(path)
    try:
        return mr.schema_fingerprint(db)
    finally:
        db.close()


def state(path):
    db = sqlite3.connect(path)
    try:
        return (db.execute('PRAGMA user_version').fetchone()[0],
                db.execute('SELECT version, checksum, app_version FROM schema_migrations ORDER BY version').fetchall(),
                fingerprint(path))
    finally:
        db.close()


class Migrations(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='vl-mig-'))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.bk = self.dir / 'backups'

    def path(self, name):
        return str(self.dir / f'{name}.db')

    def seed(self, path):
        db = sqlite3.connect(path)
        with db:
            db.execute("INSERT INTO workstations VALUES (?,?,NULL,'active')", (WS, INST))
        db.close()

    def rows(self, path):
        db = sqlite3.connect(path)
        try:
            return db.execute('SELECT workstation_id, installation_id, status FROM workstations').fetchall()
        finally:
            db.close()

    # clean install and composition -------------------------------------------------

    def test_clean_install_matches_documented_composition(self):
        for p in mr.PROFILES:
            for version, expected in COUNTS.items():
                with self.subTest(profile=p, version=version):
                    f = self.path(f'{p}{version}')
                    r = mr.migrate(f, p, app_version='0.1.0', target=version)
                    last = max(m.version for m in mr.steps(p) if m.version <= version)
                    self.assertEqual((r['from'], r['to'], r['backup']), (0, last, None))
                    self.assertEqual(counts(f), expected[p])
                    db = sqlite3.connect(f)
                    self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
                    self.assertEqual(db.execute('PRAGMA application_id').fetchone()[0], mr.APPLICATION_ID[p])
                    applied = [v for v, *_ in db.execute('SELECT version FROM schema_migrations ORDER BY version')]
                    db.close()
                    self.assertEqual(applied, [m.version for m in mr.steps(p) if m.version <= version])

    def test_rerun_is_a_zero_write_noop(self):
        f = self.path('A')
        mr.migrate(f, 'A', app_version='0.1.0')
        before = Path(f).read_bytes()
        r = mr.migrate(f, 'A', app_version='0.2.0', backup_dir=self.bk)
        self.assertEqual((r['applied'], r['backup']), ([], None))
        self.assertEqual(Path(f).read_bytes(), before)
        self.assertFalse(self.bk.exists())

    def test_install_composition_is_shared_with_profile_schema(self):
        for p in mr.PROFILES:
            with self.subTest(profile=p):
                legacy = self.path(f'legacy{p}')
                db = sqlite3.connect(legacy, isolation_level=None)
                ps.install(db, p)
                db.close()
                managed = self.path(f'managed{p}')
                mr.migrate(managed, p, app_version='0.1.0', target=1)
                self.assertEqual(fingerprint(legacy), fingerprint(managed))

    # upgrades ------------------------------------------------------------------------

    def test_upgrade_preserves_older_data_and_equals_clean_install(self):
        for p in mr.PROFILES:
            with self.subTest(profile=p):
                old = self.path(f'old{p}')
                mr.migrate(old, p, app_version='0.1.0', target=PRE_ASSETS)
                self.seed(old)
                r = mr.migrate(old, p, app_version='0.2.0', backup_dir=self.bk / p)
                self.assertEqual(r['applied'], [7, 8])
                self.assertEqual(self.rows(old), [(WS, INST, 'active')])
                clean = self.path(f'clean{p}')
                mr.migrate(clean, p, app_version='0.2.0')
                self.assertEqual(fingerprint(old), fingerprint(clean))
                self.assertEqual(counts(old), COUNTS[LATEST][p])
                versions = state(old)[1]
                self.assertEqual({v: a for v, _, a in versions}[1], '0.1.0')
                self.assertEqual({v: a for v, _, a in versions}[8], '0.2.0')

    def test_step_by_step_upgrade_through_every_version(self):
        for p in mr.PROFILES:
            with self.subTest(profile=p):
                f = self.path(f'step{p}')
                for m in mr.steps(p):
                    r = mr.migrate(f, p, app_version=f'0.{m.version}.0', backup_dir=self.bk / p, target=m.version)
                    self.assertEqual(r['applied'], [m.version])
                    if m.version == 1:
                        self.seed(f)
                clean = self.path(f'clean{p}')
                mr.migrate(clean, p, app_version='1.0.0')
                self.assertEqual(fingerprint(f), fingerprint(clean))
                self.assertEqual(self.rows(f), [(WS, INST, 'active')])

    def test_upgrade_requires_backup_and_backup_restores(self):
        f = self.path('S')
        mr.migrate(f, 'S', app_version='0.1.0', target=PRE_ASSETS)
        self.seed(f)
        before = Path(f).read_bytes()
        with self.assertRaisesRegex(mr.MigrationError, 'requires backup_dir'):
            mr.migrate(f, 'S', app_version='0.2.0')
        self.assertEqual(Path(f).read_bytes(), before)
        r = mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk)
        backup = Path(r['backup'])
        self.assertTrue(backup.name.startswith('S.v4.'))
        self.assertEqual(state(str(backup))[0], 4)
        self.assertEqual(self.rows(str(backup)), [(WS, INST, 'active')])
        restored = self.path('restored')
        src, dst = sqlite3.connect(backup), sqlite3.connect(restored)
        src.backup(dst)
        src.close(); dst.close()
        mr.migrate(restored, 'S', app_version='0.2.0', backup_dir=self.bk / 'again')
        self.assertEqual(state(restored)[2], state(f)[2])
        self.assertEqual(self.rows(restored), [(WS, INST, 'active')])

    # failure and recovery -------------------------------------------------------------

    def broken_manifest(self):
        return mr.MANIFEST + (mr.Migration(LATEST + 1, 'broken', frozenset(mr.PROFILES),
                                           lambda p: ['CREATE TABLE broken_step(x INTEGER) STRICT;',
                                                      'INSERT INTO table_that_does_not_exist VALUES (1);']),)

    def test_failed_step_rolls_back_the_whole_run(self):
        f = self.path('T')
        mr.migrate(f, 'T', app_version='0.1.0', target=PRE_ASSETS)
        self.seed(f)
        before = state(f)
        with self.assertRaises(sqlite3.OperationalError):
            mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk, manifest=self.broken_manifest())
        self.assertEqual(state(f), before)
        self.assertEqual(self.rows(f), [(WS, INST, 'active')])
        r = mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk)
        self.assertEqual(r['applied'], [7, 8])

    def test_recovery_after_process_killed_mid_migration(self):
        f = self.path('A')
        mr.migrate(f, 'A', app_version='0.1.0', target=PRE_ASSETS)
        self.seed(f)
        before = state(f)
        child = (
            'import os, sys\n'
            f'sys.path.insert(0, {str(HERE)!r})\n'
            'import migration_runner as mr\n'
            'def crash(p):\n'
            '    os._exit(3)\n'
            'm = mr.MANIFEST + (mr.Migration(9, "crash", frozenset(mr.PROFILES), crash),)\n'
            f'mr.migrate({f!r}, "A", app_version="0.2.0", backup_dir={str(self.bk)!r}, manifest=m)\n'
        )
        done = subprocess.run([sys.executable, '-I', '-c', child], timeout=60)
        self.assertEqual(done.returncode, 3)
        self.assertEqual(state(f), before)
        db = sqlite3.connect(f)
        self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
        db.close()
        r = mr.migrate(f, 'A', app_version='0.2.0', backup_dir=self.bk)
        self.assertEqual((r['from'], r['to']), (4, LATEST))  # A has no T-only steps 5 and 6
        self.assertEqual(self.rows(f), [(WS, INST, 'active')])

    def test_checksum_mismatch_fails_closed(self):
        f = self.path('A')
        mr.migrate(f, 'A', app_version='0.1.0', target=PRE_ASSETS)
        before = Path(f).read_bytes()
        drift = tuple(m if m.version != 3 else mr.Migration(3, m.name, m.profiles,
                                                             lambda p, m=m: m.source(p) + ['CREATE INDEX drift ON workstations(status);'])
                      for m in mr.MANIFEST)
        with self.assertRaisesRegex(mr.ChecksumMismatch, 'version 3'):
            mr.migrate(f, 'A', app_version='0.2.0', backup_dir=self.bk, manifest=drift)
        with self.assertRaises(mr.ChecksumMismatch):
            mr.plan(f, 'A', manifest=drift)
        self.assertEqual(Path(f).read_bytes(), before)
        self.assertFalse(self.bk.exists())

    def test_checksum_ignores_crlf_checkout(self):
        for m in mr.MANIFEST:
            crlf = mr.Migration(m.version, m.name, m.profiles,
                                lambda p, m=m: [s.replace('\n', '\r\n') for s in m.source(p)])
            for p in m.profiles:
                self.assertEqual(crlf.checksum(p), m.checksum(p))

    def test_history_is_append_only(self):
        f = self.path('S')
        mr.migrate(f, 'S', app_version='0.1.0')
        db = sqlite3.connect(f)
        for sql in ("UPDATE schema_migrations SET checksum=checksum WHERE version=1",
                    "DELETE FROM schema_migrations WHERE version=1"):
            with self.assertRaisesRegex(sqlite3.DatabaseError, 'append-only'):
                db.execute(sql)
        db.close()

    # exclusivity and refusals ---------------------------------------------------------

    def test_concurrent_runner_is_excluded(self):
        f = self.path('T')
        mr.migrate(f, 'T', app_version='0.1.0', target=PRE_ASSETS)
        holder = sqlite3.connect(f, isolation_level=None)
        holder.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaises(mr.MigrationLocked):
                mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk)
        finally:
            holder.execute('ROLLBACK')
            holder.close()
        self.assertFalse(self.bk.exists())
        self.assertEqual(mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk)['applied'], [7, 8])

    def test_no_downgrade_and_no_unknown_version(self):
        f = self.path('A')
        mr.migrate(f, 'A', app_version='0.2.0')
        with self.assertRaisesRegex(mr.MigrationError, 'downgrade'):
            mr.migrate(f, 'A', app_version='0.1.0', backup_dir=self.bk, target=PRE_ASSETS)
        older_runner = tuple(m for m in mr.MANIFEST if m.version <= PRE_ASSETS)
        with self.assertRaisesRegex(mr.MigrationError, 'unknown to this runner'):
            mr.migrate(f, 'A', app_version='0.1.0', backup_dir=self.bk, manifest=older_runner)

    def test_profile_mismatch_and_outside_edit_are_refused(self):
        f = self.path('A')
        mr.migrate(f, 'A', app_version='0.1.0', target=PRE_ASSETS)
        with self.assertRaisesRegex(mr.MigrationError, 'profile A, not S'):
            mr.migrate(f, 'S', app_version='0.1.0', backup_dir=self.bk)
        db = sqlite3.connect(f)
        db.execute('PRAGMA user_version=99')
        db.close()
        with self.assertRaisesRegex(mr.MigrationError, 'outside the runner'):
            mr.migrate(f, 'A', app_version='0.2.0', backup_dir=self.bk)

    def test_unmanaged_database_is_adopted_only_when_schema_matches(self):
        f = self.path('legacy')
        db = sqlite3.connect(f, isolation_level=None)
        ps.install(db, 'T')
        db.close()
        self.seed(f)
        with self.assertRaisesRegex(mr.MigrationError, 'unmanaged'):
            mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk)
        with self.assertRaisesRegex(mr.MigrationError, 'refusing to adopt'):
            mr.adopt(f, 'T', 2, app_version='0.1.0')
        mr.adopt(f, 'T', 1, app_version='0.1.0')
        with self.assertRaisesRegex(mr.MigrationError, 'already managed'):
            mr.adopt(f, 'T', 1, app_version='0.1.0')
        mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk)
        clean = self.path('clean')
        mr.migrate(clean, 'T', app_version='0.2.0')
        self.assertEqual(fingerprint(f), fingerprint(clean))
        self.assertEqual(self.rows(f), [(WS, INST, 'active')])

    def test_drifted_unmanaged_database_is_not_adopted(self):
        f = self.path('drift')
        db = sqlite3.connect(f, isolation_level=None)
        ps.install(db, 'A')
        db.execute('CREATE TABLE local_hack(x INTEGER)')
        db.close()
        with self.assertRaisesRegex(mr.MigrationError, 'refusing to adopt'):
            mr.adopt(f, 'A', 1, app_version='0.1.0')

    def test_plan_is_read_only_and_cli_fails_closed(self):
        f = self.path('S')
        mr.migrate(f, 'S', app_version='0.1.0', target=1)
        before = Path(f).read_bytes()
        self.assertEqual([m.version for m in mr.plan(f, 'S')], [3, 4, 7, 8])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(mr.main([f, '--profile', 'S', '--app-version', '0.2.0', '--plan']), 0)
        self.assertEqual([line.split()[0] for line in out.getvalue().splitlines()], ['0003', '0004', '0007', '0008'])
        self.assertEqual(Path(f).read_bytes(), before)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(mr.main([f, '--profile', 'S', '--app-version', '0.2.0']), 2)
        self.assertIn('requires backup_dir', err.getvalue())
        missing = self.path('missing')
        with self.assertRaises(sqlite3.OperationalError):
            mr.plan(missing, 'S')
        self.assertFalse(os.path.exists(missing))


if __name__ == '__main__':
    unittest.main()
