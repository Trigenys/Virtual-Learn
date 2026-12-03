"""DC-02 reference bridge to DB-06. Trusted fixtures only; not a production gate."""
from contextlib import contextmanager
import sqlite3

from dc02_connection_factory import AdmissionError, Installation, ReferenceFactory, authorize


def schema_evidence(db, runner):
    """Use DB-06's canonical fingerprint, plus its excluded history objects."""
    return (tuple(runner.schema_fingerprint(db)), tuple(db.execute(
        'SELECT type,name,tbl_name,sql FROM sqlite_schema '
        'WHERE tbl_name=? AND name NOT LIKE \'sqlite_%\' ORDER BY type,name',
        (runner.HISTORY,)).fetchall()))


DDL = frozenset(getattr(sqlite3, 'SQLITE_' + name) for name in (
    'CREATE_INDEX', 'CREATE_TABLE', 'CREATE_TEMP_INDEX', 'CREATE_TEMP_TABLE',
    'CREATE_TEMP_TRIGGER', 'CREATE_TEMP_VIEW', 'CREATE_TRIGGER', 'CREATE_VIEW',
    'CREATE_VTABLE', 'DROP_INDEX', 'DROP_TABLE', 'DROP_TEMP_INDEX',
    'DROP_TEMP_TABLE', 'DROP_TEMP_TRIGGER', 'DROP_TEMP_VIEW', 'DROP_TRIGGER',
    'DROP_VIEW', 'DROP_VTABLE', 'ALTER_TABLE', 'REINDEX', 'ANALYZE'))


def runtime_authorizer(history):
    def check(action, first, second, database, source):
        if action in DDL:
            return sqlite3.SQLITE_DENY
        if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
            if (first or '').lower() in (history.lower(), 'sqlite_master', 'sqlite_schema', 'sqlite_temp_master', 'sqlite_temp_schema'):
                return sqlite3.SQLITE_DENY
        return authorize(action, first, second, database, source)
    return check


class ProfileFactory:
    def __init__(self, *, runner, root, relative_db, profile, journal, approved_schema):
        # approved_schema must come from a trusted reference build, never the candidate DB.
        expected = tuple(step.version for step in runner.steps(profile))
        if not expected or not all(approved_schema):
            raise AdmissionError('missing approved schema or migration history')
        self.runner, self.profile = runner, profile
        self.expected, self.approved_schema = expected, approved_schema
        self.factory = ReferenceFactory(Installation(root, relative_db,
            runner.APPLICATION_ID[profile], expected[-1], journal))

    @contextmanager
    def lease(self, role):
        with self.factory.lease(role) as db:
            # All admission reads share one snapshot; DB-06 maintenance must be
            # quiesced externally for the entire application lifetime.
            try:
                db.execute('BEGIN')
                try:
                    applied, current = self.runner.inspect(db, self.profile)
                    if tuple(applied) != self.expected or current != self.expected[-1]:
                        raise AdmissionError('incomplete migration history')
                    if schema_evidence(db, self.runner) != self.approved_schema:
                        raise AdmissionError('schema drift')
                finally:
                    db.execute('ROLLBACK')
            except (self.runner.MigrationError, sqlite3.DatabaseError) as exc:
                raise AdmissionError('migration admission failed') from exc
            db.set_authorizer(runtime_authorizer(self.runner.HISTORY))
            yield db
