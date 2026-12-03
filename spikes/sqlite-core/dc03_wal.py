"""DC-03 WAL diagnostics and cooperative read budgets; trusted infrastructure only."""
from contextlib import contextmanager
from dataclasses import dataclass
from math import isfinite
import sqlite3
from time import monotonic

from dc03_connections import Busy, Connections


class ReadDeadline(TimeoutError):
    pass


@dataclass(frozen=True)
class Checkpoint:
    journal: str
    busy: int | None
    log_frames: int | None
    copied_frames: int | None
    elapsed_ms: float

    @property
    def remaining_frames(self):
        if self.log_frames is None or self.copied_frames is None:
            return None
        return self.log_frames - self.copied_frames


def _checkpoint_authorizer(action, first, second, database, source):
    # Dedicated capability, not a general bypass of the business authorizer.
    if (action == sqlite3.SQLITE_PRAGMA and (first or '').lower() == 'wal_checkpoint'
            and (second or '').lower() == 'passive' and database == 'main' and source is None):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


class ManagedConnections(Connections):
    def __init__(self, factory, *, reader_budget, **limits):
        if isinstance(reader_budget, bool) or not isfinite(reader_budget) or reader_budget <= 0:
            raise ValueError('positive finite reader budget required')
        self.reader_budget = reader_budget
        self.active_reads = {}
        super().__init__(factory, **limits)

    @contextmanager
    def reader(self):
        token = object()
        with super().reader() as db:
            started = monotonic()
            with self.cv:
                self.active_reads[token] = started
            try:
                yield db
            finally:
                with self.cv:
                    del self.active_reads[token]

    def reader_status(self):
        with self.cv:
            now = monotonic()
            ages = tuple(now - start for start in self.active_reads.values())
        return {'oldest_seconds': max(ages, default=0.0),
                'overdue': sum(age >= self.reader_budget for age in ages)}

    def read(self, operation):
        """Cooperative SQL deadline. Does not forcibly interrupt Python or OS I/O."""
        if not callable(operation):
            raise ValueError('operation required')
        deadline = monotonic() + self.reader_budget
        with self.reader() as db:
            def expired():
                return monotonic() >= deadline
            db.set_progress_handler(expired, 100)
            try:
                if expired():
                    raise ReadDeadline('reader deadline exceeded')
                value = operation(db)
                if expired():
                    raise ReadDeadline('reader deadline exceeded')
                return value  # trusted caller must return a detached value
            except sqlite3.OperationalError as exc:
                if getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT and expired():
                    raise ReadDeadline('reader deadline exceeded') from exc
                raise
            finally:
                # Remove handler before factory rollback and close.
                db.set_progress_handler(None, 0)

    def checkpoint_if_idle(self):
        """One opportunistic PASSIVE attempt through the existing writer queue."""
        with self.cv:
            if self.jobs:
                raise Busy('writer is not idle')
            return self.submit(self._checkpoint, size=1)

    @staticmethod
    def _checkpoint(db):
        start = monotonic()
        journal = db.execute('PRAGMA journal_mode').fetchone()[0]
        if journal != 'wal':
            return Checkpoint(journal, None, None, None, (monotonic() - start) * 1000)
        # The lease is fresh and private to this operation, and is closed by
        # the factory immediately afterwards. No caller receives the handle.
        db.set_authorizer(_checkpoint_authorizer)
        busy, log, copied = db.execute('PRAGMA main.wal_checkpoint(PASSIVE)').fetchone()
        if busy not in (0, 1) or log < 0 or copied < 0 or copied > log:
            raise RuntimeError('invalid or unavailable checkpoint result')
        return Checkpoint(journal, busy, log, copied, (monotonic() - start) * 1000)
