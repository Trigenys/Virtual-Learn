"""Validate DT-01 report contents only; no provider provenance or reuse authorization."""
import hashlib
import json
from pathlib import Path
import check_regression as gate

def verify_report(report, baseline_path, platform_name):
    path = Path(baseline_path)
    if not path.is_file():
        raise ValueError('missing baseline')
    baseline = gate.load_baseline(path)
    if not baseline['tests']:
        raise ValueError('empty baseline')
    if not isinstance(report, dict) or report.get('evidence_version') != 1 or report.get('baseline_unchanged') is not True:
        raise ValueError('incomplete report')
    if report.get('baseline_sha256') != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError('baseline mismatch')
    if platform_name not in ('linux', 'win32') or report.get('platform') != platform_name:
        raise ValueError('platform mismatch')
    if type(report.get('strict_new')) is not bool:
        raise ValueError('missing strictness')
    rows = report.get('outcomes')
    if not isinstance(rows, list) or not rows or len(rows) > 20000:
        raise ValueError('invalid outcomes')
    outcomes = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('invalid outcome')
        name, result = row.get('id'), row.get('outcome')
        if not isinstance(name, str) or not name or len(name) > 1024 or name in outcomes:
            raise ValueError('duplicate or invalid test identity')
        if result not in ('passed', 'skipped'):
            raise ValueError('nonpassing outcome')
        reason = row.get('reason', '')
        if not isinstance(reason, str) or (result == 'skipped' and not reason):
            raise ValueError('invalid skip reason')
        outcomes[name] = (result, reason)
    computed = gate.evaluate(outcomes, baseline, platform_name)
    if gate.verdict(computed, report['strict_new']):
        raise ValueError('baseline regression')
    for key in ('executed', 'passed', 'skipped', 'broken', 'unexpected_skips', 'missing', 'new'):
        if report.get(key) != computed[key]:
            raise ValueError('report summary differs from outcomes')
    if computed['executed'] != computed['passed'] + computed['skipped']:
        raise ValueError('unaccounted outcomes')
    return computed
