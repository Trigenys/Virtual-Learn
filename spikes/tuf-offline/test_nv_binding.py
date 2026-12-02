"""Synthetic fault injection and real swtpm NV_Extend with exact verified TUF snapshots.
No production TPM, enrollment, trusted time or pack authorization.
"""
import base64
import json
import os
import shutil
import sqlite3
from contextlib import closing
import sys
import tempfile
from pathlib import Path
from trust_continuity import Journal,sha,ZERO,DOMAIN,expected

class MemoryAnchor:
    def __init__(self): self.value=ZERO;self.calls=0;self.lose=False
    def read(self): return self.value
    def extend(self,digest):
        self.value=sha(self.value+digest);self.calls+=1
        if self.lose: raise TimeoutError('simulated lost response')

class TPMAnchor:
    INDEX='0x1500017'
    def __init__(self,run,root,authfile=None): self.run=run;self.root=root;self.calls=0;self.lose=False;self.authfile=authfile
    def read(self):
        result=self.run('tpm2_nvread',self.INDEX,'-C','o','-s','32')
        if len(result.stdout)!=32: raise ValueError('NV digest length')
        return result.stdout
    def extend(self,digest):
        p=self.root/'extend-input.bin';p.write_bytes(digest)
        auth=['-C','o'] if self.authfile is None else ['-C',self.INDEX,'-P','file:'+str(self.authfile)]
        self.run('tpm2_nvextend',self.INDEX,*auth,'-i',str(p))
        self.calls+=1
        if self.lose: raise TimeoutError('simulated lost response after real NV command')

def reject(fn):
    try: fn()
    except (ValueError,TimeoutError,sqlite3.Error): return
    raise AssertionError('expected refusal')

def interrupt_at(point):
    def stop(phase):
        if phase==point: raise RuntimeError('injected interruption: '+point)
    return stop

def interrupted(fn):
    try: fn()
    except RuntimeError as e:
        assert 'injected interruption' in str(e);return
    raise AssertionError('interruption not reached')

def exercise(root,anchor,snapshots):
    checks=[]
    def check(name,condition):
        assert condition,name
        checks.append(name);print('PASS: '+name,flush=True)
    bundle=lambda i:{k:base64.b64decode(v,validate=True) for k,v in snapshots[i]['metadata'].items()}
    clock=lambda i:snapshots[i]['clock']
    path=root/'journal.sqlite'
    j=Journal(path,anchor,'fixture-device','fixture-repo','fixture-epoch')
    j.bootstrap(bundle(0),clock(0))
    check('exact TUF metadata bootstrap bound to SHA256 NV digest',j.accepted()==bundle(0))
    check('no NV write for identical metadata',not j.prepare(bundle(0),clock(0)) and anchor.calls==1)
    # First boundary: PREPARED durable, old anchor remains. No automatic retry.
    assert j.prepare(bundle(1),clock(1))
    interrupted(lambda:j.commit(bundle(1),clock(1),interrupt_at('before_extend')))
    j=Journal(path,anchor,'fixture-device','fixture-repo','fixture-epoch')
    reject(j.accepted)
    check('prepared crash leaves old anchor and no authorization',j.recover()=='PREPARED' and anchor.calls==1)
    reject(lambda:j.commit(bundle(2),clock(2)))
    check('different revalidated candidate rejected',anchor.calls==1)
    j.commit(bundle(1),clock(1))
    check('exact revalidated candidate commits once',j.accepted()==bundle(1) and anchor.calls==2)
    old=root/'old.sqlite';shutil.copyfile(path,old)
    # Second boundary: actual extend occurred; publish interrupted.
    assert j.prepare(bundle(2),clock(2))
    interrupted(lambda:j.commit(bundle(2),clock(2),interrupt_at('after_extend')))
    j=Journal(path,anchor,'fixture-device','fixture-repo','fixture-epoch')
    reject(j.accepted)
    check('post-extend crash recovered without second extend',j.recover()=='COMMITTED' and j.accepted()==bundle(2) and anchor.calls==3)
    # Lost response, not a second extend.
    assert j.prepare(bundle(3),clock(3))
    anchor.lose=True;j.commit(bundle(3),clock(3));anchor.lose=False
    check('lost response settled by hardware readback',j.accepted()==bundle(3) and anchor.calls==4)
    reject(lambda:j.prepare(bundle(1),clock(3)))
    check('older signed TUF snapshot cannot become a new transition',anchor.calls==4)
    # Tamper a same-generation receipt and restore exact committed DB.
    final=root/'final.sqlite';shutil.copyfile(path,final)
    with closing(sqlite3.connect(path)) as db, db:
        raw=db.execute("SELECT receipt FROM states WHERE slot='active'").fetchone()[0]
        r=json.loads(raw);r['metadata']['targets']['sha256']='0'*64
        db.execute("UPDATE states SET receipt=? WHERE slot='active'",(json.dumps(r).encode(),))
    reject(j.accepted);check('forged receipt rejected even at same generation',anchor.calls==4)
    shutil.copyfile(final,path)
    shutil.copyfile(old,path);reject(j.accepted);reject(j.recover)
    check('old journal rollback rejected with retained NV digest',anchor.calls==4)
    shutil.copyfile(final,path)
    wrong=Journal(path,anchor,'other-device','fixture-repo','fixture-epoch')
    reject(wrong.accepted)
    check('device identity bound to receipt',anchor.calls==4)
    # Lost journal after anchor advancement: fail closed; no automatic bootstrap.
    assert j.prepare(bundle(4),clock(4))
    interrupted(lambda:j.commit(bundle(4),clock(4),interrupt_at('before_publish')))
    with closing(sqlite3.connect(path)) as db, db: db.execute("DELETE FROM states WHERE slot='pending'")
    reject(j.recover);reject(j.accepted)
    check('missing prepared journal after extend fails closed',anchor.calls==5)
    return checks

def main():
    snapshots=json.load(sys.stdin)
    report={'scope':'verified TUF snapshot binding experiment, not runtime integration','real_swtpm':os.environ.get('ST06_NV_EXTEND_REAL')=='1','checks':[]}
    with tempfile.TemporaryDirectory(prefix='vl-nv-extend-') as d:
        root=Path(d)
        if report['real_swtpm']:
            from tpm_lab_support import run,start,stop,assert_free_ports
            assert_free_ports()
            state=root/'tpm';state.mkdir(mode=0o700)
            with (root/'swtpm.log').open('w+b') as log:
                p=start(state,log)
                try:
                    run('tpm2_nvdefine',TPMAnchor.INDEX,'-C','o','-g','sha256','-s','32','-a','ownerread|ownerwrite|nt=extend')
                    anchor=TPMAnchor(run,root)
                    report['checks']=exercise(root,anchor,snapshots)
                    digest=anchor.read()
                    stop(p);p=None;p=start(state,log)
                    assert anchor.read()==digest
                    report['checks'].append('NV extend digest persists across emulator restart')
                    print('PASS: NV extend digest persists across emulator restart')
                finally:
                    if p is not None: stop(p)
        else: report['checks']=exercise(root,MemoryAnchor(),snapshots)
    report['count']=len(report['checks'])
    if os.environ.get('ST06_NV_EXTEND_REPORT'):
        out=Path(os.environ['ST06_NV_EXTEND_REPORT']);out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__': main()
