"""Real DB-06 cross-qualification. Run -P with DB-06 first on PYTHONPATH."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import migration_runner as runner
from dc02_connection_factory import Installation, ReferenceFactory
from dc02_profile_admission import ProfileFactory, schema_evidence
from dc03_connections import Busy
from dc03_test_fixtures import prepare_private_fixture
from dc03_owner import InstallationOwner, MARKER
from dc03_runtime import RuntimeConnections, migrate_existing, maintenance


class RealIntegration(unittest.TestCase):
    def exercise(self, profile, journal):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            prepare_private_fixture(root)
            marker = root / MARKER
            marker.write_bytes(b'0')
            marker.chmod(0o600)
            path = root / 'candidate.sqlite'
            old = Installation(root, Path(path.name), runner.APPLICATION_ID[profile], 1, journal)
            policy = (b'p'*16, 1, 'fixture', b's'*16, '{}', b'd'*32, 1)
            with InstallationOwner(root):
                runner.migrate(path, profile, app_version='dc03', target=1, journal_mode=journal)
                with closing(sqlite3.connect(path, autocommit=True)) as db:
                    db.execute('INSERT INTO policy_versions VALUES (?,?,?,?,?,?,?)', policy)
            limits = dict(reserve_bytes=1024, wal_notice_bytes=1, max_queue_age=5,
                          checkpoint_interval=1, reader_budget=5, max_jobs=4,
                          max_bytes=65536, max_readers=1)
            pool = RuntimeConnections(ReferenceFactory(old), **limits)
            try:
                with pool.reader() as db:
                    self.assertEqual(db.execute('PRAGMA user_version').fetchone(), (1,))
                    with self.assertRaises(Busy):
                        migrate_existing(old, runner, profile, app_version='dc03', backup_dir=root/'backups')
                    self.assertFalse(pool.close(0))
                    with self.assertRaises(Busy):
                        with maintenance(old):
                            self.fail('maintenance started before drain')
            finally:
                self.assertTrue(pool.close(10))
            result = migrate_existing(old, runner, profile, app_version='dc03', backup_dir=root/'backups')
            self.assertEqual(result['from'], 1)
            self.assertEqual(result['to'], runner.steps(profile)[-1].version)
            self.assertTrue(Path(result['backup']).is_file())
            with InstallationOwner(root):
                reference = root / 'reference.sqlite'
                runner.migrate(reference, profile, app_version='dc03', journal_mode=journal)
                with closing(sqlite3.connect(reference)) as db:
                    approved = schema_evidence(db, runner)
            factory = ProfileFactory(runner=runner, root=root, relative_db=Path(path.name),
                                     profile=profile, journal=journal, approved_schema=approved)
            pool = RuntimeConnections(factory, **limits)
            try:
                self.assertEqual(pool.read(lambda db: db.execute('SELECT settings FROM policy_versions').fetchone()), ('{}',))
                self.assertEqual(pool.submit(lambda db: db.execute(
                    'INSERT INTO asset_objects VALUES (?,?,?)', (b'a'*32, 12, 1)).rowcount, size=32).result(10), 1)
                self.assertEqual(pool.read(lambda db: db.execute('SELECT byte_size FROM asset_objects').fetchone()), (12,))
                self.assertEqual(pool.checkpoint_if_idle().result(10).journal, journal)
                with self.assertRaises(Busy):
                    migrate_existing(factory.factory.installation, runner, profile, app_version='dc03')
            finally:
                self.assertTrue(pool.close(10))
            with maintenance(factory.factory.installation) as dbpath:
                with closing(sqlite3.connect(dbpath)) as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                    self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            # Windows denies reads of the locked byte from a second handle.
            self.assertEqual(marker.read_bytes(), b'0')

    def test_A_wal(self): self.exercise('A', 'wal')
    def test_A_delete(self): self.exercise('A', 'delete')
    def test_S_wal(self): self.exercise('S', 'wal')
    def test_S_delete(self): self.exercise('S', 'delete')
    def test_T_wal(self): self.exercise('T', 'wal')
    def test_T_delete(self): self.exercise('T', 'delete')


if __name__ == '__main__':
    unittest.main()
