"""Lab-only sampled RSS sum, not a simultaneous kernel high-water mark."""
import os
import threading
import time

class TreeSampler:
    def __init__(self, pid=None, interval=.01):
        import psutil
        self.psutil = psutil
        self.root = psutil.Process(pid or os.getpid())
        self.interval = interval
        self.stop = threading.Event()
        self.thread = None
        self.samples = []
        self.missed = 0

    def _sample(self):
        try:
            processes = [self.root, *self.root.children(recursive=True)]
            rss = 0
            count = 0
            for proc in processes:
                try:
                    rss += proc.memory_info().rss
                    count += 1
                except (self.psutil.NoSuchProcess, self.psutil.AccessDenied):
                    self.missed += 1
            if count:
                self.samples.append((time.monotonic_ns(), rss, count))
        except (self.psutil.NoSuchProcess, self.psutil.AccessDenied):
            self.missed += 1

    def _loop(self):
        while not self.stop.wait(self.interval):
            self._sample()

    def __enter__(self):
        self._sample()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()
        self._sample()

    def result(self):
        if not self.samples:
            raise RuntimeError('no RSS observations')
        return dict(sampled_tree_rss_peak_bytes=max(s[1] for s in self.samples),
                    rss_sample_count=len(self.samples),
                    rss_peak_process_count=max(s[2] for s in self.samples),
                    rss_missed_process_reads=self.missed,
                    rss_interval_target_ms=self.interval * 1000,
                    rss_max_gap_ms=max((b[0]-a[0] for a,b in zip(self.samples,self.samples[1:])),default=0)/1e6)
