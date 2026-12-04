import unittest
from differential_pack import corpus, sha, summarize


class ProtocolTests(unittest.TestCase):
    def test_corpus_is_reproducible_and_distinct(self):
        a = [(name, list(map(sha, values))) for name, values in corpus()]
        b = [(name, list(map(sha, values))) for name, values in corpus()]
        self.assertEqual(a, b)
        self.assertEqual(len(a), 4)
        for _, digests in a:
            self.assertEqual(len(set(digests)), len(digests))

    def test_summary_does_not_invent_tail_precision(self):
        self.assertIsNone(summarize([{'wall_ns': i} for i in range(5)])['p99_ns'])
        result = summarize([{'wall_ns': i} for i in range(1, 101)])
        self.assertEqual(result['p95_ns'], 95)
        self.assertEqual(result['p99_ns'], 99)
        self.assertEqual(result['median_ns'], 50.5)


if __name__ == '__main__':
    unittest.main()
