"""ST-07 staging differential, no TUF/CAS/SQL timing or product claim."""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from urllib.request import urlopen
from itertools import chain
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'sqlite-core'))
from pack_archive import ArchiveIdentity, Limits, staged_archive
from tholos_candidate import TholosLabBridge, stage_tholos_candidate
from tree_sampler import TreeSampler

UPSTREAM = '6c4a09d8e80ec97e1213580bc2ca4af60d2c8682'
SEED = 7026
PUBLIC_REF = 'e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea'
PUBLIC_MODELS = (
    ('Avocado', 8110040, 'dd79cb8043a835f8589bf9f8e55c9a2c672360b5'),
    ('WaterBottle', 8966700, '27894ec0ce010ba689e04e4801520ebb5ccc849f'),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def entropy(label, size):
    return hashlib.shake_256(label.encode('ascii')).digest(size)


def corpus():
    # Entirely synthetic, stable across OS/Python versions. No licensed 3D assets.
    shared = entropy('shared-v1', 512 * 1024)
    yield 'shared-regions', [shared + entropy('tail-%d' % i, 65536) for i in range(4)]
    yield 'compressible', [(b'{"instrument":%d,"sample":0}\n' % i) * 16384 for i in range(4)]
    yield 'high-entropy', [entropy('noise-%d' % i, 512 * 1024) for i in range(4)]
    yield 'many-small', [entropy('small-%d' % i, 2048) for i in range(32)]
    # Reviewed internal geometry generator, no external asset/license assumption.
    # This is a scientific-format fixture, not a real school asset or E5 proof.
    sys.path.insert(0, str(HERE.parent / 'glb-reference'))
    from qualify import model
    yield 'geometry-glb', [model(vertices=((0.,0.,0.),(1.,0.,0.),(0.,1.,0.)))]



def public_corpora():
    # Separate archives keep each input below the existing 16 MiB ceiling.
    for name, size, blob in PUBLIC_MODELS:
        url = ('https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/'
               + PUBLIC_REF + '/Models/' + name + '/glTF-Binary/' + name + '.glb')
        with urlopen(url, timeout=30) as response:
            data = response.read(size+1)
        if len(data) != size or data[:4] != b'glTF':
            raise ValueError('public asset length or format mismatch')
        git_hash = hashlib.sha1(f'blob {size}\0'.encode('ascii') + data,
                               usedforsecurity=False).hexdigest()
        if git_hash != blob:
            raise ValueError('public asset Git identity mismatch')
        yield 'khronos-' + name.lower(), [data]


def materialize(root, data):
    assets = {sha(b): b for b in data}
    manifest = json.dumps(dict(v=1, pack='differential', version='1', platform='win-x64',
        sequence=1, dependencies=[], assets=[
            dict(sha256=h, size=len(b), media_type='application/octet-stream', purpose='fixture')
            for h, b in sorted(assets.items())
        ]), separators=(',', ':'), sort_keys=True).encode('ascii')
    src = root / 'src'
    src.mkdir()
    (src / 'assets').mkdir()
    (src / 'manifest.json').write_bytes(manifest)
    for h, b in assets.items():
        (src / 'assets' / h).write_bytes(b)
    return src, manifest, assets


def make_archives(root, src, writer):
    zip_path, tholos_path = root / 'pack.zip', root / 'pack.tholos'
    t = time.perf_counter_ns()
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=False) as archive:
        for path in sorted(p for p in src.rglob('*') if p.is_file()):
            entry = zipfile.ZipInfo(path.relative_to(src).as_posix(), (2020, 1, 1, 0, 0, 0))
            archive.writestr(entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                             compresslevel=6)
    zip_ns = time.perf_counter_ns() - t
    t = time.perf_counter_ns()
    subprocess.run([str(writer), 'pack', str(src), str(tholos_path), '--level', '6', '--parity', '0'],
                   check=True, timeout=60, stdout=subprocess.DEVNULL)
    tholos_ns = time.perf_counter_ns() - t
    return {'zip32': (zip_path, zip_ns), 'tholos-v1': (tholos_path, tholos_ns)}


def worker(args):
    # Fresh Python process per observation. Process CPU excludes Rust children.
    path = Path(args.archive)
    raw = Path(args.manifest).read_bytes()
    identity = ArchiveIdentity(args.sha256, args.size)
    with tempfile.TemporaryDirectory(prefix='vl-differential-', dir=args.work) as stage:
        with TreeSampler() as sampler, path.open('rb') as source:
            wall_start = time.perf_counter_ns()
            cpu_start = time.process_time_ns()
            if args.format == 'zip32':
                candidate = staged_archive(source, raw, 'win-x64', stage, Limits(),
                                           expected_archive=identity)
            else:
                candidate = stage_tholos_candidate(source, raw, 'win-x64', stage, Limits(),
                    expected_archive=identity, bridge=TholosLabBridge(Path(args.bridge),
                        batch=args.format != 'tholos-v1', streaming=args.format == 'tholos-stream'))
            with candidate as staged:
                wall_ns = time.perf_counter_ns() - wall_start
                parent_cpu_ns = time.process_time_ns() - cpu_start
                expected = {a['sha256']: a['size'] for a in json.loads(raw)['assets']}
                if set(staged) != set(expected):
                    raise AssertionError('staged inventory differs')
                for h, dst in staged.items():
                    if dst.stat().st_size != expected[h] or file_sha(dst) != h:
                        raise AssertionError('staged bytes differ')
                materialized = sum(p.stat().st_size for p in Path(stage).rglob('*') if p.is_file())
        if list(Path(stage).iterdir()):
            raise AssertionError('staging residue')
    # Snapshot and complete decoded entries coexist before the snapshot closes.
    # Inventory is an earlier disjoint phase; include its exact canonical size.
    inventory_bytes = len(''.join(f'{name}\t{n}\n' for name,n in sorted(
        {'manifest.json':len(raw), **{'assets/'+h:n for h,n in expected.items()}}.items())).encode('ascii'))
    logical_peak = identity.size + (8 + inventory_bytes + 2 * materialized if args.format == 'tholos-batch' else max(materialized, inventory_bytes if args.format == 'tholos-v1' else 0))
    result = dict(wall_ns=wall_ns, parent_cpu_ns=parent_cpu_ns,
                  materialized_bytes_at_yield=materialized,
                  staging_logical_peak_bytes=logical_peak, **sampler.result())
    if sys.platform.startswith('linux'):
        import resource
        child = resource.getrusage(resource.RUSAGE_CHILDREN)
        own = resource.getrusage(resource.RUSAGE_SELF)
        result.update(child_cpu_ns=round((child.ru_utime + child.ru_stime) * 1e9),
                      parent_maxrss_kib=own.ru_maxrss,
                      largest_child_maxrss_kib=child.ru_maxrss)
    else:
        result.update(child_cpu_ns=None, parent_maxrss_kib=None,
                      largest_child_maxrss_kib=None)
    print(json.dumps(result, sort_keys=True))


def nearest_rank(values, quantile):
    return sorted(values)[math.ceil(len(values) * quantile) - 1]


def summarize(samples):
    values = [s['wall_ns'] for s in samples]
    return dict(n=len(values), median_ns=statistics.median(values), min_ns=min(values),
                max_ns=max(values),
                p95_ns=nearest_rank(values, .95) if len(values) >= 100 else None,
                p99_ns=nearest_rank(values, .99) if len(values) >= 100 else None)


def run(args):
    if not 3 <= args.repetitions <= 100:
        raise ValueError('repetitions must be in [3,100]')
    bridge, writer = Path(args.bridge).resolve(strict=True), Path(args.writer).resolve(strict=True)
    rng = random.Random(SEED)
    report = dict(schema='vl-st07-differential/1', profile='staging-only',
        upstream=UPSTREAM, source_commit=os.environ.get('GITHUB_SHA'),
        python=sys.version, os=platform.platform(), machine=platform.machine(),
        processor=platform.processor(), logical_cpus=os.cpu_count(),
        zlib=zlib.ZLIB_RUNTIME_VERSION, bridge_sha256=file_sha(bridge),
        writer_sha256=file_sha(writer), zip_level=6, zstd_level=6, parity_percent=0,
        repetitions=args.repetitions, order_seed=SEED, warmup_pairs=1,
        cache_state='uncontrolled; paired order randomized; no cold-cache claim',
        public_source={'repository':'KhronosGroup/glTF-Sample-Assets','commit':PUBLIC_REF,'models':PUBLIC_MODELS,'license':'CC0-1.0','credit':'Microsoft'} if args.public_assets else None,
        build_profile=args.build_profile, rss_method='sampled process-tree RSS/working set sum; shared pages may be counted twice',
        staging_disk_method='logical bytes by verified lifetime, including batch spool; not allocated blocks or whole-volume peak', corpora=[])
    with tempfile.TemporaryDirectory(prefix='vl-bench-') as work:
        for name, data in chain(corpus(), public_corpora() if args.public_assets else ()):
            root = Path(work) / name
            root.mkdir()
            src, raw, assets = materialize(root, data)
            archives = make_archives(root, src, writer)
            archives['tholos-batch'] = archives['tholos-v1']
            archives['tholos-stream'] = archives['tholos-v1']
            logical = len(raw) + sum(map(len, assets.values()))
            record = dict(name=name, manifest_sha256=sha(raw), logical_bytes=logical,
                          assets=[dict(sha256=h, size=len(b)) for h, b in sorted(assets.items())],
                          formats={}, execution_order=[])
            for fmt, (path, pack_ns) in archives.items():
                record['formats'][fmt] = dict(archive_sha256=file_sha(path),
                    archive_bytes=path.stat().st_size, pack_wall_ns_single_observation=pack_ns,
                    physical_over_logical=path.stat().st_size / logical, samples=[])
            for trial in range(-1, args.repetitions):
                order = list(archives)
                rng.shuffle(order)
                if trial >= 0:
                    record['execution_order'].append(order)
                for fmt in order:
                    path = archives[fmt][0]
                    item = record['formats'][fmt]
                    cmd = [sys.executable, str(Path(__file__).resolve()), 'worker',
                           '--format', fmt, '--archive', str(path),
                           '--manifest', str(src / 'manifest.json'),
                           '--sha256', item['archive_sha256'], '--size', str(item['archive_bytes']),
                           '--bridge', str(bridge), '--work', str(root)]
                    result = subprocess.run(cmd, check=True, timeout=45, capture_output=True, text=True)
                    sample = json.loads(result.stdout)
                    if trial >= 0:
                        item['samples'].append(sample)
            for item in record['formats'].values():
                item['summary'] = summarize(item['samples'])
            report['corpora'].append(record)
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + '\n',
                           encoding='utf-8')
    for record in report['corpora']:
        print(record['name'], {fmt: (item['archive_bytes'], item['summary']['median_ns'])
                               for fmt, item in record['formats'].items()})


def main():
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest='command', required=True)
    p = subs.add_parser('run')
    p.add_argument('--writer', required=True)
    p.add_argument('--bridge', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--repetitions', type=int, default=5)
    p.add_argument('--public-assets', action='store_true')
    p.add_argument('--build-profile', choices=['debug', 'release'], required=True)
    p = subs.add_parser('worker')
    p.add_argument('--format', choices=['zip32', 'tholos-v1', 'tholos-batch', 'tholos-stream'], required=True)
    for name in ('archive', 'manifest', 'sha256', 'bridge', 'work'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--size', type=int, required=True)
    args = parser.parse_args()
    if args.command == 'worker':
        worker(args)
    else:
        run(args)


if __name__ == '__main__':
    main()
