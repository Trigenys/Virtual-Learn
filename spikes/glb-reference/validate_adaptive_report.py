"""Validate ST-08 lab report consistency; never certify runtime or production."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
from run_adaptive_lab import MODELS, REF, CAP
from run_meshopt_lab import PIN

HARNESS = 'd1ef66ada4c8ed649009a07abff84b49f498f7c8'
SOURCE_SHA256 = {
    'LICENSE.md': 'e4a26033e3551fb2722888949fbb41e77aee628e8e8f04dcffeee301aa7e5634',
    'js/meshopt_decoder.js': '05e1d7b12b8fe408b07690d701328671d026c4ace808684c942f398b1f0801d5',
    'js/meshopt_encoder.js': '1e5a64c0bf1fe0218e8ff80f5c800e34fa31db02cc260229c81125d88d957590',
}
SYNTHETIC = {'small': (4, 6), 'grid': (4096, 23814), 'irregular': (4096, 23814)}
MODES = ['raw', 'deflate', 'meshopt', 'meshopt-deflate']


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(x, minimum=0):
    return type(x) is int and x >= minimum


def digest(x):
    return isinstance(x, str) and re.fullmatch('[0-9a-f]{64}', x) is not None


def validate(report, baseline=False):
    require(report['schema'] == 'vl-st08-adaptive/1' and report['header_bytes'] == 28, 'schema')
    require(report['harness_blob'] == HARNESS, 'harness identity')
    require(report['codec_status'] == ('BASELINE_ONLY' if baseline else 'EXECUTED'), 'codec status')
    require(report['upstream'] == (None if baseline else PIN), 'upstream revision')
    require(report['source_sha256'] == ({} if baseline else SOURCE_SHA256), 'codec source identities')
    require(all(isinstance(report[k], str) and report[k] for k in ('node', 'platform', 'arch')), 'environment')
    seen, models, summary = set(), set(), []
    expected_modes = MODES[:2] if baseline else MODES
    for case in report['cases']:
        name, v, i = (case[k] for k in ('name', 'vertex_count', 'index_count'))
        require(isinstance(name, str) and name not in seen, 'duplicate case')
        seen.add(name)
        require(integer(v, 3) and integer(i, 3) and i % 3 == 0, 'dimensions')
        raw = v * 12 + i * 4
        require(raw <= CAP and case['raw_bytes'] == raw, 'raw size')
        source = case['source']
        if name in SYNTHETIC:
            require(source is None and (v, i) == SYNTHETIC[name], 'synthetic identity')
        else:
            require(isinstance(source, dict) and source['model'] in MODELS, 'public model')
            model = source['model']
            require(integer(source['mesh']) and integer(source['primitive']), 'primitive identity')
            require(name == f"{model}-{source['mesh']}-{source['primitive']}.json", 'case name')
            require(source['upstream'] == REF and source['glb_blob'] == MODELS[model][1], 'public source identity')
            require(all(digest(source[k]) for k in ('glb_sha256', 'vertex_sha256', 'index_sha256')), 'public source hashes')
            models.add(model)
        require([row['mode'] for row in case['rows']] == expected_modes, 'mode coverage')
        rows = []
        for row in case['rows']:
            samples = row['samples']
            require(len(samples) == 8, 'sample count')
            require(all(integer(s['bytes'], 29) and integer(s['encode_ns'], 1) and integer(s['decode_ns'], 1) and digest(s['sha256']) for s in samples), 'invalid sample')
            require(len({(s['bytes'], s['sha256']) for s in samples}) == 1, 'nonreproducible payload')
            size = samples[0]['bytes']
            require(row['mode'] != 'raw' or size == raw + 28, 'raw frame size')
            rows.append(dict(mode=row['mode'], bytes=size, encode_median_ns=median(s['encode_ns'] for s in samples), decode_median_ns=median(s['decode_ns'] for s in samples)))
        for row in rows:
            row['pareto_size_decode'] = not any(other['bytes'] <= row['bytes'] and other['decode_median_ns'] <= row['decode_median_ns'] and (other['bytes'] < row['bytes'] or other['decode_median_ns'] < row['decode_median_ns']) for other in rows)
        summary.append(dict(name=name, rows=rows))
    require(set(SYNTHETIC) <= seen, 'missing synthetic cases')
    require(baseline or models == set(MODELS), 'missing public corpus')
    return dict(status='CONSISTENT_BASELINE' if baseline else 'CONSISTENT_FULL_LAB', cases=len(summary), samples=len(summary)*len(expected_modes)*8, models=sorted(models), results=summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('report', type=Path)
    p.add_argument('--baseline', action='store_true')
    args = p.parse_args()
    with args.report.open('rb') as f:
        raw = f.read(4*1024*1024+1)
    require(len(raw) <= 4*1024*1024, 'report exceeds size bound')
    result = validate(json.loads(raw), args.baseline)
    result['report_sha256'] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
