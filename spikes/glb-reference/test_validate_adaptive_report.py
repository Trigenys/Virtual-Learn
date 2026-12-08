import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from validate_adaptive_report import validate


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'baseline.json'
            subprocess.run([sys.executable, str(Path(__file__).with_name('run_adaptive_lab.py')), '--baseline', '--output', str(report)], check=True, capture_output=True, timeout=30)
            cls.report = json.loads(report.read_text(encoding='utf-8'))

    def test_baseline(self):
        self.assertEqual(validate(self.report, True)['samples'], 48)

    def test_baseline_is_not_full(self):
        with self.assertRaises(ValueError):
            validate(self.report)

    def test_mutations(self):
        mutations = [
            lambda x: x.update(codec_status='EXECUTED'),
            lambda x: x.update(harness_blob='bad'),
            lambda x: x['cases'].pop(),
            lambda x: x['cases'][0]['rows'][0]['samples'].pop(),
            lambda x: x['cases'][0]['rows'][0]['samples'][0].update(bytes=999),
            lambda x: x['cases'][0]['rows'][0]['samples'][0].update(sha256='0'*64),
        ]
        for n, mutate in enumerate(mutations):
            with self.subTest(mutation=n):
                report = copy.deepcopy(self.report)
                mutate(report)
                with self.assertRaises(ValueError):
                    validate(report, True)


if __name__ == '__main__':
    unittest.main()
