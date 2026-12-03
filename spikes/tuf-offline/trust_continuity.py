"""Experimental receipt/TPM transition protocol, not a production trust provider.
Caller supplies a verified TUF candidate from a private verifier; this module does not verify signatures.
All writers must use the same stable guard, with private paths and no hostile same-identity process.
"""
import base64
import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DOMAIN=b'Trigenys.VirtualLearn.ST06.TrustReceipt.v1\x00'
ROLES=('root','timestamp','snapshot','targets')
ZERO=bytes(32)
def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(b): return hashlib.sha256(b).digest()
def canonical(o): return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')
def expected(previous,receipt): return sha(previous+sha(DOMAIN+receipt))
def identifier(x):
    return isinstance(x,str) and re.fullmatch(r'[A-Za-z0-9._-]{1,128}',x) is not None

def encode_bundle(bundle):
    require(type(bundle) is dict and set(bundle)==set(ROLES),'exact four metadata roles required')
    hashes={}
    for role in ROLES:
        raw=bundle[role]
        require(type(raw) is bytes and 0<len(raw)<=262144,'metadata bounds')
        signed=json.loads(raw)['signed'];v=signed['version']
        require(signed['_type']==role and type(v) is int and 1<=v<2**53,'invalid role/version')
        hashes[role]={'version':v,'sha256':sha(raw).hex()}
    return canonical({r:base64.b64encode(bundle[r]).decode('ascii') for r in ROLES}),hashes

def decode_bundle(raw):
    require(type(raw) is bytes and len(raw)<=1500000,'bundle bounds')
    data=json.loads(raw);require(type(data) is dict and set(data)==set(ROLES),'invalid bundle')
    bundle={r:base64.b64decode(data[r],validate=True) for r in ROLES}
    require(encode_bundle(bundle)[0]==raw,'noncanonical bundle')
    return bundle

class Journal:
    def __init__(self,file,anchor,identity,repository,epoch):
        require(all(map(identifier,(identity,repository,epoch))),'trusted identifiers required')
        self.file=Path(file);self.guard=self.file.with_suffix('.guard.sqlite')
        self.anchor=anchor;self.ids={'device':identity,'repository':repository,'epoch':epoch,'policy':'st06-lab-v1'}
    @contextmanager
    def locked(self,create=False):
        guard=sqlite3.connect(self.guard,timeout=0)
        try:
            guard.execute('BEGIN IMMEDIATE')
            require(create or self.file.is_file(),'journal not provisioned')
            db=sqlite3.connect(self.file,timeout=0)
            try:
                db.execute('PRAGMA synchronous=FULL')
                yield db
            finally: db.close()
        finally: guard.close()
    def record(self,previous,generation,clock,bundle):
        require(type(generation) is int and 1<=generation<=2**64-1,'generation bounds')
        require(type(clock) is int and 0<=clock<2**53,'clock bounds')
        packed,hashes=encode_bundle(bundle)
        receipt=canonical({'schema':1,**self.ids,'generation':str(generation),'previous':previous.hex(),'timeFloorMs':clock,'metadata':hashes})
        return (receipt,packed,expected(previous,receipt))
    def validate(self,row):
        require(row is not None,'missing receipt')
        receipt,bundle,anchor=map(bytes,row)
        require(len(receipt)<=4096 and len(anchor)==32,'receipt bounds')
        r=json.loads(receipt)
        previous=bytes.fromhex(r['previous'])
        require(len(previous)==32,'previous digest bounds')
        require(self.record(previous,int(r['generation']),r['timeFloorMs'],decode_bundle(bundle))==(receipt,bundle,anchor),'receipt or bundle tampered')
        return r
    def row(self,db,slot):
        return db.execute('SELECT receipt,bundle,anchor FROM states WHERE slot=?',(slot,)).fetchone()
    def observe(self):
        value=self.anchor.read()
        require(type(value) is bytes and len(value)==32,'invalid anchor read')
        return value
    def bootstrap(self,bundle,clock):
        """Explicit lab-only initial enrollment. No automatic creation/reset of existing anchor."""
        with self.locked(create=True) as db:
            require(not db.execute("SELECT 1 FROM sqlite_master WHERE name='states'").fetchone(),'already provisioned')
            row=self.record(ZERO,1,clock,bundle)
            # Simulator's freshly defined, unwritten NV EXTEND index starts at zero on first extend.
            # Caller must ensure fresh index; bootstrap is not a normal runtime operation.
            db.execute('CREATE TABLE states(slot TEXT PRIMARY KEY CHECK(slot IN (\'active\',\'pending\')),receipt BLOB NOT NULL,bundle BLOB NOT NULL,anchor BLOB NOT NULL) STRICT')
            db.execute('CREATE TABLE history(generation TEXT PRIMARY KEY,receipt BLOB NOT NULL,anchor BLOB NOT NULL,bundle BLOB NOT NULL) STRICT')
            db.execute("INSERT INTO states VALUES('pending',?,?,?)",row);db.commit()
            self.anchor.extend(sha(DOMAIN+row[0]))
            require(self.observe()==row[2],'bootstrap readback mismatch')
            self.publish(db)
    def publish(self,db):
        pending=self.row(db,'pending');p=self.validate(pending)
        with db:
            db.execute('INSERT INTO history VALUES(?,?,?,?)',(p['generation'],pending[0],pending[2],pending[1]))
            db.execute("DELETE FROM states WHERE slot='active'")
            db.execute("UPDATE states SET slot='active' WHERE slot='pending'")
    def current(self,db):
        active=self.row(db,'active');r=self.validate(active)
        require(db.execute('SELECT receipt,anchor FROM history WHERE generation=?',(r['generation'],)).fetchone()==(active[0],active[2]),'active history mismatch')
        return active,r
    def inspect(self,db):
        active,a=self.current(db);pending=self.row(db,'pending');actual=self.observe()
        if pending is None:
            require(actual==active[2],'anchor mismatch')
            return 'COMMITTED',active
        p=self.validate(pending)
        require(p['previous']==active[2].hex() and int(p['generation'])==int(a['generation'])+1,'invalid transition')
        require(p['timeFloorMs']>=a['timeFloorMs'] and all(p['metadata'][k]['version']>=a['metadata'][k]['version'] for k in ROLES),'rollback transition')
        require(all(p['metadata'][k]['version']!=a['metadata'][k]['version'] or p['metadata'][k]['sha256']==a['metadata'][k]['sha256'] for k in ROLES),'same-version equivocation')
        if actual==pending[2]:
            self.publish(db)
            return 'COMMITTED',pending
        require(actual==active[2],'unexpected anchor state; quarantine')
        return 'PREPARED',pending
    def recover(self):
        """No extend, no pack authorization. Complete only a provably anchored transition."""
        with self.locked() as db:
            return self.inspect(db)[0]
    def prepare(self,bundle,clock):
        with self.locked() as db:
            status,_=self.inspect(db)
            require(status=='COMMITTED','pending candidate requires revalidation')
            active,a=self.current(db)
            candidate=self.record(active[2],int(a['generation'])+1,clock,bundle)
            p=self.validate(candidate)
            require(clock>=a['timeFloorMs'] and all(p['metadata'][k]['version']>=a['metadata'][k]['version'] for k in ROLES),'rollback transition')
            require(all(p['metadata'][k]['version']!=a['metadata'][k]['version'] or p['metadata'][k]['sha256']==a['metadata'][k]['sha256'] for k in ROLES),'same-version equivocation')
            if p['metadata']==a['metadata']:
                return False # No unnecessary NV write for unchanged metadata (time authority separate).
            with db: db.execute("INSERT INTO states VALUES('pending',?,?,?)",candidate)
            return True
    def commit(self,reverified_bundle,clock,inject=lambda phase:None):
        """Exact candidate revalidated by caller. A failed/ambiguous command is never blindly repeated."""
        with self.locked() as db:
            pending=self.row(db,'pending')
            require(pending is not None,'no prepared transition')
            active,a=self.current(db)
            candidate=self.record(active[2],int(a['generation'])+1,clock,reverified_bundle)
            require(candidate==pending,'reverified candidate differs')
            status,row=self.inspect(db)
            if status=='COMMITTED': return # prior command did apply; no second extend
            self.advance_locked(db,active,pending,inject)
    def advance_locked(self,db,active,pending,inject):
        # Caller holds stable journal guard across verification and commit.
        require(self.observe()==active[2],'anchor changed before extend')
        inject('before_extend')
        try: self.anchor.extend(sha(DOMAIN+pending[0]))
        except Exception:
            actual=self.observe()
            if actual==active[2]: raise
            require(actual==pending[2],'ambiguous anchor state; quarantine')
        inject('after_extend')
        require(self.observe()==pending[2],'extend readback mismatch')
        inject('before_publish')
        self.publish(db)
        require(self.observe()==pending[2],'published anchor mismatch')

    def authorize_transition(self,verify_candidate,clock,inject=lambda phase:None,final_check=lambda bundle:None):
        """Experimental online-to-local boundary: verifier runs inside same writer guard.
        Returns only verdict from freshly checked candidate after anchor+publish.
        Callback is trusted code, never pack input; OS clock is not a trusted UTC source.
        """
        with self.locked() as db:
            status,_=self.inspect(db)
            active,a=self.current(db)
            require(type(clock) is int and a['timeFloorMs']<=clock<2**53,'rolled back trust clock')
            pending=self.row(db,'pending')
            # If a command previously applied, inspect already completed publication.
            if pending is not None:
                p=self.validate(pending)
                require(clock>=p['timeFloorMs'],'rolled back pending clock')
            bundle,verdict=verify_candidate(decode_bundle(active[1]))
            if pending is not None:
                # Use the original receipt's time for exact replay, but reverify TUF now.
                candidate=self.record(active[2],int(a['generation'])+1,p['timeFloorMs'],bundle)
                require(candidate==pending,'pending candidate differs; authorized recovery required')
            else:
                candidate=self.record(active[2],int(a['generation'])+1,clock,bundle)
                p=self.validate(candidate)
                require(all(p['metadata'][k]['version']>=a['metadata'][k]['version'] for k in ROLES),'rollback transition')
                require(all(p['metadata'][k]['version']!=a['metadata'][k]['version'] or p['metadata'][k]['sha256']==a['metadata'][k]['sha256'] for k in ROLES),'same-version equivocation')
                if candidate[1]==active[1]:
                    require(self.observe()==active[2],'anchor mismatch')
                    final_check(bundle)
                    return verdict # No metadata transition; freshness remains a separate problem.
                with db: db.execute("INSERT INTO states VALUES('pending',?,?,?)",candidate)
                pending=candidate
            self.advance_locked(db,active,pending,inject)
            final_check(bundle) # If freshness expires after commit, no pack authorization is returned.
            return verdict
    def export_chain(self,checkpoint_generation,checkpoint_digest,*,include_bundles=False):
        """Bounded export only, not an authorization. Caller authenticates checkpoint separately.
        No implicit pruning or migration; a missing prefix requires authorized recovery.
        """
        require(type(checkpoint_generation) is int and 1<=checkpoint_generation<=2**64-1 and type(checkpoint_digest) is bytes and len(checkpoint_digest)==32,'checkpoint bounds')
        with self.locked() as db:
            require(self.row(db,'pending') is None,'pending transition; recover first')
            active,r=self.current(db)
            require(self.observe()==active[2],'anchor mismatch')
            current=int(r['generation'])
            require(checkpoint_generation<=current and current-checkpoint_generation<=32,'reconciliation window exceeded')
            start=db.execute('SELECT anchor FROM history WHERE generation=?',(str(checkpoint_generation),)).fetchone()
            require(start==(checkpoint_digest,),'checkpoint not in local history')
            previous=checkpoint_digest;chain=[]
            for gen in range(checkpoint_generation+1,current+1):
                row=db.execute('SELECT receipt,anchor,bundle FROM history WHERE generation=?',(str(gen),)).fetchone()
                require(row is not None,'missing history')
                raw,digest,packed=row
                require(len(raw)<=4096,'history receipt bounds')
                v=json.loads(raw)
                require(canonical(v)==raw and v['generation']==str(gen) and v['previous']==previous.hex() and all(v[k]==val for k,val in self.ids.items()) and expected(previous,raw)==digest,'history continuity mismatch')
                bundle=decode_bundle(packed)
                require(self.record(previous,gen,v['timeFloorMs'],bundle)==(raw,packed,digest),'history metadata mismatch')
                chain.append((raw,bundle) if include_bundles else raw);previous=digest
            require(previous==active[2],'history does not reach anchored state')
            return chain
    def accepted(self):
        """Return exact anchored bytes only when there is no uncommitted candidate."""
        with self.locked() as db:
            require(self.row(db,'pending') is None,'pending transition; recover first')
            active,_=self.current(db)
            require(self.observe()==active[2],'anchor mismatch')
            return decode_bundle(active[1])
