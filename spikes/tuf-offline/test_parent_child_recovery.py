"""Cross-process integration, synthetic fixture only; never kill unrelated processes."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from contextlib import ExitStack

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'sqlite-core'))
from trusted_pack_session import TrustSession, operation_lock, recover_operation_lock
from local_cas import StorageError

def resources(f):
    return [Path(f['dir'])/'parent-test.db', Path(f['dir'])/'parent-test-cas', Path(f['cache'])]

def parent(f):
    with ExitStack() as stack:
        for p in resources(f):
            stack.enter_context(operation_lock(p))
        # Child publishes its PID only after taking the actual verifier guard.
        js = "const fs=require('node:fs');require(process.argv[1]).acquireVerifierSession(process.argv[2]);fs.writeFileSync(process.argv[3],String(process.pid));setTimeout(()=>process.exit(0),20000);"
        child = subprocess.Popen([f['node'], '-e', js, str(HERE/'verifier_guard.cjs'), f['cache'], f['ready']], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            child.wait(timeout=25)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

def reject(fn):
    try:
        fn()
    except StorageError:
        return
    raise AssertionError('expected maintenance refusal')

def run(f):
    db, cas, cache = resources(f)
    audit = Path(f['dir'])/'parent-child-recovery.jsonl'
    f['ready'] = str(Path(f['dir'])/'verifier-ready')
    trust = TrustSession(f['node'], HERE/'trust_session.cjs', os.environ['TUF_MODULE'], cache, f['anchorPath'], f['identity'])
    recover = lambda: trust.recover_verifier(db,cas,'parent-child-crash',audit)
    p = subprocess.Popen([sys.executable, __file__, 'parent'], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid = None
    try:
        p.stdin.write(json.dumps(f).encode())
        p.stdin.close()
        deadline = time.monotonic()+7
        while time.monotonic()<deadline:
            if Path(f['ready']).exists():
                raw=Path(f['ready']).read_text()
                if raw.isdigit():
                    pid=int(raw)
                    break
            if p.poll() is not None:
                raise AssertionError('parent exited before handshake')
            time.sleep(.05)
        assert pid is not None, 'verifier handshake timeout'
        reject(recover)  # Parent and child alive.
        p.kill()
        p.wait(timeout=5)
        reject(recover)  # Parent dead, Node still owns its own guard.
        assert (cache/'.verify-lock').is_dir()
        os.kill(pid, signal.SIGTERM)
        pid=None
        deadline=time.monotonic()+5
        while True:
            try:
                recover()
                break
            except StorageError:
                if time.monotonic()>=deadline:
                    raise
                time.sleep(.1)
        assert not (cache/'.verify-lock').exists()
        for resource in resources(f):
            recover_operation_lock(resource,cache,'parent-child-crash',audit)
            assert not resource.with_name(resource.name+'.pack-operation-lock').exists()
        records=[json.loads(line) for line in audit.read_text().splitlines()]
        assert len(records)==4 and all(r['incident']=='parent-child-crash' for r in records)
        assert records[0]['action']=='authorized-verifier-orphan-removal-intent'
        print('PASS: parent killed, live orphan verifier refused, both guards released after child death, audited recovery')
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=5)
        if pid is not None:
            try: os.kill(pid,signal.SIGTERM)
            except OSError: pass

if __name__=='__main__':
    f=json.load(sys.stdin)
    if len(sys.argv)>1 and sys.argv[1]=='parent': parent(f)
    else: run(f)
