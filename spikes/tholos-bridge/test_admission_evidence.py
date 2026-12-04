import copy
import unittest
from admission_evidence import analyze, MODES

def fixture():
    modes = {}
    for i, mode in enumerate(MODES):
        modes[mode] = dict(archive_sha256='zip' if i==0 else 'tholos',
            archive_bytes=100 if i==0 else 80,
            samples=[dict(wall_ns=100-i*10,sampled_tree_rss_peak_bytes=1000-i*10,
                          staging_logical_peak_bytes=300-i*10) for _ in range(12)])
    return dict(schema='vl-st07-differential/1',build_profile='release',source_commit='fixture',
        repetitions=12,corpora=[dict(name='fixture',formats=modes,execution_order=[list(MODES) for _ in range(12)])])

class EvidenceTests(unittest.TestCase):
    def test_paired_comparison_and_frontier(self):
        result=analyze(fixture())['corpora'][0]
        self.assertEqual(result['descriptive_pareto_frontier'],['tholos-stream'])
        self.assertEqual(result['stream_comparisons']['zip32']['stream_faster_pairs'],12)
        self.assertAlmostEqual(result['stream_comparisons']['zip32']['median_paired_ratio'],.7)

    def test_incomplete_pairs_refused(self):
        data=fixture()
        data['corpora'][0]['formats']['tholos-stream']['samples'].pop()
        with self.assertRaises(ValueError): analyze(data)

    def test_mismatched_physical_variant_refused(self):
        data=fixture()
        data['corpora'][0]['formats']['tholos-stream']['archive_sha256']='other'
        with self.assertRaises(ValueError): analyze(data)

    def test_invalid_measurement_refused(self):
        data=fixture()
        data['corpora'][0]['formats']['tholos-stream']['samples'][0]['wall_ns']=0
        with self.assertRaises(ValueError): analyze(data)

if __name__=='__main__': unittest.main()
