"""Experimental reference factory for trusted, disposable SQLite fixtures.
Not a production admission gate: OS ACL, native RW readback, approved library
and DB-06 schema history remain mandatory before real deployment.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3


class AdmissionError(RuntimeError):
    pass


@dataclass(frozen=True)
class Installation:
    root: Path
    relative_db: Path
    application_id: int
    version: int
    journal: str

    def path(self):
        if self.journal not in ('wal', 'delete'):
            raise AdmissionError('journal policy')
        if (type(self.application_id) is not int or not 0 < self.application_id <= 0x7fffffff
                or type(self.version) is not int or not 0 < self.version <= 0x7fffffff):
            raise AdmissionError('identity policy')
        if (not self.root.is_absolute() or self.relative_db.is_absolute()
                or self.relative_db.anchor or '..' in self.relative_db.parts
                or not self.relative_db.parts):
            raise AdmissionError('path policy')
        path = self.root / self.relative_db
        for item in (path, *path.parents):
            if item.is_symlink() or item.is_junction():
                raise AdmissionError('redirected path')
        if not path.is_file() or not path.resolve().is_relative_to(self.root.resolve()):
            raise AdmissionError('missing or outside root')
        return path


READ_PRAGMAS = frozenset({'foreign_keys', 'recursive_triggers', 'trusted_schema',
    'busy_timeout', 'synchronous', 'cache_size', 'query_only', 'journal_mode',
    'application_id', 'user_version'})


def authorize(action, first, second, database, source):
    # Defense in depth for trusted infrastructure SQL, not a sandbox for untrusted code.
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA:
        if second is not None or (first or '').lower() not in READ_PRAGMAS:
            return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (second or '').lower() == 'load_extension':
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


class ReferenceFactory:
    def __init__(self, installation):
        self.installation = installation

    @contextmanager
    def lease(self, role):
        """One physical connection per trusted worker lease. No pool, no create."""
        if role not in ('reader', 'writer'):
            raise AdmissionError('unsupported role')
        path = self.installation.path()
        db = sqlite3.connect(path.as_uri() + '?mode=' + ('ro' if role == 'reader' else 'rw')
                             + '&cache=private', uri=True, autocommit=True)
        try:
            expected = {'foreign_keys': 1, 'recursive_triggers': 1, 'trusted_schema': 0,
                        'busy_timeout': 3000, 'synchronous': 2, 'cache_size': -8192,
                        'query_only': int(role == 'reader')}
            for flag, value in ((sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True),
                                (sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)):
                db.setconfig(flag, value)
                if db.getconfig(flag) != value:
                    raise AdmissionError('native configuration mismatch')
            for key, value in expected.items():
                db.execute(f'PRAGMA {key}={value}')
            expected.update(journal_mode=self.installation.journal,
                            application_id=self.installation.application_id,
                            user_version=self.installation.version)
            for key, value in expected.items():
                if db.execute(f'PRAGMA {key}').fetchone() != (value,):
                    raise AdmissionError(f'connection mismatch: {key}')
            if db.in_transaction:
                raise AdmissionError('unexpected transaction')
            db.set_authorizer(authorize)
            yield db  # Internal infrastructure only; never exposed to UI/pack/network.
        finally:
            try:
                if db.in_transaction:
                    db.execute('ROLLBACK')  # explicit SQL: rollback() is a no-op in autocommit=True
            finally:
                db.close()
