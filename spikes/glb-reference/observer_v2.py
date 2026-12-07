"""Cooperative direct-worker observer; no tree-wide or hard quota claim."""
import argparse, contextlib, hashlib, io, json, os, platform, statistics, subprocess, sys, tempfile, threading, time
from pathlib import Path
import psutil
import resource_lab as v1

HERE=Path(__file__).resolve().parent
MIB=1024**2

def peak_self():
    if sys.platform=='win32':
        return psutil.Process().memory_info().peak_wset
    if sys.platform.startswith('linux'):
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    return None

def worker(root, mode, marker):
    p=psutil.Process(); marker.write_text(json.dumps([p.pid,p.create_time()]),encoding='utf-8')
    if mode.startswith('pulse-'):
        before=p.memory_info().rss; buf=bytearray(32*MIB)
        for k in range(0,len(buf),4096): buf[k]=1
        during=p.memory_info().rss; time.sleep(int(mode.split('-')[1])/1000)
        result=dict(allocated_bytes=len(buf),rss_before=before,rss_during=during)
        del buf
    else:
        stream=io.StringIO()
        with contextlib.redirect_stdout(stream): v1.worker(root,mode)
        result=json.loads(stream.getvalue())
    result.update(pid=p.pid,peak_self_rss_bytes=peak_self())
    print(json.dumps(result),flush=True)

def sample(root, commands, enabled=True):
    start=time.monotonic_ns(); workers=[]; logs=[]; known={}; counts={}; vanished=set(); denied=0; other=0; gaps=[]; peaks=[]; disk=[]; disk_errors=[]; stop=threading.Event(); last=None
    def scan():
        while not stop.is_set():
            size,errors=v1.inventory(root); disk.append(size); disk_errors.append(errors); stop.wait(.05)
    thread=None
    try:
        for i,args in enumerate(commands):
            f=(root/f'{i}.log').open('wb'); logs.append(f)
            workers.append(subprocess.Popen(args,stdout=f,stderr=subprocess.STDOUT))
        if enabled:
            thread=threading.Thread(target=scan,daemon=True);thread.start()
        deadline=start+60*10**9
        while any(p.poll() is None for p in workers):
            if time.monotonic_ns()>deadline: raise TimeoutError('worker deadline')
            if not enabled: time.sleep(.01);continue
            now=time.monotonic_ns()
            if last is not None:gaps.append(now-last)
            last=now; total=0; seen=0
            for i,p in enumerate(workers):
                if p.poll() is not None:continue
                if i not in known:
                    try:
                        pid,created=json.loads((root/f'{i}.pid').read_text(encoding='utf-8'))
                        known[i]=(psutil.Process(pid),created)
                    except (FileNotFoundError,ValueError):continue
                    except psutil.NoSuchProcess:vanished.add(i);continue
                    except psutil.AccessDenied:denied+=1;continue
                q,created=known[i]
                try:
                    if not q.is_running() or q.create_time()!=created:vanished.add(i);continue
                    with q.oneshot():total+=q.memory_info().rss
                    seen+=1; counts[i]=counts.get(i,0)+1
                except psutil.NoSuchProcess:vanished.add(i)
                except psutil.AccessDenied:denied+=1
                except (psutil.Error,OSError):other+=1
            if seen:peaks.append(total)
            time.sleep(max(0,(now+10_000_000-time.monotonic_ns())/1e9))
    finally:
        stop.set()
        if thread:thread.join()
        for p in workers:
            if p.poll() is None:p.kill()
            p.wait(timeout=10)
        for f in logs:f.close()
    wall=time.monotonic_ns()-start
    outputs=[json.loads((root/f'{i}.log').read_text(encoding='utf-8')) for i in range(len(commands))]
    if any(p.returncode for p in workers):raise RuntimeError('worker failed')
    size,errors=v1.inventory(root);disk.append(size);disk_errors.append(errors)
    high=[o['peak_self_rss_bytes'] for o in outputs]
    return dict(wall_ns=wall,outputs=outputs,observed=enabled,peak_sampled_worker_sum_bytes=max(peaks,default=None),sum_individual_os_peaks_bytes=sum(high) if all(x is not None for x in high) else None,samples=len(peaks),samples_per_worker=[counts.get(i,0) for i in range(len(commands))],max_gap_ns=max(gaps,default=None),vanished_workers=len(vanished),access_denied=denied,other_read_errors=other,disk_read_errors=sum(disk_errors),peak_logical_disk_bytes=max(disk),vram_bytes=None)

def trial(mode,n,enabled=True):
    with tempfile.TemporaryDirectory(prefix='vl-observer-v2-') as tmp:
        root=Path(tmp)
        cmds=[[sys.executable,str(HERE/'observer_v2.py'),'--worker',str(root/f'p{i}'),mode,str(root/f'{i}.pid')] for i in range(n)]
        result=sample(root,cmds,enabled)
    if mode.startswith('pulse-'):
        o=result['outputs'][0];assert o['allocated_bytes']==32*MIB and o['rss_during']>=o['rss_before']+24*MIB
        result['peak_counter_minus_instant_rss_bytes']=None if o['peak_self_rss_bytes'] is None else o['peak_self_rss_bytes']-o['rss_during']
        result['sampled_minus_pulse_rss_bytes']=None if result['peak_sampled_worker_sum_bytes'] is None else result['peak_sampled_worker_sum_bytes']-o['rss_during']
    else:
        out=result['outputs'];assert len(out)==n and all(o['decoded_bytes']==16*MIB and o['hashes']==out[0]['hashes'] for o in out)
    return result

def run():
    rows=[];controls=[];pulses=[]
    def recorded(mode,n,enabled=True):
        try:return dict(status='EXECUTED',**trial(mode,n,enabled))
        except Exception as e:return dict(status='FAILED',error=f'{type(e).__name__}: {e}')
    for mode in ('raw','deflate'):
        for n in (1,2,4):
            for rep in range(3):
                rows.append(dict(mode=mode,workers=n,repeat=rep,**recorded(mode,n)))
                if n==4:controls.append(dict(mode=mode,workers=n,repeat=rep,**recorded(mode,n,False)))
    for duration in (25,200):
        for rep in range(3):pulses.append(dict(duration_ms=duration,repeat=rep,**recorded('pulse-'+str(duration),1)))
    return dict(schema='vl-st08-observer/2',status='EXECUTED' if all(r['status']=='EXECUTED' for r in rows+controls+pulses) else 'PARTIAL',platform=platform.system(),python=platform.python_version(),psutil=psutil.__version__,source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),worker_source_sha256=hashlib.sha256(Path(v1.__file__).read_bytes()).hexdigest(),rows=rows,controls=controls,pulses=pulses)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--worker',nargs=3);p.add_argument('--output',type=Path);a=p.parse_args()
    if a.worker:worker(Path(a.worker[0]),a.worker[1],Path(a.worker[2]));return
    if not a.output or a.output.exists():p.error('new output required')
    result=run()
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(result['status'],a.output)
if __name__=='__main__':main()
