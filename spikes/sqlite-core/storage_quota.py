"""ST-08 pure quota admission candidate, independent of engine/transport.

No filesystem reservation, inventory or writer mediation: caller must obtain
fresh, disjoint, same-volume accounting under its trusted writer operation.
"""
from dataclasses import dataclass, fields
from local_cas import StorageError, hash_name

MAX = (1 << 63) - 1


def amount(n):
    if type(n) is not int or not 0 <= n <= MAX:
        raise StorageError('invalid byte count')
    return n


def add(*values):
    return amount(sum(amount(v) for v in values))


@dataclass(frozen=True)
class Bytes:
    db: int = 0
    wal: int = 0
    journal: int = 0  # rollback journal and shm sidecars
    cas: int = 0
    staging: int = 0
    cache: int = 0
    backups: int = 0
    other: int = 0

    def __post_init__(self):
        self.total()

    def total(self):
        return add(*(getattr(self, f.name) for f in fields(self)))

    def plus(self, other):
        if type(other) is not Bytes:
            raise StorageError('invalid byte vector')
        return Bytes(**{f.name: add(getattr(self, f.name), getattr(other, f.name))
                        for f in fields(self)})


@dataclass(frozen=True)
class Quota:
    category: Bytes
    global_bytes: int
    reserve: int

    def __post_init__(self):
        if type(self.category) is not Bytes:
            raise StorageError('invalid category caps')
        amount(self.global_bytes)
        amount(self.reserve)
        if self.global_bytes == 0 or self.reserve == 0:
            raise StorageError('explicit positive global quota and reserve required')


def admit(policy, used, pending, request, *, free_bytes):
    """Conservative all-at-once headroom calculation, never an OS guarantee.

    'pending' is additional unmaterialized growth already granted to others;
    it excludes bytes already included in 'used' or consumed from free space.
    'request' is worst-case additional coexisting logical bytes for this op.
    """
    if type(policy) is not Quota or any(type(v) is not Bytes for v in (used,pending,request)):
        raise StorageError('invalid quota input')
    amount(free_bytes)
    projected = used.plus(pending).plus(request)
    for f in fields(projected):
        if getattr(projected,f.name) > getattr(policy.category,f.name):
            raise StorageError('category quota: '+f.name)
    if projected.total() > policy.global_bytes:
        raise StorageError('global quota')
    if free_bytes < add(policy.reserve,pending.total(),request.total()):
        raise StorageError('volume reserve')
    return projected


def zip_import_growth(archive_bytes, manifest_bytes, assets, *, db_growth, wal_growth, journal_growth=0):
    """Conservative ZIP32 plan, even when CAS already contains the objects.

    Assets are trusted (digest, size) pairs from an authorized manifest.
    Unique bytes stage once, then LocalCAS.put copies each object once.
    Snapshot and full decoded staging can coexist; conservatively sum all
    phases and allow an extra full unique asset set for CAS plus largest
    per-object CAS scratch. Caller supplies DB/WAL/journal allowance.
    """
    amount(archive_bytes)
    amount(manifest_bytes)
    if not archive_bytes or not manifest_bytes:
        raise StorageError('empty archive or manifest')
    unique = {}
    for digest, size in assets:
        hash_name(digest)
        amount(size)
        if unique.setdefault(digest,size) != size:
            raise StorageError('conflicting asset size')
    total = add(*unique.values())
    scratch = max(unique.values(), default=0)
    return Bytes(db=amount(db_growth), wal=amount(wal_growth), journal=amount(journal_growth),
                 cas=total, staging=add(archive_bytes,manifest_bytes,total,scratch))
