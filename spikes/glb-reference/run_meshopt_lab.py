"""Portable, lab-only meshopt provisioner; no npm, credentials or application changes."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

PIN = '6daea4695c48338363b08022d2fb15deaef6ac09'
FILES = {
    'js/meshopt_encoder.js': ('e080185184a43b97040e06cd985f946c57c4370c', 24735),
    'js/meshopt_decoder.js': ('07b368e15040827ddb009ff92001b3450f424a65', 32869),
    'LICENSE.md': ('a5c3b1ccca7bbe958d17644bde2ec1fc6f14c19d', 1079),
}
HARNESS = '580aa40151abebc92192609ec9c91d0a31a80ce5'


def git_blob(raw):
    return hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest()


def verify(raw, expected, size):
    if len(raw) != size or git_blob(raw) != expected:
        raise ValueError('upstream file does not match pinned bytes')
    return raw


def provision(root, source=None):
    for name, (digest, size) in FILES.items():
        if source is not None:
            with (source / name).open('rb') as f:
                raw = f.read(size+1)
        else:
            url = f'https://raw.githubusercontent.com/zeux/meshoptimizer/{PIN}/{name}'
            with urllib.request.urlopen(url, timeout=15) as f:
                if f.geturl() != url:
                    raise ValueError('unexpected redirect')
                raw = f.read(size+1)
        out = root / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(verify(raw, digest, size))


def execute(node, lab, arg):
    p = subprocess.run([node, str(lab), arg], capture_output=True, timeout=120, check=True)
    if len(p.stdout) > 1024*1024:
        raise ValueError('report exceeds lab bound')
    return json.loads(p.stdout)


def run(output, source=None, self_test=False):
    lab = Path(__file__).with_name('meshopt_lab.cjs').resolve()
    if git_blob(lab.read_bytes()) != HARNESS:
        raise ValueError('harness identity mismatch')
    node = shutil.which('node')
    if not node:
        raise RuntimeError('Node.js must already be installed')
    checks = execute(node, lab, '--self-test')
    result = {'schema': 'vl-st08-portable-handoff/1', 'upstream': PIN,
              'harness_blob': HARNESS, 'self_test': checks, 'codec_status': 'NOT_EXECUTED'}
    if not self_test:
        with tempfile.TemporaryDirectory(prefix='vl-meshopt-') as tmp:
            root = Path(tmp)
            provision(root, source)
            report = execute(node, lab, str(root))
            if (report.get('schema') != 'vl-st08-meshopt-lab/1' or report.get('upstream') != PIN or
                    [(c['name'], len(c['samples'])) for c in report['cases']] != [('fine',12),('grid',12)]):
                raise ValueError('unexpected codec report')
            result.update(codec_status='EXECUTED', codec_report=report,
                          source_sha256={name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in FILES})
    # Never overwrite an earlier proof.
    with output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write('\n')
    print(f'{result["codec_status"]}: {output}')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--upstream-dir', type=Path, help='Existing trusted checkout; no network')
    mode.add_argument('--self-test', action='store_true', help='No network and no codec execution')
    args=parser.parse_args()
    run(args.output, args.upstream_dir, args.self_test)


if __name__ == '__main__':
    main()
