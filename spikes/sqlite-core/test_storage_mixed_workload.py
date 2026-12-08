import unittest
from storage_mixed_workload import run_case, SAVE_COUNT, PACK_COUNT


class MixedWorkloadTests(unittest.TestCase):
    def test_mixed_short_preserves_all_operations(self):
        report=run_case(1024,'mixed-short',1)
        self.assertEqual(report['saves_verified'],SAVE_COUNT)
        self.assertEqual(report['packs_verified'],10+PACK_COUNT)
        self.assertEqual(len(report['reads']),SAVE_COUNT)
        self.assertEqual(report['final_after'][1],report['final_after'][2])

    def test_pinned_reader_retains_debt_until_release(self):
        report=run_case(4096,'mixed-pinned',1)
        self.assertEqual(report['pinned_counts'],[10,10])
        self.assertGreater(report['final_before'][1]-report['final_before'][2],0)
        self.assertEqual(report['final_after'][1],report['final_after'][2])
        self.assertEqual(report['saves_verified'],SAVE_COUNT)


if __name__=='__main__': unittest.main()
