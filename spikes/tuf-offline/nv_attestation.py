"""Lab authority: pinned enrollment, narrow TPMS_ATTEST/NV parser, one-time challenges.
No network service, EK certificate validation or hardware trust claim. OpenSSL verifies RSA/SHA256.
Only a pre-authorized fixture enrollment is accepted; never trust keys sent in a proof.
"""
import hashlib
import json
import secrets
import sqlite3
import struct
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from trust_continuity import canonical,DOMAIN,ROLES,sha,expected,identifier

def require(ok,msg):
    if not ok: raise ValueError(msg)

def nv_name(index,attributes=0x20020042):
    # Explicit lab template: OWNERWRITE | OWNERREAD | NT_EXTEND | WRITTEN, SHA256, no policy, size 32.
    require(attributes in (0x20020042,0x20020044,0x20040044),'approved NV template')
    public=struct.pack('>IHIHH',index,0x000b,attributes,0,32)
    return b'\x00\x0b'+sha(public)

def parse_nv_attest(raw):
    """Decode ONLY exact TPM_ST_ATTEST_NV with bounded SHA256 names and 32-byte digest."""
    require(type(raw) is bytes and 0<len(raw)<=1024,'attestation bounds')
    pos=0
    def take(n):
        nonlocal pos
        require(pos+n<=len(raw),'truncated attestation')
        v=raw[pos:pos+n];pos+=n;return v
    def integer(n): return int.from_bytes(take(n),'big')
    def tpm2b(limit):
        n=integer(2);require(n<=limit,'TPM2B bounds');return take(n)
    require(integer(4)==0xff544347 and integer(2)==0x8014,'wrong attestation magic/type')
    signer=tpm2b(68);nonce=tpm2b(64)
    clock=integer(8);reset=integer(4);restart=integer(4);safe=integer(1);firmware=integer(8)
    index=tpm2b(68);offset=integer(2);digest=tpm2b(32)
    require(pos==len(raw) and len(signer)==34 and signer[:2]==b'\x00\x0b' and len(nonce)==32 and len(index)==34 and index[:2]==b'\x00\x0b' and offset==0 and len(digest)==32 and safe in (0,1),'invalid NV evidence structure')
    return {'signer':signer,'nonce':nonce,'index':index,'digest':digest,'clock':clock,'reset':reset,'restart':restart,'safe':safe,'firmware':firmware}

def verify_signature(pem,raw,sig):
    require(type(pem) is bytes and len(pem)<=4096 and type(sig) is bytes and len(sig)==256,'RSA proof bounds')
    with tempfile.TemporaryDirectory(prefix='vl-attest-verify-') as tmp:
        d=Path(tmp)
        for name,content in [('ak.pem',pem),('attest.bin',raw),('sig.bin',sig)]: (d/name).write_bytes(content)
        r=subprocess.run(['openssl','dgst','-sha256','-verify',str(d/'ak.pem'),'-signature',str(d/'sig.bin'),str(d/'attest.bin')],capture_output=True,timeout=5)
        require(r.returncode==0,'invalid attestation signature')

def receipt_transition(raw,ids,previous,generation):
    require(type(raw) is bytes and 0<len(raw)<=4096,'receipt bounds')
    r=json.loads(raw)
    require(canonical(r)==raw and set(r)=={'schema','device','repository','epoch','policy','generation','previous','timeFloorMs','metadata'},'receipt schema')
    require(r['schema']==1 and all(r[k]==v for k,v in ids.items()) and r['generation']==str(generation+1) and r['previous']==previous.hex(),'receipt continuity')
    require(type(r['timeFloorMs']) is int and 0<=r['timeFloorMs']<2**53 and set(r['metadata'])==set(ROLES),'receipt metadata')
    for role in ROLES:
        m=r['metadata'][role]
        require(set(m)=={'version','sha256'} and type(m['version']) is int and 1<=m['version']<2**53 and isinstance(m['sha256'],str) and len(m['sha256'])==64 and bytes.fromhex(m['sha256']).hex()==m['sha256'],'role digest')
    return r,expected(previous,raw)

class Authority:
    """SQLite reference backend outside restored device state; trusted caller authenticates enrollment.
    Uses server wall time only for challenge TTL in this lab; no trusted-time client API.
    """
    def __init__(self,file,checkpoint_signer=None):
        self.file=Path(file)
        self.checkpoint_signer=checkpoint_signer
        self.snapshot_validator=None
        with closing(sqlite3.connect(self.file)) as db,db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS device(device TEXT,repository TEXT,epoch TEXT,pem BLOB NOT NULL,signer BLOB NOT NULL,nv BLOB NOT NULL,generation INTEGER NOT NULL,digest BLOB NOT NULL,receipt BLOB NOT NULL,PRIMARY KEY(device,repository,epoch)) STRICT;
              CREATE TABLE IF NOT EXISTS challenge(nonce BLOB PRIMARY KEY,device TEXT NOT NULL,repository TEXT NOT NULL,epoch TEXT NOT NULL,action TEXT NOT NULL,expires INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0) STRICT;
              CREATE TABLE IF NOT EXISTS audit(nonce BLOB PRIMARY KEY,generation INTEGER NOT NULL,digest BLOB NOT NULL) STRICT;
              CREATE TABLE IF NOT EXISTS signed_checkpoint(nonce BLOB PRIMARY KEY,body BLOB NOT NULL,signature BLOB NOT NULL) STRICT;
            ''')
    def connect(self):
        db=sqlite3.connect(self.file,timeout=2)
        db.execute('PRAGMA synchronous=FULL')
        return db
    def enroll_fixture(self,ids,pem,signer,index,receipt,digest):
        require(all(identifier(ids[k]) for k in ('device','repository','epoch')) and ids['policy']=='st06-lab-v1','enrollment identity')
        r,calc=receipt_transition(receipt,ids,bytes(32),0)
        require(calc==digest and len(signer)==34 and signer[:2]==b'\x00\x0b','enrollment evidence')
        with closing(self.connect()) as db,db:
            db.execute('INSERT INTO device VALUES(?,?,?,?,?,?,?,?,?)',(*(ids[k] for k in ('device','repository','epoch')),pem,signer,nv_name(index),1,digest,receipt))
    def challenge(self,device,repository,epoch,ttl=60):
        require(type(ttl) is int and 1<=ttl<=60,'challenge ttl')
        with closing(self.connect()) as db,db:
            require(db.execute('SELECT 1 FROM device WHERE device=? AND repository=? AND epoch=?',(device,repository,epoch)).fetchone(),'unknown enrollment')
            nonce=secrets.token_bytes(32)
            db.execute('INSERT INTO challenge VALUES(?,?,?,?,?,?,0)',(nonce,device,repository,epoch,'reconcile',int(time.time())+ttl))
        return nonce
    def reconcile(self,device,repository,epoch,nonce,raw,sig,chain,candidate=None,history=None):
        require(type(nonce) is bytes and len(nonce)==32 and type(chain) is list and len(chain)<=32,'proof bounds')
        proof=parse_nv_attest(raw)
        with closing(self.connect()) as db:
            # One transaction serializes challenge consumption + checkpoint + audit.
            db.execute('BEGIN IMMEDIATE')
            c=db.execute('SELECT device,repository,epoch,action,expires,used FROM challenge WHERE nonce=?',(nonce,)).fetchone()
            require(c is not None and c[:4]==(device,repository,epoch,'reconcile') and c[4]>int(time.time()) and c[5]==0,'invalid, expired or consumed challenge')
            row=db.execute('SELECT pem,signer,nv,generation,digest,receipt FROM device WHERE device=? AND repository=? AND epoch=?',(device,repository,epoch)).fetchone()
            require(row is not None,'unknown enrollment')
            pem,signer,index,gen,prev,last=row
            require(proof['nonce']==nonce and proof['signer']==signer and proof['index']==index,'proof identity, nonce or index mismatch')
            verify_signature(pem,raw,sig)
            ids={'device':device,'repository':repository,'epoch':epoch,'policy':'st06-lab-v1'}
            previous_gen=gen;previous_digest=prev
            old=json.loads(last)
            for receipt in chain:
                new,prev=receipt_transition(receipt,ids,prev,gen)
                require(new['timeFloorMs']>=old['timeFloorMs'] and all(new['metadata'][k]['version']>=old['metadata'][k]['version'] and (new['metadata'][k]['version']!=old['metadata'][k]['version'] or new['metadata'][k]['sha256']==old['metadata'][k]['sha256']) for k in ROLES),'rollback or equivocation')
                old=new;last=receipt;gen+=1
                require(gen<2**63,'registry generation bounds')
            require(prev==proof['digest'],'checkpoint/extension proof mismatch')
            if self.snapshot_validator is not None:
                self.snapshot_validator(db,(device,repository,epoch),last,candidate,chain,history)
            require(db.execute('UPDATE challenge SET used=1 WHERE nonce=? AND used=0',(nonce,)).rowcount==1,'challenge race')
            require(db.execute('UPDATE device SET generation=?,digest=?,receipt=? WHERE device=? AND repository=? AND epoch=? AND generation=? AND digest=?',(gen,prev,last,device,repository,epoch,previous_gen,previous_digest)).rowcount==1,'checkpoint race')
            db.execute('INSERT INTO audit VALUES(?,?,?)',(nonce,gen,prev))
            if self.checkpoint_signer is not None:
                body,signature=self.checkpoint_signer(device,repository,epoch,nonce,gen,prev)
                db.execute('INSERT INTO signed_checkpoint VALUES(?,?,?)',(nonce,body,signature))
            db.commit()
            return gen,prev
