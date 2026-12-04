"""Tests of the matrix orchestration with a disposable test double, not DB06 qualification."""
import collections
import contextlib
import copy
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
import db06_migration_matrix as m


class Step:
    def __init__(self, version):
        self.version = version

    def sql(self, profile):
        if self.version == 1:
            return 'CREATE TABLE policy_versions (policy_id BLOB,version INTEGER,kind TEXT,scope_id BLOB,settings TEXT,digest BLOB,created_at INTEGER,PRIMARY KEY(policy_id,version)) STRICT'
        return f'CREATE TABLE step_{self.version}(id INTEGER PRIMARY KEY) STRICT'


class FixtureRunner:
    """Test double verifies the harness, not the behavior of the pinned runner."""
    def __init__(self, bad_backup=False):
        self.bad_backup = bad_backup
        self.clock = 0

    def steps(self, profile):
        return [Step(v) for v in m.VERSIONS[profile]]

    def migrate(self, path, profile, *, app_version, journal_mode, target=9, backup_dir=None):
        with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as db:
            assert db.execute('PRAGMA journal_mode='+journal_mode).fetchone()[0] == journal_mode
            current = db.execute('PRAGMA user_version').fetchone()[0]
            pending = [s for s in self.steps(profile) if current < s.version <= target]
            backup = None
            if current and pending:
                backup_dir.mkdir()
                backup = backup_dir/'copy.sqlite'
                with contextlib.closing(sqlite3.connect(backup, isolation_level=None)) as out:
                    db.backup(out)
                    out.execute('PRAGMA journal_mode=delete')
                    if self.bad_backup:
                        out.execute('DELETE FROM policy_versions')
            if pending:
                db.execute('BEGIN IMMEDIATE')
                if current == 0:
                    db.execute('CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, checksum TEXT, applied_at INTEGER, app_version TEXT) STRICT')
                    db.execute("CREATE TRIGGER schema_migrations_no_update BEFORE UPDATE ON schema_migrations BEGIN SELECT RAISE(ABORT,'immutable'); END")
                    db.execute(f"PRAGMA application_id={int.from_bytes(b'VL'+bytes([0])+profile.encode(),'big')}")
                for step in pending:
                    self.clock += 1
                    db.execute(step.sql(profile))
                    db.execute('INSERT INTO schema_migrations VALUES(?,?,?,?)',
                               (step.version,hashlib.sha256(step.sql(profile).encode()).hexdigest(),self.clock,app_version))
                    db.execute(f'PRAGMA user_version={step.version}')
                db.execute('COMMIT')
        return dict(**{'from': current, 'to': pending[-1].version if pending else current},
                    applied=[s.version for s in pending], backup=backup)


class MatrixTests(unittest.TestCase):
    def test_matrix_control_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = m.case_matrix(FixtureRunner(),Path(tmp))
        self.assertEqual(len(records),40)
        self.assertEqual(sum(r['backup_verified'] is True for r in records),34)
        self.assertEqual(sum(r['restore_verified'] is True for r in records),34)
        self.assertEqual(len({(r['profile'],r['journal'],r['start']) for r in records}),40)

    def test_bad_backup(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError,'tables'):
            m.case_matrix(FixtureRunner(bad_backup=True),Path(tmp))

    def test_comparison_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.sqlite'
            FixtureRunner().migrate(path,'A',app_version='matrix',journal_mode='wal')
            m.seed(path)
            before = m.snapshot(path)
            changes = {
                'schema': lambda x: x.__setitem__('schema',tuple(row for row in x['schema'] if row[1]!='schema_migrations_no_update')),
                'tables': lambda x: x['tables']['policy_versions'].clear(),
                'history': lambda x: x.__setitem__('history',x['history'][:-1]),
                'user_version': lambda x: x.__setitem__('user_version',8),
                'application_id': lambda x: x.__setitem__('application_id',0),
                'journal': lambda x: x.__setitem__('journal','delete'),
            }
            for field, mutate in changes.items():
                after = copy.deepcopy(before)
                mutate(after)
                with self.subTest(field=field), self.assertRaisesRegex(ValueError,field):
                    m.compare(after,before)
            changed = copy.deepcopy(before)
            changed['history'] = tuple((v,c,t+1,a) for v,c,t,a in changed['history'])
            m.compare(changed,before,history_exact=False)
            with self.assertRaisesRegex(ValueError,'history'):
                m.compare(changed,before)

    def test_source_hash_guard(self):
        data = b'SELECT 1;\n'
        lock = {'one.sql':m.git_blob(data)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError,'missing'):
                m.verified_sources(root,lock)
            (root/'one.sql').write_bytes(data)
            self.assertEqual(m.verified_sources(root,lock),{'one.sql':data})
            (root/'one.sql').write_bytes(b'SELECT 2;\n')
            with self.assertRaisesRegex(ValueError,'mismatch'):
                m.verified_sources(root,lock)
            (root/'one.sql').unlink()
            (root/'other.sql').write_bytes(data)
            (root/'one.sql').symlink_to(root/'other.sql')
            with self.assertRaisesRegex(ValueError,'unsafe'):
                m.verified_sources(root,lock)

    def test_restore_refuses_existing_or_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backup = root/'backup.sqlite'
            FixtureRunner().migrate(backup,'A',app_version='matrix',journal_mode='delete')
            original = m.digest(backup)
            target = root/'target.sqlite'
            target.write_bytes(b'preserve')
            with self.assertRaises(FileExistsError):
                m.restore_copy(backup,target,'wal')
            self.assertEqual(target.read_bytes(),b'preserve')
            target.unlink()
            sidecar = Path(str(backup)+'-wal')
            sidecar.write_bytes(b'not a standalone backup')
            with self.assertRaisesRegex(ValueError,'sidecars'):
                m.restore_copy(backup,target,'wal')
            self.assertFalse(target.exists())
            self.assertEqual(m.digest(backup),original)

    def test_foreign_key_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'orphan.sqlite'
            FixtureRunner().migrate(path,'A',app_version='matrix',journal_mode='delete')
            with contextlib.closing(sqlite3.connect(path,isolation_level=None)) as db:
                db.execute('PRAGMA foreign_keys=OFF')
                db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
                db.execute('CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))')
                db.execute('INSERT INTO child VALUES(99)')
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
            with self.assertRaisesRegex(ValueError,'foreign_key_check'):
                m.snapshot(path)


if __name__ == '__main__':
    unittest.main()
