"""Actual Packs/CAS, shared TUF verifier, isolated candidate and journal. Test-only anchor enrollment."""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

HERE=Path(__file__).resolve().parent
CORE=HERE.parent/'sqlite-core'
sys.path.insert(0,str(CORE))
from local_cas import LocalCAS,StorageError
from trusted_pack_session import TrustedPacks
from continuity_session import ContinuityTrustSession
from trust_continuity import Journal
from test_nv_binding import MemoryAnchor,TPMAnchor,interrupt_at

def exercise(root,f,anchor):
    checks=[]
    def check(name,ok):
        assert ok,name
        checks.append(name);print('PASS: '+name,flush=True)
    def reject(fn):
        try: fn()
        except StorageError: return
        raise AssertionError('expected fail closed')
    dec=lambda m:{k:base64.b64decode(v,validate=True) for k,v in m.items()}
    j=Journal(root/'continuity.sqlite',anchor,'fixture-device','fixture-repo','fixture-epoch')
    initial=dec(f['initial'])
    j.bootstrap(initial,f['clock'])
    trust=ContinuityTrustSession(f['node'],os.environ['TUF_MODULE'],j)
    base,mid,top=map(base64.b64decode,f['manifests'])
    with closing(sqlite3.connect(root/'packs.db',cached_statements=0)) as db:
        db.execute('PRAGMA foreign_keys=ON');db.execute('PRAGMA recursive_triggers=ON')
        ddl=(CORE/'001_autonomous_core.sql').read_text()
        match=re.search(r'CREATE TABLE content_releases \([\s\S]*?\) STRICT;',ddl)
        for script in (match.group(),*((CORE/n).read_text() for n in ('013_asset_registry.sql','014_pack_lifecycle.sql'))):db.executescript(script)
        cas=LocalCAS(root/'cas');packs=TrustedPacks(db,cas,'win-x64',trust)
        packs.put_asset(io.BytesIO(b'asset'),hashlib.sha256(b'asset').hexdigest(),5)
        m=[dec(x) for x in f['updates']]
        for raw in (base,mid,top): release=packs.stage(raw,m[0],1)
        packs.activate(release,m[0],2)
        check('real stage and activation on anchored verified metadata',anchor.calls==1 and db.execute("SELECT state FROM installed_packs WHERE release_id=?",(release,)).fetchone()==('active',))
        # Only timestamp of newer release: refresh fails with missing new snapshot.
        reject(lambda:packs.activate(release,{'timestamp.json':m[1]['timestamp.json']},3))
        check('failed isolated refresh leaves exact active state and NV unchanged',j.accepted()==initial and anchor.calls==1)
        trust.inject=interrupt_at('before_extend')
        reject(lambda:packs.activate(release,m[1],4))
        check('interruption before extend leaves PREPARED and no new authorization',j.recover()=='PREPARED' and anchor.calls==1)
        trust.inject=lambda phase:None
        reject(lambda:packs.activate(release,m[2],5))
        packs.activate(release,m[1],6)
        check('fresh TUF revalidation of exact pending state commits once',anchor.calls==2)
        trust.inject=interrupt_at('after_extend')
        reject(lambda:packs.activate(release,m[2],7))
        trust.inject=lambda phase:None
        packs.activate(release,m[2],8)
        check('interrupted post-extend operation recovered before fresh authorization',anchor.calls==3)
        old=root/'old.sqlite';shutil.copyfile(j.file,old)
        reject(lambda:packs.activate(release,m[3],9)) # revoked base
        check('valid new repository state anchored even when dependency target revoked',anchor.calls==4 and json.loads(j.accepted()['targets'])['signed']['version']==4)
        reject(lambda:packs.activate(release,m[2],10))
        check('old signed media cannot authorize pack after revocation',anchor.calls==4)
        # Preserve previously produced content, no activation-state destructive side effect.
        check('revocation blocks operation without deleting installed packs or CAS',db.execute('SELECT count(*) FROM installed_packs').fetchone()==(3,) and db.execute('PRAGMA integrity_check').fetchone()==('ok',) and not db.execute('PRAGMA foreign_key_check').fetchall())
        shutil.copyfile(old,j.file)
        reject(lambda:packs.activate(release,m[2],11))
        check('restored journal rejected in actual pack operation',anchor.calls==4)
    return checks

def main():
    f=json.load(sys.stdin)
    real=os.environ.get('ST06_NV_EXTEND_REAL')=='1'
    with tempfile.TemporaryDirectory(prefix='vl-continuity-integration-') as d:
        root=Path(d)
        if real:
            from tpm_lab_support import run,start,stop,assert_free_ports
            assert_free_ports()
            state=root/'tpm';state.mkdir(mode=0o700)
            with (root/'swtpm.log').open('w+b') as log:
                p=start(state,log)
                try:
                    run('tpm2_nvdefine',TPMAnchor.INDEX,'-C','o','-g','sha256','-s','32','-a','ownerread|ownerwrite|nt=extend')
                    checks=exercise(root,f,TPMAnchor(run,root))
                finally:stop(p)
        else:checks=exercise(root,f,MemoryAnchor())
    report={'scope':'opt-in real pack operation integration; no production enrollment','real_swtpm':real,'checks':checks,'count':len(checks)}
    if os.environ.get('ST06_NV_CONTINUITY_REPORT'):
        Path(os.environ['ST06_NV_CONTINUITY_REPORT']).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__':main()
