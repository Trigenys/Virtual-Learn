"""Portable Draco qualification, trusted laboratory fixtures only."""
import argparse, base64, hashlib, io, json, shutil, subprocess, tarfile, tempfile, urllib.request
from pathlib import Path
from run_adaptive_lab import public_assets
VERSION='1.5.7'
URL=f'https://registry.npmjs.org/draco3d/-/draco3d-{VERSION}.tgz'
SRI='m6WCKt/erDXcw+70IJXnG7M3awwQPAsZvJGX5zY7beBqpELw6RDGkYVU0W43AFxye4pDZ5i2Lbyc/NNGqwjUVQ=='
CAP=16*1024*1024

def provision(raw, root):
    if len(raw)>CAP or base64.b64encode(hashlib.sha512(raw).digest()).decode()!=SRI:
        raise ValueError('Draco package integrity mismatch')
    allowed={'draco3d.js','draco_encoder_nodejs.js','draco_decoder_nodejs.js','draco_encoder.wasm','draco_decoder.wasm','package.json','LICENSE','LICENSE.md','README.md'}
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as t:
        for member in t:
            if not member.name.startswith('package/'): continue
            name=member.name[len('package/'):]
            if name not in allowed: continue
            if not member.isfile() or not 0<=member.size<=CAP or (root/name).exists(): raise ValueError('invalid package member')
            (root/name).write_bytes(t.extractfile(member).read())
    meta=json.loads((root/'package.json').read_text(encoding='utf-8'))
    if meta['name']!='draco3d' or meta['version']!=VERSION: raise ValueError('package identity')
    for name in ['draco3d.js','draco_encoder_nodejs.js','draco_decoder_nodejs.js','draco_encoder.wasm','draco_decoder.wasm']:
        if not (root/name).is_file(): raise ValueError('missing package file: '+name)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path);p.add_argument('--self-test',action='store_true');p.add_argument('--package',type=Path);p.add_argument('--synthetic-only',action='store_true');a=p.parse_args()
    node=shutil.which('node');lab=Path(__file__).with_name('draco_lab.cjs').resolve()
    if not node: raise RuntimeError('Node.js required')
    if a.self_test:
        subprocess.run([node,str(lab),'--self-test'],check=True,timeout=30);return
    if not a.output: p.error('--output required')
    if a.output.exists(): raise FileExistsError(a.output)
    with tempfile.TemporaryDirectory(prefix='vl-draco-') as tmp:
        root=Path(tmp);pkg=root/'pkg';pkg.mkdir();corpus=root/'corpus';corpus.mkdir()
        if a.package:
            with a.package.open('rb') as f:raw=f.read(CAP+1)
        else:
            with urllib.request.urlopen(URL,timeout=60) as f:
                if f.geturl()!=URL: raise ValueError('unexpected redirect')
                raw=f.read(CAP+1)
        provision(raw,pkg)
        if not a.synthetic_only: public_assets(corpus)
        proc=subprocess.run([node,str(lab),str(pkg),str(corpus)],capture_output=True,timeout=300)
        if proc.returncode: raise RuntimeError(proc.stderr.decode(errors='replace'))
        if len(proc.stdout)>8*1024*1024: raise ValueError('report exceeds bound')
        report=json.loads(proc.stdout);report.update(draco_version=VERSION,package_sha512=hashlib.sha512(raw).hexdigest(),harness_sha256=hashlib.sha256(lab.read_bytes()).hexdigest())
        if report['status'] not in ('EXECUTED','PARTIAL') or len(report['cases'])<(3 if a.synthetic_only else 5):raise ValueError('incomplete report')
        with a.output.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2,sort_keys=True,allow_nan=False);f.write('\n')
    print(report['status']+': '+str(a.output))
if __name__=='__main__':main()
