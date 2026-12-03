"""Exhaustive FINITE model, not a proof of SQLite/TPM implementation.
Two clients, three generations, arbitrary interleaved crashes and old local snapshot restore.
Anchor persists across modeled crashes; atomic SQLite publication and single writer assumed.
"""
from collections import deque
import json
import sys
from pathlib import Path
# state: (active, pending, anchor, owner, verified, history_mask)
# generation labels abstract unique digests; pending=0 and owner=-1 mean absent.
INIT=(1,0,1,-1,0,1)
MAX=3

def steps(s):
    a,p,h,o,v,m=s
    if o==-1:
        for actor in (0,1): yield 'acquire', (a,p,h,actor,0,m)
        for old in range(1,a):
            yield 'restore_old_local', (old,0,h,-1,0,(1<<old)-1)
        if p: yield 'lose_pending', (a,0,h,-1,0,m)
        if m: yield 'lose_history', (a,p,h,-1,0,0)
    else:
        yield 'crash',(a,p,h,-1,0,m)
        if m & (1<<(a-1)):
            if p and p==a+1 and h==p:
                yield 'recover_publish',(p,0,h,o,0,m|(1<<(p-1)))
            if h==a:
                if p==0 and a<MAX:
                    yield 'verify_new',(a,p,h,o,a+1,m)
                if p==a+1: yield 'reverify_exact',(a,p,h,o,p,m)
                if not p: yield 'authorize',(a,p,h,-1,0,m)
                if not p and v==a+1 and v<=MAX:yield 'prepare',(a,v,h,o,v,m)
                if p==a+1 and v==p:yield 'extend',(a,p,p,o,0,m)
    # Ambiguous reply = crash after extend; no retry until read-back.

def run():
    seen={INIT};q=deque([INIT]);edges=auth=extends=recover=0
    while q:
        s=q.popleft()
        for name,n in steps(s):
            edges+=1
            assert n[2]>=s[2],('anchor rollback',s,name,n)
            if name=='authorize':
                auth+=1;assert s[1]==0 and s[0]==s[2] and s[5]&(1<<(s[0]-1))
            if name=='extend':
                extends+=1;assert s[0]==s[2] and s[1]==s[2]+1 and s[4]==s[1]
            if name=='recover_publish':
                recover+=1;assert n[0]==n[2] and n[2]==s[2] and n[1]==0
            if n not in seen: seen.add(n);q.append(n)
    assert auth and extends and recover
    return {'scope':'bounded abstract model; not implementation or physical proof','states':len(seen),'edges':edges,'authorization_edges':auth,'extend_edges':extends,'recovery_edges':recover,'max_generation':MAX,'writers':2,'violations':0}
if __name__=='__main__':
    report=run();print(json.dumps(report))
    Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+'\n')
