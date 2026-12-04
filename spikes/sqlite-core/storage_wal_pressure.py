"""ST-08 advisory policy for deferrable pack operations, independent of DC-03.

Observations are supplied by the existing maintenance owner. No checkpoint,
connection, retry, deletion, or hard reservation is performed here.
"""
from dataclasses import dataclass
from enum import Enum

MAX = (1 << 63) - 1


def count(n):
    if type(n) is not int or not 0 <= n <= MAX:
        raise ValueError('invalid pressure measurement')
    return n


class Decision(str, Enum):
    READY = 'ready'
    MAINTENANCE = 'maintenance'
    DEFER = 'defer'
    UNKNOWN = 'unknown'


@dataclass(frozen=True)
class Policy:
    notice_frames: int
    stop_frames: int
    max_age_ns: int

    def __post_init__(self):
        if not 0 < count(self.notice_frames) < count(self.stop_frames):
            raise ValueError('ordered positive debt thresholds required')
        if not count(self.max_age_ns):
            raise ValueError('positive sample age required')


@dataclass(frozen=True)
class Sample:
    # generation identifies the exact installation/owner epoch; an old
    # checkpoint result must not be used after restore or owner replacement.
    generation: str
    observed_ns: int
    journal: str
    busy: int | None
    log_frames: int | None
    copied_frames: int | None

    def __post_init__(self):
        if type(self.generation) is not str or not self.generation:
            raise ValueError('generation required')
        count(self.observed_ns)
        if self.journal == 'delete':
            if any(x is not None for x in (self.busy,self.log_frames,self.copied_frames)):
                raise ValueError('rollback journal has no WAL sample')
        elif self.journal == 'wal':
            if type(self.busy) is not int or self.busy not in (0,1):
                raise ValueError('invalid checkpoint status')
            if count(self.copied_frames) > count(self.log_frames):
                raise ValueError('invalid checkpoint frame counts')
        else:
            raise ValueError('unsupported journal')


def assess(policy, sample, *, generation, now_ns, free_bytes, reserve_bytes,
           growth_bytes, wal_bytes, wal_cap_bytes, wal_growth_bytes):
    """Advisory classification, never authorization or a commit receipt.

    'growth_bytes' includes all planned additional bytes; WAL growth is also
    checked against its own cap, not added a second time to disk growth.
    A complete checkpoint may retain a large reusable WAL file. Frame debt
    is sampled, not proof of reader identity or current snapshot state.
    """
    if type(policy) is not Policy or type(generation) is not str or not generation:
        raise ValueError('explicit policy and generation required')
    for value in (now_ns,free_bytes,reserve_bytes,growth_bytes,wal_bytes,wal_cap_bytes,wal_growth_bytes):
        count(value)
    if not reserve_bytes or not wal_cap_bytes or wal_growth_bytes > growth_bytes:
        raise ValueError('invalid capacity policy')
    if free_bytes < reserve_bytes + growth_bytes or wal_bytes + wal_growth_bytes > wal_cap_bytes:
        return Decision.DEFER, 'capacity'
    if type(sample) is not Sample or sample.generation != generation:
        return Decision.UNKNOWN, 'missing or wrong generation'
    age = now_ns - sample.observed_ns
    if age < 0 or age > policy.max_age_ns:
        return Decision.UNKNOWN, 'stale or future observation'
    if sample.journal == 'delete':
        return Decision.READY, 'rollback journal; no WAL debt'
    debt = sample.log_frames - sample.copied_frames
    if sample.busy or debt >= policy.stop_frames:
        return Decision.DEFER, 'checkpoint busy or high debt'
    if debt >= policy.notice_frames:
        return Decision.MAINTENANCE, 'checkpoint debt'
    return Decision.READY, 'observed debt below notice'
