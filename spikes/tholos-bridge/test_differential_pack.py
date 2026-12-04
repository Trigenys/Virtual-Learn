import unittest
import importlib.util
import subprocess
import sys
import time
from differential_pack import corpus, sha, summarize


class ProtocolTests(unittest.TestCase):
    def test_corpus_is_reproducible_and_distinct(self):
        a = [(name, list(map(sha, values))) for name, values in corpus()]
        b = [(name, list(map(sha, values))) for name, values in corpus()]
        self.assertEqual(a, b)
        self.assertEqual(len(a), 5)
        for _, digests in a:
            self.assertEqual(len(set(digests)), len(digests))

    @unittest.skipUnless(importlib.util.find_spec('psutil'), 'lab sampler not installed')
    def test_sampler_observes_live_child(self):
        from tree_sampler import TreeSampler
        with subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2)']) as child:
            with TreeSampler() as sampler:
                time.sleep(.15)
            child.terminate()
        result = sampler.result()
        self.assertGreater(result['sampled_tree_rss_peak_bytes'], 0)
        self.assertGreaterEqual(result['rss_peak_process_count'], 2)
        self.assertGreaterEqual(result['rss_sample_count'], 2)

    def test_summary_does_not_invent_tail_precision(self):
        self.assertIsNone(summarize([{'wall_ns': i} for i in range(5)])['p99_ns'])
        result = summarize([{'wall_ns': i} for i in range(1, 101)])
        self.assertEqual(result['p95_ns'], 95)
        self.assertEqual(result['p99_ns'], 99)
        self.assertEqual(result['median_ns'], 50.5)


if __name__ == '__main__':
    unittest.main()
