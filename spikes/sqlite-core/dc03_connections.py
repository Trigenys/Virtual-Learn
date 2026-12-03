"""DC-03 reference scheduler for trusted infrastructure, one instance per local DB.
No raw SQL API for UI, no cross-process lock, no automatic retry or checkpoint.
"""
from collections import deque
from concurrent.futures import Future
from contextlib import contextmanager
from threading import Condition, Thread, current_thread
from time import monotonic


class Busy(RuntimeError):
    pass


class Closed(RuntimeError):
    pass


class Connections:
    def __init__(self, factory, *, max_jobs, max_bytes, max_readers):
        if any(type(n) is not int or n <= 0 for n in (max_jobs, max_bytes, max_readers)):
            raise ValueError('positive integer limits required')
        self.factory = factory
        self.max_jobs, self.max_bytes, self.max_readers = max_jobs, max_bytes, max_readers
        self.cv, self.queue = Condition(), deque()
        self.jobs = self.bytes = self.readers = 0
        self.completion_failures = 0
        self.accepting = True
        self.worker = Thread(target=self._run, name='sqlite-writer', daemon=False)
        self.worker.start()

    def submit(self, operation, *, size):
        """Trusted operation; size must bound its retained payload. Never wait for capacity."""
        if current_thread() is self.worker:
            raise Busy('recursive writer submission')
        if not callable(operation) or type(size) is not int or size <= 0:
            raise ValueError('invalid operation or size')
        with self.cv:
            if not self.accepting or not self.worker.is_alive():
                raise Closed('admission closed or writer unavailable')
            if self.jobs >= self.max_jobs or self.bytes + size > self.max_bytes:
                raise Busy('writer capacity exceeded')
            future = Future()
            self.queue.append((operation, size, future))
            self.jobs += 1
            self.bytes += size
            self.cv.notify_all()
            return future

    def _run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.queue or not self.accepting)
                if not self.queue:
                    return
                operation, size, future = self.queue.popleft()
            value = error = None
            running = future.set_running_or_notify_cancel()
            try:
                if running:
                    with self.factory.lease('writer') as db:
                        value = operation(db)
                        if db.in_transaction:
                            raise RuntimeError('operation left transaction open')
            except BaseException as exc:
                error = exc
            finally:
                with self.cv:
                    self.jobs -= 1
                    self.bytes -= size
                    self.cv.notify_all()
            # Completion outside the lock; callbacks must be nonblocking.
            if running:
                try:
                    if error is None:
                        future.set_result(value)
                    else:
                        future.set_exception(error)
                except BaseException:
                    # Future completes before invoking callbacks. A callback
                    # must not kill the worker and strand accepted operations.
                    with self.cv:
                        self.completion_failures += 1
            del operation, future, value, error

    @contextmanager
    def reader(self):
        """Call on a background worker; never hand a lease to another thread."""
        with self.cv:
            if not self.accepting or not self.worker.is_alive():
                raise Closed('admission closed or writer unavailable')
            if self.readers >= self.max_readers:
                raise Busy('reader capacity exceeded')
            self.readers += 1
        try:
            with self.factory.lease('reader') as db:
                yield db
        finally:
            with self.cv:
                self.readers -= 1
                self.cv.notify_all()

    def snapshot(self):
        with self.cv:
            return dict(jobs=self.jobs, bytes=self.bytes, readers=self.readers,
                        accepting=self.accepting, completion_failures=self.completion_failures)

    def close(self, timeout):
        """Stop admission, drain accepted jobs and readers; False means NOT quiescent."""
        if current_thread() is self.worker:
            raise Busy('writer cannot join itself')
        if not 0 <= timeout < float('inf'):
            raise ValueError('finite nonnegative timeout required')
        deadline = monotonic() + timeout
        with self.cv:
            self.accepting = False
            self.cv.notify_all()
        self.worker.join(max(0, deadline - monotonic()))
        with self.cv:
            return (not self.worker.is_alive() and self.jobs == 0 and not self.queue and self.cv.wait_for(
                lambda: self.readers == 0, timeout=max(0, deadline - monotonic())))
