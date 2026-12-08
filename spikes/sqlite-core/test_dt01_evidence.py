import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import check_regression as gate
from dt01_evidence import verify_report

class EvidenceContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.baseline = Path(self.temp.name) / 'baseline.json'
        self.baseline.write_text(gate.render_baseline(['m.T.a', 'm.T.b'], {
            'm.T.b': {'reason':'Windows-only fixture', 'platforms':['win32']}
        }), encoding='utf-8')
        outcomes = {'m.T.a': ('passed',''), 'm.T.b': ('skipped','Windows-only fixture')}
        self.report = {**gate.evaluate(outcomes,gate.load_baseline(self.baseline),'win32'),
                       'evidence_version':1,'baseline_unchanged':True,
                       'baseline_sha256':hashlib.sha256(self.baseline.read_bytes()).hexdigest(),
                       'strict_new':False,'outcomes':[{'id':'m.T.a','outcome':'passed'},
                       {'id':'m.T.b','outcome':'skipped','reason':'Windows-only fixture'}]}

    def test_complete_report(self):
        self.assertEqual(verify_report(self.report,self.baseline,'win32')['executed'],2)

    def test_reject_incomplete_or_inconsistent(self):
        changes = [
            lambda r:r.update(baseline_sha256='0'*64),
            lambda r:r.update(baseline_unchanged=False),
            lambda r:r.update(platform='linux'),
            lambda r:r.update(executed=3),
            lambda r:r['outcomes'].pop(),
            lambda r:r['outcomes'].append(copy.deepcopy(r['outcomes'][0])),
            lambda r:r['outcomes'][0].update(outcome='failed'),
            lambda r:r['outcomes'][0].update(outcome='expected_failure'),
            lambda r:r['outcomes'][1].update(reason='other'),
            lambda r:r.update(missing=['m.T.b']),
            lambda r:r.pop('strict_new'),
        ]
        for change in changes:
            report=copy.deepcopy(self.report)
            change(report)
            with self.subTest(report=report):
                with self.assertRaises(ValueError):
                    verify_report(report,self.baseline,'win32')

    def test_platform_and_baseline_binding(self):
        with self.assertRaises(ValueError):
            verify_report(self.report,self.baseline,'linux')
        self.baseline.write_text(gate.render_baseline(['m.T.a'],{}),encoding='utf-8')
        with self.assertRaises(ValueError):
            verify_report(self.report,self.baseline,'win32')
