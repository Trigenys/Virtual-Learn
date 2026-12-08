import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import check_regression as gate

SCRIPT = Path(gate.__file__).resolve()

GREEN = '''
import unittest
class A(unittest.TestCase):
    def test_one(self): pass
    def test_two(self): pass
'''


class GateFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.baseline = self.dir / 'test_baseline.json'

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, body):
        (self.dir / name).write_text(textwrap.dedent(body), encoding='utf-8')

    def run_gate(self, *extra):
        cmd = [sys.executable, str(SCRIPT), '--start', str(self.dir), *extra]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60)

    def set_baseline(self, tests, skips=None):
        self.baseline.write_text(gate.render_baseline(tests, skips or {}), encoding='utf-8')


class GateBehaviour(GateFixture):
    ONE = 'test_alpha.A.test_one'
    TWO = 'test_alpha.A.test_two'

    def test_green_run_matches_baseline(self):
        self.write('test_alpha.py', GREEN)
        self.set_baseline([self.ONE, self.TWO])
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('2 executed, 2 passed, 0 skipped', proc.stdout)

    def test_failure_is_a_regression(self):
        self.write('test_alpha.py', GREEN.replace('def test_two(self): pass', 'def test_two(self): self.fail("x")'))
        self.set_baseline([self.ONE, self.TWO])
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 1)
        self.assertIn('BROKEN failed: ' + self.TWO, proc.stdout)

    def test_removed_test_is_a_regression(self):
        self.write('test_alpha.py', GREEN.replace('    def test_two(self): pass\n', ''))
        self.set_baseline([self.ONE, self.TWO])
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 1)
        self.assertIn('MISSING from suite: ' + self.TWO, proc.stdout)

    def test_import_error_is_a_regression(self):
        self.write('test_alpha.py', GREEN)
        self.write('test_beta.py', 'import module_that_does_not_exist\n')
        self.set_baseline([self.ONE, self.TWO])
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 1)
        self.assertIn('BROKEN error: unittest.loader._FailedTest.test_beta', proc.stdout)

    def test_unallowed_skip_is_a_regression(self):
        self.write('test_alpha.py', GREEN.replace('def test_two(self): pass', 'def test_two(self): self.skipTest("no tool")'))
        self.set_baseline([self.ONE, self.TWO])
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 1)
        self.assertIn('UNEXPECTED SKIP: ' + self.TWO, proc.stdout)

    def test_allowed_skip_is_green(self):
        self.write('test_alpha.py', GREEN.replace('def test_two(self): pass', 'def test_two(self): self.skipTest("no tool")'))
        self.set_baseline([self.ONE, self.TWO], {self.TWO: {'reason': 'no tool', 'platforms': []}})
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_new_test_is_reported_and_strict_mode_fails(self):
        self.write('test_alpha.py', GREEN)
        self.set_baseline([self.ONE])
        proc = self.run_gate()
        self.assertEqual(proc.returncode, 0)
        self.assertIn('NEW (not in baseline): ' + self.TWO, proc.stdout)
        self.assertEqual(self.run_gate('--strict-new').returncode, 1)

    def test_update_is_idempotent(self):
        self.write('test_alpha.py', GREEN)
        first = self.run_gate('--update')
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn('baseline updated', first.stdout)
        content = self.baseline.read_bytes()
        second = self.run_gate('--update')
        self.assertIn('baseline unchanged', second.stdout)
        self.assertEqual(self.baseline.read_bytes(), content)
        self.assertEqual(json.loads(content)['tests'], [self.ONE, self.TWO])

    def test_update_refused_when_red(self):
        self.write('test_alpha.py', GREEN.replace('def test_two(self): pass', 'def test_two(self): self.fail("x")'))
        proc = self.run_gate('--update')
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(self.baseline.exists())

    def test_report_file(self):
        self.write('test_alpha.py', GREEN)
        self.set_baseline([self.ONE, self.TWO])
        report = self.dir / 'report.json'
        self.assertEqual(self.run_gate('--report', str(report)).returncode, 0)
        data = json.loads(report.read_text(encoding='utf-8'))
        self.assertEqual((data['executed'], data['passed'], data['missing']), (2, 2, []))
        self.assertIn('sqlite', data)

    def test_evidence_contains_outcomes_and_requires_baseline(self):
        self.write('test_alpha.py', GREEN)
        report = self.dir / 'report.json'
        self.assertEqual(self.run_gate('--require-baseline','--evidence','--report',str(report)).returncode,2)
        self.set_baseline([self.ONE,self.TWO])
        self.assertEqual(self.run_gate('--require-baseline','--evidence','--report',str(report)).returncode,0)
        data = json.loads(report.read_text(encoding='utf-8'))
        self.assertEqual(data['evidence_version'],1)
        self.assertTrue(data['baseline_unchanged'])
        self.assertEqual([x['id'] for x in data['outcomes']],[self.ONE,self.TWO])
        self.assertEqual(self.run_gate('--evidence','--report',str(report)).returncode,2)

    def test_unsupported_baseline_is_a_usage_error(self):
        self.write('test_alpha.py', GREEN)
        self.baseline.write_text('{"version": 99, "tests": []}', encoding='utf-8')
        self.assertEqual(self.run_gate().returncode, 2)


class SkipPolicy(unittest.TestCase):
    def test_platform_bound_skip(self):
        baseline = {'tests': ['m.T.t'], 'allowed_skips': {'m.T.t': {'reason': 'r', 'platforms': ['win32']}}}
        outcomes = {'m.T.t': ('skipped', 'r')}
        self.assertEqual(gate.evaluate(outcomes, baseline, 'win32')['unexpected_skips'], [])
        self.assertEqual(len(gate.evaluate(outcomes, baseline, 'linux')['unexpected_skips']), 1)

    def test_reason_must_match(self):
        baseline = {'tests': ['m.T.t'], 'allowed_skips': {'m.T.t': {'reason': 'r', 'platforms': []}}}
        report = gate.evaluate({'m.T.t': ('skipped', 'other')}, baseline, 'linux')
        self.assertEqual(len(report['unexpected_skips']), 1)


class RepositoryBaseline(unittest.TestCase):
    def test_committed_baseline_is_valid_and_sorted(self):
        path = Path(gate.__file__).resolve().parent / 'test_baseline.json'
        baseline = gate.load_baseline(path)
        self.assertEqual(baseline['tests'], sorted(baseline['tests']))
        self.assertEqual(path.read_text(encoding='utf-8'),
                         gate.render_baseline(baseline['tests'], baseline['allowed_skips']))


if __name__ == '__main__':
    unittest.main()
