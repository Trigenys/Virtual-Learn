"""Offline descriptive comparison, not a runtime selector or authority."""
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

MODES = ('zip32', 'tholos-v1', 'tholos-batch', 'tholos-stream')
METRICS = ('wall_ns', 'sampled_tree_rss_peak_bytes', 'staging_logical_peak_bytes')

def positive(value):
    if type(value) is not int or value <= 0:
        raise ValueError('invalid measurement')
    return value

def analyze(report):
    if report['schema'] != 'vl-st07-differential/1' or report['build_profile'] != 'release':
        raise ValueError('release report required')
    n = positive(report['repetitions'])
    if n < 12:
        raise ValueError('insufficient pilot repetitions')
    records = []
    seen = set()
    for corpus in report['corpora']:
        name = corpus['name']
        if name in seen:
            raise ValueError('duplicate corpus')
        seen.add(name)
        modes = corpus['formats']
        if set(modes) != set(MODES):
            raise ValueError('incomplete modes')
        if len(corpus['execution_order']) != n or any(
                len(order) != len(MODES) or set(order) != set(MODES) for order in corpus['execution_order']):
            raise ValueError('incomplete paired execution order')
        tholos = [modes[k] for k in MODES[1:]]
        if len({(x['archive_sha256'], x['archive_bytes']) for x in tholos}) != 1:
            raise ValueError('different Tholos physical variants')
        summaries = {}
        for mode, record in modes.items():
            samples = record['samples']
            if len(samples) != n:
                raise ValueError('incomplete paired samples')
            summaries[mode] = {key: statistics.median(positive(s[key]) for s in samples)
                               for key in METRICS}
            summaries[mode]['archive_bytes'] = positive(record['archive_bytes'])
        comparisons = {}
        for baseline in MODES[:-1]:
            a, b = modes[baseline]['samples'], modes['tholos-stream']['samples']
            ratios = [positive(y['wall_ns']) / positive(x['wall_ns']) for x,y in zip(a,b)]
            comparisons[baseline] = dict(median_paired_ratio=statistics.median(ratios),
                min_ratio=min(ratios), max_ratio=max(ratios),
                stream_faster_pairs=sum(x<1 for x in ratios), n=n)
        # Descriptive Pareto frontier, not a significance test or rule of deployment.
        criteria = (*METRICS,'archive_bytes')
        frontier = [a for a in MODES if not any(
            all(summaries[b][k] <= summaries[a][k] for k in criteria) and
            any(summaries[b][k] < summaries[a][k] for k in criteria)
            for b in MODES if a != b)]
        records.append(dict(name=name, medians=summaries, stream_comparisons=comparisons,
                            descriptive_pareto_frontier=frontier))
    if not records:
        raise ValueError('empty corpus set')
    return dict(schema='vl-st07-admission-evidence/1', source_commit=report['source_commit'],
                scope='descriptive runner evidence; not calibrated school hardware or runtime policy',
                corpora=records)

def main():
    source, destination = map(Path, sys.argv[1:])
    raw = source.read_bytes()
    analysis = analyze(json.loads(raw))
    analysis['source_sha256'] = hashlib.sha256(raw).hexdigest()
    destination.write_text(json.dumps(analysis,sort_keys=True,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    for record in analysis['corpora']:
        print('ADMISSION_EVIDENCE', json.dumps(record,sort_keys=True,allow_nan=False))

if __name__ == '__main__':
    main()
