"""Explicit integration harness. Run with DB-06 worktree on PYTHONPATH.
Uses real runner and A/S/T manifests, never production databases.
"""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import migration_runner as runner
from dc02_connection_factory import AdmissionError
from dc02_profile_admission import ProfileFactory, schema_evidence


class ProfileIntegration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def build(self, profile, journal='delete', name='db.sqlite', target=None):
        path = self.root / name
        runner.migrate(path, profile, app_version='dc02-fixture', journal_mode=journal, target=target)
        return path

    def factory(self, profile, journal, path):
        reference = self.build(profile, journal, 'approved.sqlite')
        with closing(sqlite3.connect(reference)) as db:
            evidence = schema_evidence(db, runner)
        return ProfileFactory(runner=runner, root=self.root, relative_db=path.relative_to(self.root),
                              profile=profile, journal=journal, approved_schema=evidence)

    def reject(self, factory, role='writer'):
        with self.assertRaises(AdmissionError):
            with factory.lease(role):
                self.fail('unexpected admission')

    def test_all_profiles_both_journals(self):
        for profile in runner.PROFILES:
            for journal in runner.JOURNAL_MODES:
                with self.subTest(profile=profile, journal=journal), tempfile.TemporaryDirectory() as directory:
                    old_root = self.root
                    self.root = Path(directory).resolve()
                    try:
                        path = self.build(profile, journal)
                        factory = self.factory(profile, journal, path)
                        for role in ('reader', 'writer'):
                            with factory.lease(role) as db:
                                self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone(), (1,))
                                self.assertEqual(db.execute('PRAGMA trusted_schema').fetchone(), (0,))
                                self.assertEqual(db.execute('PRAGMA journal_mode').fetchone(), (journal,))
                                self.assertEqual(db.execute('PRAGMA user_version').fetchone(), (runner.steps(profile)[-1].version,))
                                self.assertEqual(db.execute('SELECT 1').fetchone(), (1,))
                    finally:
                        self.root = old_root

    def test_wrong_profile(self):
        path = self.build('A')
        self.reject(self.factory('T', 'delete', path))

    def test_old_schema(self):
        path = self.build('S', target=1)
        self.reject(self.factory('S', 'delete', path))

    def test_schema_drift_with_valid_history(self):
        path = self.build('T')
        factory = self.factory('T', 'delete', path)
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.execute('CREATE TABLE unauthorized(id INTEGER)')
            runner.inspect(db, 'T')  # History alone still passes.
        self.reject(factory)

    def test_history_trigger_drift(self):
        path = self.build('A')
        factory = self.factory('A', 'delete', path)
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.execute('DROP TRIGGER schema_migrations_no_update')
            runner.inspect(db, 'A')
        self.reject(factory)

    def test_bad_checksum(self):
        path = self.build('S')
        factory = self.factory('S', 'delete', path)
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.execute('DROP TRIGGER schema_migrations_no_update')
            db.execute("UPDATE schema_migrations SET checksum=? WHERE version=1", ('0'*64,))
        self.reject(factory)

    def test_runtime_cannot_change_schema_or_history(self):
        path = self.build('T')
        factory = self.factory('T', 'delete', path)
        with factory.lease('writer') as db:
            for sql in ('CREATE TABLE unexpected(id)', 'DROP TRIGGER schema_migrations_no_update',
                        'DELETE FROM schema_migrations', 'UPDATE schema_migrations SET applied_at=1',
                        "INSERT INTO schema_migrations VALUES(999,'bad',1,'x')", 'PRAGMA user_version=1'):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                    db.execute(sql)
        with factory.lease('reader'):
            pass


    def test_real_views_and_writes_under_hardened_factory(self):
        for profile in runner.PROFILES:
            for journal in runner.JOURNAL_MODES:
                with self.subTest(profile=profile, journal=journal), tempfile.TemporaryDirectory() as directory:
                    old_root = self.root
                    self.root = Path(directory).resolve()
                    try:
                        path = self.build(profile, journal)
                        factory = self.factory(profile, journal, path)
                        with closing(sqlite3.connect(path)) as reference:
                            views = reference.execute("SELECT name FROM sqlite_schema WHERE type='view' ORDER BY name").fetchall()
                        self.assertTrue(views)
                        policy = (b'p'*16, 1, 'fixture', b's'*16, '{"value":1}', b'd'*32, 1)
                        asset = (b'a'*32, 12, 1)
                        with factory.lease('writer') as db:
                            db.execute('BEGIN IMMEDIATE')
                            db.execute('INSERT INTO policy_versions VALUES (?,?,?,?,?,?,?)', policy)
                            db.execute('INSERT INTO asset_objects VALUES (?,?,?)', asset)
                            with self.assertRaises(sqlite3.IntegrityError):
                                db.execute('INSERT INTO policy_versions VALUES (?,?,?,?,?,?,?)',
                                           (b'q'*16, 1, 'fixture', b's'*16, 'invalid JSON', b'd'*32, 1))
                            with self.assertRaisesRegex(sqlite3.IntegrityError, 'immutable asset'):
                                db.execute('UPDATE asset_objects SET byte_size=13 WHERE sha256=?', (asset[0],))
                            with self.assertRaises(sqlite3.IntegrityError):
                                db.execute('INSERT INTO pack_asset_references VALUES (?,?,?)', (b'r'*16, asset[0], 'fixture'))
                            db.execute('COMMIT')
                        with factory.lease('reader') as db:
                            self.assertEqual(db.execute('SELECT settings FROM policy_versions WHERE policy_id=?', (policy[0],)).fetchone(), (policy[4],))
                            self.assertEqual(db.execute('SELECT byte_size FROM asset_objects WHERE sha256=?', (asset[0],)).fetchone(), (12,))
                            with self.assertRaises(sqlite3.DatabaseError):
                                db.execute('DELETE FROM asset_objects')
                            for (name,) in views:
                                # Names are sourced from the trusted schema, not user input.
                                quoted = '"' + name.replace('"', '""') + '"'
                                with self.subTest(view=name):
                                    db.execute('SELECT * FROM ' + quoted + ' LIMIT 1').fetchall()
                    finally:
                        self.root = old_root

    def test_upgraded_schema_and_existing_data_admitted(self):
        for profile in runner.PROFILES:
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as directory:
                old_root = self.root
                self.root = Path(directory).resolve()
                try:
                    path = self.build(profile, target=1)
                    policy = (b'p'*16, 1, 'fixture', b's'*16, '{}', b'd'*32, 1)
                    with closing(sqlite3.connect(path, autocommit=True)) as db:
                        db.execute('INSERT INTO policy_versions VALUES (?,?,?,?,?,?,?)', policy)
                    runner.migrate(path, profile, app_version='dc02-upgrade', journal_mode='delete',
                                   backup_dir=self.root / 'backups')
                    factory = self.factory(profile, 'delete', path)
                    with factory.lease('reader') as db:
                        self.assertEqual(db.execute('SELECT settings FROM policy_versions WHERE policy_id=?', (policy[0],)).fetchone(), ('{}',))
                finally:
                    self.root = old_root



if __name__ == '__main__':
    unittest.main()
