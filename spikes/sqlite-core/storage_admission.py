"""Opt-in ST-08 admission for the signed ZIP32 pack writer.

Caller already holds the existing pack operation locks. Scope is the private
pack DB/CAS volume. Trust metadata, other writers and SQLite commit allocation
are not mediated here. No physical reservation or guaranteed hard disk quota.
"""
from dataclasses import dataclass, replace
from pathlib import Path
import shutil

from local_cas import StorageError
from storage_quota import Bytes, Quota, admit, add, amount, zip_import_growth
from storage_inventory import inventory

@dataclass(frozen=True)
class ZipQuota:
    policy: Quota
    sql: Bytes

    def __post_init__(self):
        if type(self.policy) is not Quota or type(self.sql) is not Bytes:
            raise StorageError('invalid ZIP quota configuration')
        if not all((self.sql.db,self.sql.wal,self.sql.journal)):
            raise StorageError('explicit positive SQL allowances required')
        if self.sql != Bytes(db=self.sql.db,wal=self.sql.wal,journal=self.sql.journal):
            raise StorageError('invalid SQL allowance categories')


class ZipAdmission:
    """Three fresh inventories, then cheap free-space checks during CAS copy."""
    def __init__(self, config, db_file, cas_root, limits, identity, raw, parsed):
        if type(config) is not ZipQuota:
            raise StorageError('explicit ZIP quota required')
        self.db = Path(db_file).absolute()
        self.root = self.db.parent
        if Path(cas_root).absolute() != self.root / 'cas':
            raise StorageError('quota requires DB and CAS in one private layout')
        self.limits = replace(limits,reserve=max(limits.reserve,config.policy.reserve))
        self.limits.validate()
        identity.validate(self.limits)
        self.policy = replace(config.policy,reserve=self.limits.reserve)
        self.sql = config.sql
        self.plan = zip_import_growth(identity.size,len(raw),
            [(a['sha256'],a['size']) for a in parsed['assets']],
            db_growth=self.sql.db,wal_growth=self.sql.wal,journal_growth=self.sql.journal)
        self.scratch = max((a['size'] for a in parsed['assets']),default=0)
        self.phase = 'staging'
        self._admit(self.plan)

    def _admit(self, growth):
        observed = inventory(self.root,db_name=self.db.name)
        return admit(self.policy,observed.used,Bytes(),growth,free_bytes=observed.free_bytes)

    def before_cas(self):
        # Snapshot is closed; staged files are counted in inventory.
        if self.phase != 'staging':
            raise StorageError('invalid quota phase')
        self._admit(self.sql.plus(Bytes(cas=self.plan.cas,staging=self.scratch)))
        self.phase = 'cas'

    def cas_budget(self, n=0):
        # SQL allowances remain conservatively unspent throughout CAS.
        if self.phase != 'cas':
            raise StorageError('invalid quota phase')
        self._free(n)

    def _free(self, n=0):
        try:
            free = amount(shutil.disk_usage(self.root).free)
        except OSError as e:
            raise StorageError('volume reserve unavailable') from e
        if free < add(self.policy.reserve,self.sql.total(),amount(n)):
            raise StorageError('volume reserve')

    def before_sql(self):
        if self.phase != 'cas':
            raise StorageError('invalid quota phase')
        self._admit(self.sql)
        self.phase = 'sql'

    def before_commit(self):
        if self.phase != 'sql':
            raise StorageError('invalid quota phase')
        # Keep the full allowance even if SQLite has already materialized some.
        # This is intentionally conservative; the commit itself may still fail.
        self._free()


class PackWriteAdmission:
    """Shared logical preflight for a configured, cooperatively locked pack writer.

    Not an OS reservation. Only call under the existing operation guard; the
    caller is responsible for other writers, trust state and DB transactions.
    """
    def __init__(self, config, db_file, cas_root):
        if type(config) is not ZipQuota:
            raise StorageError('explicit pack quota required')
        self.db = Path(db_file).absolute()
        self.root = self.db.parent
        if not db_file or Path(cas_root).absolute() != self.root / 'cas':
            raise StorageError('quota requires DB and CAS in one private layout')
        self.policy = config.policy
        self.sql = config.sql

    def before(self, growth):
        observed = inventory(self.root,db_name=self.db.name)
        return admit(self.policy,observed.used,Bytes(),growth,free_bytes=observed.free_bytes)

    def free(self, n=0, *, sql=False):
        try:
            available = amount(shutil.disk_usage(self.root).free)
        except OSError as e:
            raise StorageError('volume reserve unavailable') from e
        if available < add(self.policy.reserve,self.sql.total() if sql else 0,amount(n)):
            raise StorageError('volume reserve')

    def before_asset(self, size):
        # Deliberately conservative: allow both staging and a new object.
        self.before(Bytes(cas=amount(size),staging=size))

    def before_sql(self):
        self.before(self.sql)

    def before_commit(self):
        self.free(sql=True)
