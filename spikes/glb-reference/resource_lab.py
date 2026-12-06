"""Trusted synthetic staging benchmark; sampled resources, never a hard quota."""
import argparse, hashlib, json, os, platform, random, subprocess, sys, tempfile, time, zlib
from pathlib import Path
import psutil

HERE=Path(__file__).resolve().parent
MIB=1024**2

def worker(root, mode):
    start=time.process_time_ns(); root.mkdir()
    hashes=[]; sizes=[]; retained=[]
    for i in range(4):
        raw=(bytes([i])* (2*MIB))+random.Random(i).randbytes(2*MIB)
        encoded=raw if mode=='raw' else zlib.compress(raw,6)
        p=root/f'{i}.bin'; p.write_bytes(encoded)
        b=p.read_bytes(); decoded=b if mode=='raw' else zlib.decompress(b)
        if decoded!=raw: raise ValueError('roundtrip mismatch')
        retained.append(decoded); hashes.append(hashlib.sha256(decoded).hexdigest());sizes.append(len(encoded))
        (root/f'{i}.staged').write_bytes(decoded)
    print(json.dumps(dict(hashes=hashes,sizes=sizes,decoded_bytes=sum(map(len,retained)),cpu_ns=time.process_time_ns()-start)))

def inventory(root):
    total=0; misses=0
    for p in root.rglob('*'):
        try:
            if p.is_file(): total+=p.stat().st_size
        except OSError: misses+=1
    return total,misses

def observe(commands,root):
    start=time.monotonic_ns(); last=start; peak=0; disk=0; gaps=0; count=0; misses=0; cpu={}; known={}; procs=[]; handles=[]; min_available=psutil.virtual_memory().available; timed_out=False
    try:
        for i,args in enumerate(commands):
            f=(root/f'worker-{i}.log').open('wb');handles.append(f)
            env=dict(os.environ,TMP=str(root),TEMP=str(root),TMPDIR=str(root))
            procs.append(subprocess.Popen(args,stdout=f,stderr=subprocess.STDOUT,env=env))
        while any(p.poll() is None for p in procs):
            now=time.monotonic_ns(); gaps=max(gaps,now-last);last=now; count+=1
            for p in procs:
                if p.poll() is not None: continue
                try:
                    parent=psutil.Process(p.pid)
                    for q in [parent]+parent.children(recursive=True): known[(q.pid,q.create_time())]=q
                except psutil.Error: misses+=1
            rss=0
            for key,q in list(known.items()):
                try:
                    if not q.is_running() or q.create_time()!=key[1] or q.status()==psutil.STATUS_ZOMBIE: continue
                    rss+=q.memory_info().rss; t=q.cpu_times();cpu[key]=max(cpu.get(key,0),t.user+t.system)
                except psutil.Error: misses+=1
            peak=max(peak,rss); size,err=inventory(root);disk=max(disk,size);misses+=err
            min_available=min(min_available,psutil.virtual_memory().available)
            if now-start>300*10**9: timed_out=True;break
            time.sleep(.01)
    finally:
        for p in procs:
            if p.poll() is None:
                try:
                    for q in psutil.Process(p.pid).children(recursive=True): q.kill()
                except psutil.Error: pass
                p.kill()
            p.wait(timeout=10)
        for f in handles:f.close()
    size,err=inventory(root);disk=max(disk,size);misses+=err
    return dict(exit_codes=[p.returncode for p in procs],timed_out=timed_out,wall_ns=time.monotonic_ns()-start,peak_sampled_tree_rss_bytes=peak if count else None,peak_sampled_logical_disk_bytes=disk,sampled_cpu_seconds=sum(cpu.values()),min_system_available_bytes=min_available,samples=count,max_sample_gap_ns=gaps,read_errors=misses,vram_bytes=None)

def run(ktx=None):
    rows=[]
    for mode in ('raw','deflate'):
        for n in (1,2,4):
            for rep in range(3):
                with tempfile.TemporaryDirectory(prefix='vl-resource-') as tmp:
                    root=Path(tmp); m=observe([[sys.executable,str(HERE/'resource_lab.py'),'--worker',str(root/f'p{i}'),mode] for i in range(n)],root)
                    outputs=[]
                    for i in range(n):
                        try:outputs.append(json.loads((root/f'worker-{i}.log').read_text()))
                        except (ValueError,OSError):pass
                    ok=m['exit_codes']==[0]*n and len(outputs)==n and all(o['decoded_bytes']==16*MIB and o['hashes']==outputs[0]['hashes'] for o in outputs)
                    rows.append(dict(mode=mode,workers=n,repeat=rep,status='EXECUTED' if ok else 'FAILED',metrics=m,outputs=outputs))
    ktx_result=None
    if ktx:
        with tempfile.TemporaryDirectory(prefix='vl-resource-ktx-') as tmp:
            root=Path(tmp); report=root/'ktx.json';m=observe([[sys.executable,str(HERE/'ST08-KTX2-Lab'/'run_ktx_lab.py'),'--ktx',str(Path(ktx).resolve()),'--output',str(report)]],root)
            ktx_result=dict(metrics=m,report=json.loads(report.read_text()) if report.exists() else None)
    return dict(schema='vl-st08-resource/1',status='EXECUTED' if all(r['status']=='EXECUTED' for r in rows) else 'PARTIAL',platform=platform.system(),machine=platform.machine(),python=platform.python_version(),psutil=psutil.__version__,physical_ram_bytes=psutil.virtual_memory().total,logical_cpus=psutil.cpu_count(),rows=rows,ktx=ktx_result,source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--worker',nargs=2);p.add_argument('--output',type=Path);p.add_argument('--ktx');a=p.parse_args()
    if a.worker:worker(Path(a.worker[0]),a.worker[1]);return
    if not a.output or a.output.exists():p.error('new --output path required')
    if a.ktx and not Path(a.ktx).is_file():p.error('--ktx requires path to existing ktx executable')
    report=run(a.ktx)
    with a.output.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2,allow_nan=False);f.write('\n')
    print(report['status'],a.output)
if __name__=='__main__':main()
