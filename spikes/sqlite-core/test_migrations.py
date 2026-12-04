"""DT-02: clean install, A/S/T upgrades, older data, interruption, checksum drift, recovery,
WAL, hard kill, torn WAL commit, backup rotation and encryption."""
from pathlib import Path
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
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


def after(profile, version=PRE_ASSETS):
    return [m.version for m in mr.steps(profile) if m.version > version]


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

    def test_index_hygiene_015_is_placed_per_profile(self):
        names = {mr._INDEX_NAME.search(sql).group(1) for sql in ps.body('015_index_hygiene.sql')}
        self.assertEqual(names, set(mr.INDEX_HYGIENE))
        indexes = {}
        for p in mr.PROFILES:
            f = self.path(f'ix{p}')
            mr.migrate(f, p, app_version='0.1.0')
            db = sqlite3.connect(f)
            indexes[p] = {n for n, in db.execute("SELECT name FROM sqlite_schema WHERE type='index'")}
            plans = {q: ' '.join(r[3] for r in db.execute('EXPLAIN QUERY PLAN ' + q, (b'x',)))
                     for q in (('SELECT * FROM simulation_runs WHERE attempt_id=?',
                                'SELECT * FROM execution_epochs WHERE run_id=?') if p in 'AS' else
                               ('SELECT * FROM vw_official_student_results WHERE student_id=?',))}
            db.close()
            for q, plan in plans.items():
                with self.subTest(profile=p, query=q):
                    self.assertIn('USING', plan)
                    self.assertNotRegex(plan, r'SCAN (result_decisions|individual_results|session_group_members)')
        for p in 'AS':
            self.assertFalse({'ix_runs_attempt', 'ix_epochs_run', 'ix_group_members_student'} & indexes[p])
        self.assertLessEqual({'ix_group_members_student', 'ix_individual_results_member'}, indexes['T'])
        with self.assertRaisesRegex(ValueError, 'without a profile assignment'):
            orig = ps.body
            ps.body = lambda name: iter(['CREATE INDEX ix_unplaced ON workstations(status);'])
            try:
                mr._index_hygiene('A')
            finally:
                ps.body = orig

    # upgrades ------------------------------------------------------------------------

    def test_upgrade_preserves_older_data_and_equals_clean_install(self):
        for p in mr.PROFILES:
            with self.subTest(profile=p):
                old = self.path(f'old{p}')
                mr.migrate(old, p, app_version='0.1.0', target=PRE_ASSETS)
                self.seed(old)
                r = mr.migrate(old, p, app_version='0.2.0', backup_dir=self.bk / p)
                self.assertEqual(r['applied'], after(p))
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
        self.assertEqual(r['applied'], after('T'))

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
            f'm = mr.MANIFEST + (mr.Migration({LATEST + 1}, "crash", frozenset(mr.PROFILES), crash),)\n'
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
        self.assertEqual(mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk)['applied'], after('T'))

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
        self.assertEqual([m.version for m in mr.plan(f, 'S')], after('S', 1))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(mr.main([f, '--profile', 'S', '--app-version', '0.2.0', '--plan']), 0)
        self.assertEqual([line.split()[0] for line in out.getvalue().splitlines()], [f'{v:04d}' for v in after('S', 1)])
        self.assertEqual(Path(f).read_bytes(), before)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(mr.main([f, '--profile', 'S', '--app-version', '0.2.0']), 2)
        self.assertIn('requires backup_dir', err.getvalue())
        missing = self.path('missing')
        with self.assertRaises(sqlite3.OperationalError):
            mr.plan(missing, 'S')
        self.assertFalse(os.path.exists(missing))


def journal(path):
    db = sqlite3.connect(path)
    try:
        return db.execute('PRAGMA journal_mode').fetchone()[0]
    finally:
        db.close()


def integrity(path):
    db = sqlite3.connect(path)
    try:
        return db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    finally:
        db.close()


def child(code):
    return f'import os, sys, time\nsys.path.insert(0, {str(HERE)!r})\nimport migration_runner as mr\n' + code


class Durability(unittest.TestCase):
    """WAL mode, hard kills, torn writes, backup rotation and encryption."""

    setUp = Migrations.setUp
    path = Migrations.path
    seed = Migrations.seed
    rows = Migrations.rows

    def test_migration_sync_policy_before_begin(self):
        original = mr._begin
        for mode, level in [('wal', 2), ('delete', 3)]:
            with self.subTest(mode=mode):
                f = self.path('sync-' + mode)
                observed = []
                def check(db):
                    observed.append(db.execute('PRAGMA synchronous').fetchone()[0])
                    return original(db)
                with patch.object(mr, '_begin', side_effect=check):
                    mr.migrate(f, 'S', app_version='0.1.0', target=1, journal_mode=mode)
                    mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk/mode)
                self.assertEqual(observed, [level, level])

    def test_backup_publication_failure_aborts_upgrade(self):
        for mode in mr.JOURNAL_MODES:
            with self.subTest(mode=mode):
                f = self.path('publication-' + mode)
                mr.migrate(f, 'S', app_version='0.1.0', target=1, journal_mode=mode)
                self.seed(f)
                before = state(f)
                with patch.object(mr.durability, 'publish_backup', side_effect=OSError('injected publication failure')):
                    with self.assertRaisesRegex(OSError, 'injected publication failure'):
                        mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk/mode)
                self.assertEqual(state(f), before)
                self.assertEqual(self.rows(f), [(WS, INST, 'active')])
                self.assertEqual(list((self.bk/mode).iterdir()), [])
                result = mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk/mode)
                self.assertEqual(result['to'], LATEST)

    def test_wal_install_is_preserved_and_backup_is_self_contained(self):
        f = self.path('T')
        mr.migrate(f, 'T', app_version='0.1.0', target=PRE_ASSETS, journal_mode='wal')
        self.assertEqual(journal(f), 'wal')
        self.seed(f)
        self.assertEqual([m.version for m in mr.plan(f, 'T')], after('T'))
        before = state(f)
        with self.assertRaisesRegex(mr.MigrationError, 'does not switch an existing database'):
            mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk, journal_mode='delete')
        self.assertEqual(state(f), before)
        r = mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk, journal_mode='wal')
        self.assertEqual((r['from'], r['to']), (PRE_ASSETS, LATEST))
        self.assertEqual(journal(f), 'wal')
        backup = Path(r['backup'])
        self.assertEqual(journal(str(backup)), 'delete')
        self.assertEqual(sorted(x.name for x in self.bk.iterdir()), [backup.name])
        self.assertEqual(state(str(backup))[0], PRE_ASSETS)
        self.assertEqual(self.rows(str(backup)), [(WS, INST, 'active')])

    def test_external_kill_mid_migration_rolls_back_in_both_journal_modes(self):
        for mode in mr.JOURNAL_MODES:
            with self.subTest(mode=mode):
                f = self.path(f'T-{mode}')
                mr.migrate(f, 'T', app_version='0.1.0', target=PRE_ASSETS, journal_mode=mode)
                self.seed(f)
                before = state(f)
                # Pause after a few statements of step 7 have executed, then kill the
                # process from outside (TerminateProcess / SIGKILL): no rollback, no close.
                code = child(
                    'real = mr.ps.statements\n'
                    'def paused(sql):\n'
                    '    for i, stmt in enumerate(real(sql)):\n'
                    '        yield stmt\n'
                    '        if i == 3:\n'
                    '            print("READY", flush=True); time.sleep(120)\n'
                    'mr.ps.statements = paused\n'
                    f'mr.migrate({f!r}, "T", app_version="0.2.0", backup_dir={str(self.bk / mode)!r})\n')
                proc = subprocess.Popen([sys.executable, '-I', '-c', code], stdout=subprocess.PIPE, text=True)
                try:
                    self.assertEqual(proc.stdout.readline().strip(), 'READY')
                    proc.kill()
                    proc.wait(timeout=30)
                finally:
                    proc.stdout.close()
                    if proc.poll() is None:
                        proc.kill()
                self.assertTrue(integrity(f))
                self.assertEqual(state(f), before)
                self.assertEqual(journal(f), mode)
                r = mr.migrate(f, 'T', app_version='0.2.0', backup_dir=self.bk / mode)
                self.assertEqual((r['from'], r['to']), (PRE_ASSETS, LATEST))
                self.assertEqual(self.rows(f), [(WS, INST, 'active')])

    def test_torn_wal_commit_keeps_the_previous_version(self):
        """Power-loss model: the commit frame is only partly on disk when the machine stops."""
        f = self.path('T')
        mr.migrate(f, 'T', app_version='0.1.0', target=PRE_ASSETS, journal_mode='wal')
        self.seed(f)
        before = state(f)
        # The upgrade commits into the WAL; a second open connection and no
        # autocheckpoint keep every committed frame in the WAL when the process dies.
        code = child(
            'connect = mr._connect\n'
            'def no_checkpoint(*a, **k):\n'
            '    db = connect(*a, **k); db.execute("PRAGMA wal_autocheckpoint=0"); return db\n'
            'mr._connect = no_checkpoint\n'
            f'holder = mr.sqlite3.connect({f!r}); holder.execute("SELECT count(*) FROM schema_migrations").fetchall()\n'
            f'mr.migrate({f!r}, "T", app_version="0.2.0", backup_dir={str(self.bk)!r})\n'
            'os._exit(0)\n')
        self.assertEqual(subprocess.run([sys.executable, '-I', '-c', code], timeout=60).returncode, 0)
        wal = Path(f + '-wal')
        self.assertGreater(wal.stat().st_size, 32 + 24 + 4096)
        intact, torn = self.dir / 'intact', self.dir / 'torn'
        for d in (intact, torn):
            d.mkdir()
            shutil.copyfile(f, d / 'T.db')
            shutil.copyfile(wal, d / 'T.db-wal')
        with open(torn / 'T.db-wal', 'r+b') as w:
            w.truncate(wal.stat().st_size - 1024)  # the last frame (the commit) is torn
        self.assertEqual(state(str(intact / 'T.db'))[0], LATEST)
        self.assertTrue(integrity(str(intact / 'T.db')))
        self.assertTrue(integrity(str(torn / 'T.db')))
        self.assertEqual(state(str(torn / 'T.db')), before)
        r = mr.migrate(str(torn / 'T.db'), 'T', app_version='0.2.0', backup_dir=self.bk / 'torn')
        self.assertEqual((r['from'], r['to']), (PRE_ASSETS, LATEST))
        self.assertEqual(state(str(torn / 'T.db'))[2], state(str(intact / 'T.db'))[2])

    def test_kill_while_writing_backup_leaves_no_valid_looking_file(self):
        f = self.path('S')
        mr.migrate(f, 'S', app_version='0.1.0', target=PRE_ASSETS)
        self.seed(f)
        before = state(f)
        code = child(
            'def die(path):\n    os._exit(5)\n'
            'mr._fsync = die\n'
            f'mr.migrate({f!r}, "S", app_version="0.2.0", backup_dir={str(self.bk)!r})\n')
        self.assertEqual(subprocess.run([sys.executable, '-I', '-c', code], timeout=60).returncode, 5)
        self.assertEqual(state(f), before)
        leftovers = [x.name for x in self.bk.iterdir()]
        self.assertEqual(len(leftovers), 1)
        self.assertTrue(leftovers[0].endswith('.sqlite.partial'))
        r = mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk)
        self.assertEqual([x.name for x in self.bk.iterdir()], [Path(r['backup']).name])

    def test_rotation_keeps_newest_and_deletes_only_owned_backups(self):
        f = self.path('S')
        mr.migrate(f, 'S', app_version='0.1.0', target=1)
        self.bk.mkdir()
        foreign = ['notes.txt', 'Other.v1.20200101T000000000000Z.sqlite', 'S.v1.manual.sqlite',
                   'S.v1.20200101T000000000000Z.sqlite.bak']
        for name in foreign:
            (self.bk / name).write_bytes(b'x')
        (self.bk / 'S.v1.20200101T000000000000Z.sqlite').write_bytes(b'old')
        made = []
        for target in after('S', 1):
            r = mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk, target=target, backup_keep=2)
            made.append(Path(r['backup']).name)
        owned = sorted(x.name for x in self.bk.iterdir() if x.name not in foreign)
        self.assertEqual(owned, sorted(made[-2:]))
        self.assertEqual(sorted(x.name for x in self.bk.iterdir() if x.name in foreign), sorted(foreign))
        self.assertEqual(mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk, backup_keep=2)['pruned'], [])
        with self.assertRaisesRegex(mr.MigrationError, 'at least 1'):
            mr.migrate(f, 'S', app_version='0.2.0', backup_dir=self.bk, backup_keep=0)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(mr.main([f, '--profile', 'S', '--app-version', '0.2.0', '--backup-keep', '0']), 2)

    @unittest.skipUnless(shutil.which('gpg'), 'GnuPG not installed')
    def test_encrypted_backup_round_trip_with_public_keyring_only(self):
        f = self.path('A')
        mr.migrate(f, 'A', app_version='0.1.0', target=PRE_ASSETS)
        self.seed(f)
        priv, pub = self.dir / 'gpg-priv', self.dir / 'gpg-pub'
        for home in (priv, pub):
            home.mkdir(mode=0o700)
            self.addCleanup(subprocess.run, ['gpgconf', '--homedir', '.', '--kill', 'all'], cwd=home, capture_output=True)

        def gpg(home, *args, stdin=None, stdout=subprocess.PIPE):
            # Same portable call shape as the runner: cwd + '--homedir .', data through pipes.
            return subprocess.run(['gpg', '--homedir', '.', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '', *args],
                                  cwd=home, stdin=stdin, stdout=stdout, stderr=subprocess.PIPE, check=True, timeout=120).stdout
        gpg(priv, '--quick-generate-key', 'DB-06 Backup Fixture <fixture@example.invalid>', 'rsa2048', 'encr', '1d')
        fpr = next(l.split(':')[9] for l in gpg(priv, '--with-colons', '--list-keys').decode().splitlines() if l.startswith('fpr:'))
        (self.dir / 'pub.asc').write_bytes(gpg(priv, '--armor', '--export', fpr))
        with open(self.dir / 'pub.asc', 'rb') as key:
            gpg(pub, '--import', stdin=key)
        before = state(f)
        for kwargs, error in (({'backup_recipient': fpr[:16], 'gnupg_home': pub}, 'full uppercase'),
                              ({'backup_recipient': fpr}, 'requires gnupg_home'),
                              ({'backup_recipient': fpr, 'gnupg_home': priv}, 'public keys only'),
                              ({'backup_recipient': 'F' * 40, 'gnupg_home': pub}, 'gpg --with-colons failed|not found')):
            with self.subTest(error=error), self.assertRaisesRegex(mr.MigrationError, error):
                mr.migrate(f, 'A', app_version='0.2.0', backup_dir=self.bk, **kwargs)
            self.assertEqual(state(f), before)
        self.assertEqual(list(self.bk.iterdir()), [])
        r = mr.migrate(f, 'A', app_version='0.2.0', backup_dir=self.bk, backup_recipient=fpr, gnupg_home=pub, backup_keep=1)
        cipher = Path(r['backup'])
        self.assertTrue(cipher.name.endswith('.sqlite.gpg'))
        self.assertEqual([x.name for x in self.bk.iterdir()], [cipher.name])  # no plaintext left behind
        self.assertNotIn(b'SQLite format 3', cipher.read_bytes())
        clear = self.dir / 'restored.db'
        with open(cipher, 'rb') as src, open(clear, 'xb') as dst:
            gpg(priv, '--decrypt', stdin=src, stdout=dst)
        self.assertTrue(integrity(str(clear)))
        self.assertEqual(state(str(clear))[0], before[0])  # A has no T-only steps 5 and 6
        self.assertEqual(self.rows(str(clear)), [(WS, INST, 'active')])


if __name__ == '__main__':
    unittest.main()
