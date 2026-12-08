import unittest
from storage_sqlite_calibration import HERE, schema, run_case


class CalibrationTests(unittest.TestCase):
    def test_pinned_reader_blocks_checkpoint_progress(self):
        scripts = schema(HERE)
        clear = run_case(scripts, 1024, 'WAL', 0, 32, 32, 1)
        pinned = run_case(scripts, 1024, 'WAL-reader', 0, 32, 32, 1)
        self.assertGreater(clear['checkpoint'][1], 0)
        self.assertEqual(clear['checkpoint'][1], clear['checkpoint'][2])
        self.assertGreater(pinned['checkpoint'][1], 0)
        self.assertEqual(pinned['checkpoint'][2], 0)

    def test_rollback_journal_observed(self):
        report = run_case(schema(HERE), 4096, 'DELETE', 0, 32, 32, 1)
        self.assertGreater(report['growth']['journal'], 0)
        self.assertEqual(report['growth']['wal'], 0)
        self.assertIsNone(report['checkpoint'])


if __name__ == '__main__':
    unittest.main()
