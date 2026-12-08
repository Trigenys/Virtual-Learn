"""Static contract for the inactive shared qualification model."""
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
MODEL=ROOT/'docs/architecture/quality/examples/shared-qualification.yml'

def allocation(st06,dt01,reduced):
    if reduced and not st06:
        raise ValueError('invalid selector')
    st = ['Linux'] if st06 and reduced else ['Linux','Windows'] if st06 else []
    sql = ['Windows'] if dt01 and st06 and reduced else ['Linux','Windows'] if dt01 and not st06 else []
    return st,sql

class SharedQualificationContract(unittest.TestCase):
    def test_matrix_truth_table(self):
        for st06,dt01,reduced,expected in [
            (False,False,False,([],[])),
            (False,True,False,([],['Linux','Windows'])),
            (True,False,False,(['Linux','Windows'],[])),
            (True,True,False,(['Linux','Windows'],[])),
            (True,False,True,(['Linux'],[])),
            (True,True,True,(['Linux'],['Windows'])),
        ]:
            with self.subTest(st06=st06,dt01=dt01,reduced=reduced):
                actual=allocation(st06,dt01,reduced)
                self.assertEqual(actual,expected)
                self.assertEqual(len(set(actual[0]+actual[1])),len(actual[0]+actual[1]))
                if dt01:
                    self.assertEqual(set(actual[0]+actual[1]),{'Linux','Windows'})
        with self.assertRaises(ValueError):
            allocation(False,True,True)

    def test_model_keeps_all_owner_checks_and_is_inactive(self):
        s=MODEL.read_text(encoding='utf-8')
        self.assertIn("inputs.dt01 && (!inputs.st06 || inputs.reduced_linux)",s)
        self.assertIn("host_drift_in_qualification: \${{ !inputs.reduced_linux }}",s)
        self.assertIn("needs: [security-evidence, qualification, sql-tests]",s)
        self.assertEqual(s.count('--require-baseline --evidence'),2)
        self.assertEqual(s.count('python spikes/sqlite-core/dt01_evidence.py'),2)
        self.assertIn('Package the qualified prebuilt authority image',s)
        self.assertIn('NVD_API_KEY:',s)
        self.assertNotIn('  pull_request:',s)
        self.assertNotIn('  push:',s)
        self.assertNotIn('  workflow_dispatch:',s)
