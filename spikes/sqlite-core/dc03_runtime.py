"""Reference runtime policy and cooperative DB-06 maintenance entry point."""
from collections import deque
from contextlib import contextmanager
from math import isfinite
from pathlib import Path
from shutil import disk_usage
from threading import Lock
from time import monotonic

from dc03_connections import Busy, Connections
from dc03_owner import InstallationOwner, OwnedConnections


class DiskPressure(Busy):
    pass


class QueueExpired(Busy):
    pass


@contextmanager
def maintenance(installation):
    """Existing database only; operator must close every handle inside scope."""
    with InstallationOwner(installation.root):
        yield installation.path()


def migrate_existing(installation, runner, profile, **options):
    with maintenance(installation) as path:
        return runner.migrate(path, profile, **options)


class RuntimeConnections(OwnedConnections):
    """Explicit candidate budgets, no hidden retries or automatic data loss."""
    def __init__(self, factory, *, reserve_bytes, wal_notice_bytes,
                 max_queue_age, checkpoint_interval, sample_limit=128, **limits):
        if any(type(n) is not int or n <= 0 for n in (reserve_bytes, wal_notice_bytes, sample_limit)):
            raise ValueError('positive integer resource limits required')
        if any(isinstance(n, bool) or not isfinite(n) or n <= 0 for n in (max_queue_age, checkpoint_interval)):
            raise ValueError('positive finite time budgets required')
        self.installation = getattr(factory, 'factory', factory).installation
        self.reserve_bytes, self.wal_notice_bytes = reserve_bytes, wal_notice_bytes
        self.max_queue_age, self.checkpoint_interval = max_queue_age, checkpoint_interval
        self.samples, self.metrics_lock = deque(maxlen=sample_limit), Lock()
        self.last_checkpoint = float('-inf')
        super().__init__(factory, **limits)

    def pressure(self):
        """Call on background worker, not UI. Advisory snapshots, not reservations."""
        path = self.installation.path()
        free = disk_usage(path.parent).free
        try:
            wal = Path(str(path) + '-wal').stat().st_size
        except FileNotFoundError:
            wal = 0
        return dict(free_bytes=free, wal_bytes=wal, low_disk=free < self.reserve_bytes,
                    wal_notice=wal >= self.wal_notice_bytes)

    def submit(self, operation, *, size):
        if not callable(operation):
            raise ValueError('operation required')
        accepted = monotonic()
        def guarded(db):
            started = monotonic()
            outcome = 'failed'
            try:
                if started - accepted >= self.max_queue_age:
                    raise QueueExpired('queue/open budget exceeded; operation not started')
                if self.pressure()['free_bytes'] < self.reserve_bytes + size:
                    raise DiskPressure('disk reserve at risk; operation not started')
                value = operation(db)
                outcome = 'returned'
                return value
            except (DiskPressure, QueueExpired):
                outcome = 'refused'
                raise
            finally:
                with self.metrics_lock:
                    self.samples.append((started-accepted, monotonic()-started, outcome))
        return super().submit(guarded, size=size)

    def metrics(self):
        """Bounded recent window; queue/open and callback time, not commit receipt."""
        with self.metrics_lock:
            return tuple(self.samples)

    def checkpoint_if_idle(self):
        # Maintenance bypasses business write admission to allow recovery under
        # pressure. Only the existing narrow PASSIVE capability is used.
        with self.cv:
            if self.jobs:
                raise Busy('writer is not idle')
            return Connections.submit(self, self._checkpoint, size=1)

    def maintenance_tick(self):
        """Trusted background caller; no internal timer or retry storm."""
        with self.cv:
            now = monotonic()
            if now - self.last_checkpoint < self.checkpoint_interval:
                return None
            self.last_checkpoint = now
        pressure = self.pressure()
        if self.installation.journal != 'wal' or not (pressure['wal_notice'] or pressure['low_disk']):
            return None
        try:
            return self.checkpoint_if_idle()
        except Busy:
            return None
