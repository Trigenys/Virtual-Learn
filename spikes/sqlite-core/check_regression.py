"""DT-01 non-regression gate for the SQLite spike test suite.

Runs unittest discovery and compares the executed tests with a versioned
baseline. The gate fails when a test fails, errors, succeeds unexpectedly,
disappears from the suite, or is skipped without an explicit allowance.
New tests are reported; ``--update`` folds them into the baseline.

Usage:
  python check_regression.py [--start DIR] [--baseline FILE] [--report FILE]
                             [--update] [--strict-new]
Exit codes: 0 green, 1 regression, 2 usage or baseline error.
"""
import argparse
import hashlib
import json
import platform
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE_VERSION = 1


class BaselineError(Exception):
    pass


class _Recorder(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}

    def _set(self, test, outcome, detail=''):
        self.outcomes[test.id()] = (outcome, detail)

    def addSuccess(self, test):
        super().addSuccess(test)
        self._set(test, 'passed')

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._set(test, 'failed', self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._set(test, 'error', self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._set(test, 'skipped', reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._set(test, 'expected_failure')

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._set(test, 'unexpected_success')

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            kind = 'failed' if issubclass(err[0], test.failureException) else 'error'
            self.outcomes[test.id()] = (kind, self._exc_info_to_string(err, test))


def run_suite(start, pattern='test_*.py', stream=None):
    start = Path(start).resolve()
    sys.path.insert(0, str(start))
    try:
        suite = unittest.defaultTestLoader.discover(str(start), pattern=pattern, top_level_dir=str(start))
        runner = unittest.TextTestRunner(stream=stream or sys.stderr, verbosity=1, resultclass=_Recorder)
        began = time.monotonic()
        result = runner.run(suite)
        elapsed = time.monotonic() - began
    finally:
        sys.path.remove(str(start))
    outcomes = dict(result.outcomes)
    # Errors raised outside a test (class or module fixtures) carry no test outcome.
    for test, trace in result.errors:
        outcomes.setdefault(test.id(), ('error', trace))
    return outcomes, elapsed


def load_baseline(path):
    path = Path(path)
    if not path.exists():
        return {'version': BASELINE_VERSION, 'tests': [], 'allowed_skips': {}}
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('version') != BASELINE_VERSION:
        raise BaselineError(f'unsupported baseline version {data.get("version")!r} in {path}')
    tests = data.get('tests')
    skips = data.get('allowed_skips', {})
    if not isinstance(tests, list) or len(set(tests)) != len(tests):
        raise BaselineError(f'baseline {path}: "tests" must be a list of unique test ids')
    for test_id, rule in skips.items():
        if test_id not in tests:
            raise BaselineError(f'baseline {path}: allowed skip {test_id} is not a baseline test')
        if not rule.get('reason') or not isinstance(rule.get('platforms', []), list):
            raise BaselineError(f'baseline {path}: allowed skip {test_id} needs "reason" and a "platforms" list')
    return {'version': BASELINE_VERSION, 'tests': tests, 'allowed_skips': skips}


def evaluate(outcomes, baseline, platform_name=None):
    platform_name = platform_name or sys.platform
    allowed = baseline['allowed_skips']
    known = set(baseline['tests'])
    broken, bad_skips = [], []
    for test_id, (outcome, detail) in sorted(outcomes.items()):
        if outcome in ('failed', 'error', 'unexpected_success'):
            broken.append({'test': test_id, 'outcome': outcome, 'detail': detail})
        elif outcome == 'skipped':
            rule = allowed.get(test_id)
            platforms = (rule or {}).get('platforms') or []
            if not rule or detail != rule['reason'] or (platforms and platform_name not in platforms):
                bad_skips.append({'test': test_id, 'reason': detail})
    return {
        'platform': platform_name,
        'executed': len(outcomes),
        'passed': sum(1 for o, _ in outcomes.values() if o == 'passed'),
        'skipped': sum(1 for o, _ in outcomes.values() if o == 'skipped'),
        'broken': broken,
        'unexpected_skips': bad_skips,
        'missing': sorted(known - set(outcomes)),
        'new': sorted(set(outcomes) - known),
    }


def verdict(report, strict_new=False):
    failed = report['broken'] or report['unexpected_skips'] or report['missing']
    return 1 if failed or (strict_new and report['new']) else 0


def render_baseline(tests, allowed_skips):
    body = {'version': BASELINE_VERSION, 'tests': sorted(tests), 'allowed_skips': dict(sorted(allowed_skips.items()))}
    return json.dumps(body, indent=2, ensure_ascii=False) + '\n'


def update_baseline(path, outcomes, baseline):
    """Rewrite the baseline from a green run; returns True only if the file changed."""
    tests = set(baseline['tests']) | set(outcomes)
    text = render_baseline(tests, baseline['allowed_skips'])
    path = Path(path)
    if path.exists() and path.read_bytes() == text.encode('utf-8'):
        return False
    path.write_bytes(text.encode('utf-8'))
    return True


def _print_report(report, out):
    out.write(f"DT-01 {report['platform']}: {report['executed']} executed, {report['passed']} passed, "
              f"{report['skipped']} skipped\n")
    for item in report['broken']:
        out.write(f"  BROKEN {item['outcome']}: {item['test']}\n")
    for item in report['unexpected_skips']:
        out.write(f"  UNEXPECTED SKIP: {item['test']} ({item['reason']})\n")
    for test_id in report['missing']:
        out.write(f"  MISSING from suite: {test_id}\n")
    for test_id in report['new']:
        out.write(f"  NEW (not in baseline): {test_id}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--start', default=str(HERE))
    parser.add_argument('--baseline', default=None)
    parser.add_argument('--report', default=None)
    parser.add_argument('--update', action='store_true')
    parser.add_argument('--strict-new', action='store_true')
    parser.add_argument('--require-baseline', action='store_true', help='Require an existing nonempty baseline for CI')
    parser.add_argument('--evidence', action='store_true', help='Record full test outcomes and baseline digest; requires --require-baseline and --report')
    args = parser.parse_args(argv)
    if args.evidence and (not args.require_baseline or not args.report or args.update):
        parser.error('--evidence requires --require-baseline and --report, without --update')
    start = Path(args.start).resolve()
    baseline_path = Path(args.baseline) if args.baseline else start / 'test_baseline.json'
    try:
        baseline = load_baseline(baseline_path)
        if args.require_baseline and (not baseline_path.is_file() or not baseline['tests']):
            raise BaselineError('CI requires a nonempty versioned baseline')
        baseline_digest = hashlib.sha256(baseline_path.read_bytes()).hexdigest() if args.evidence else None
    except (BaselineError, json.JSONDecodeError) as exc:
        print(f'DT-01 baseline error: {exc}', file=sys.stderr)
        return 2
    outcomes, elapsed = run_suite(start)
    report = evaluate(outcomes, baseline)
    report.update({'python': platform.python_version(), 'elapsed_s': round(elapsed, 2)})
    try:
        import sqlite3
        report['sqlite'] = sqlite3.sqlite_version
    except ImportError:
        report['sqlite'] = None
    _print_report(report, sys.stdout)
    if args.evidence:
        # Keep test IDs and skip reasons; omit tracebacks and arbitrary test data
        # from the reusable contract. A failed report is never reusable.
        report['evidence_version'] = 1
        report['baseline_sha256'] = baseline_digest
        report['outcomes'] = [
            {'id': test_id, 'outcome': outcome,
             **({'reason': detail} if outcome == 'skipped' else {})}
            for test_id, (outcome, detail) in sorted(outcomes.items())
        ]
        report['baseline_unchanged'] = hashlib.sha256(baseline_path.read_bytes()).hexdigest() == baseline_digest
        report['strict_new'] = args.strict_new
        if not report['baseline_unchanged']:
            report['broken'].append({'test': 'baseline', 'outcome': 'changed', 'detail': 'baseline changed during run'})
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    code = verdict(report, args.strict_new)
    if args.update:
        if report['broken'] or report['unexpected_skips'] or report['missing']:
            print('DT-01 baseline not updated: the run is not green.', file=sys.stderr)
            return 1
        changed = update_baseline(baseline_path, outcomes, baseline)
        print(f"DT-01 baseline {'updated' if changed else 'unchanged'}: {baseline_path}")
        return 0
    return code


if __name__ == '__main__':
    sys.exit(main())
