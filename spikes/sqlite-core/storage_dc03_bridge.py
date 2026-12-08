"""ST-08 candidate bridge for the Python DC-03/DB-06 reference branches.

Requires their reviewed composition; never starts an owner or a queue for
ordinary writes. Trusted operations only. Logical preflight, not reservation.
"""
from pathlib import Path
from dataclasses import replace

from local_cas import StorageError
from storage_quota import Bytes, Quota, admit, amount
from storage_inventory import inventory
from dc03_runtime import RuntimeConnections, maintenance


def _check_sql_growth(growth):
    if (type(growth) is not Bytes or not all((growth.db,growth.wal,growth.journal))
            or growth != Bytes(db=growth.db,wal=growth.wal,journal=growth.journal)):
        raise StorageError('explicit positive SQL growth required')


def _preflight(installation, policy, growth):
    if type(policy) is not Quota or type(growth) is not Bytes:
        raise StorageError('explicit storage policy and growth required')
    root=Path(installation.root).absolute()
    path=Path(installation.path()).absolute()
    if path.parent != root:
        raise StorageError('quota requires DB directly in installation root')
    observed=inventory(root,db_name=path.name)
    return admit(policy,observed.used,Bytes(),growth,free_bytes=observed.free_bytes)


def submit_sql(runtime, operation, *, size, policy, growth):
    """One trusted SQL transaction on the existing DC-03 writer.

    size bounds retained queue payload; growth estimates disk independently.
    operation must not commit, rollback, open other connections, write files
    or have external side effects. No public/user-supplied SQL entry point.
    """
    if not isinstance(runtime,RuntimeConnections) or not callable(operation):
        raise StorageError('DC-03 runtime and trusted operation required')
    if type(policy) is not Quota or not amount(size):
        raise StorageError('explicit policy and positive queue size required')
    _check_sql_growth(growth)
    effective=replace(policy,reserve=max(policy.reserve,runtime.reserve_bytes))

    def guarded(db):
        if db.in_transaction:
            raise StorageError('outer transaction not allowed')
        _preflight(runtime.installation,effective,growth)
        db.execute('BEGIN IMMEDIATE')
        try:
            result=operation(db)
            if not db.in_transaction:
                raise StorageError('trusted callback violated transaction contract')
            # Full allowance retained until commit (conservative). This is
            # a fresh check, not an upper bound on SQLite commit allocation.
            _preflight(runtime.installation,effective,growth)
            db.execute('COMMIT')
            return result
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
    return runtime.submit(guarded,size=size)


def migrate_owned(installation, runner, profile, *, policy, sql_growth,
                  backup_growth, app_version, target=None):
    """Existing DB only; opt-in plain backup, no rotation or external keyring.

    Explicit estimated backup bytes include partial file and sidecars.
    The existing DB-06 runner performs backup, integrity and transaction.
    Admission precedes runner entry; this is not intra-migration enforcement.
    """
    _check_sql_growth(sql_growth)
    if type(policy) is not Quota or not amount(backup_growth):
        raise StorageError('explicit policy and positive backup growth required')
    with maintenance(installation) as path:
        path=Path(path).absolute()
        if path != Path(installation.path()).absolute() or not path.is_file():
            raise StorageError('existing installation database required')
        root=Path(installation.root).absolute()
        backup=root/'backups'
        _preflight(installation,policy,sql_growth.plus(Bytes(backups=backup_growth)))
        return runner.migrate(path,profile,app_version=app_version,
                              target=target,backup_dir=backup)
