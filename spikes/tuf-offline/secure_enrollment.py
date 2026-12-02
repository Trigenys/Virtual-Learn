"""Lab enrollment and signed checkpoints. Approved fixture EK/AK input is an administrative trust boundary.
Credential activation proves possession, not vendor EK authenticity. No production service or keys."""
import hmac
import json
import secrets
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from nv_attestation import Authority,require,parse_nv_attest,verify_signature,nv_name,receipt_transition
from trust_continuity import canonical,sha,identifier

CHECKPOINT_DOMAIN=b'Trigenys.VirtualLearn.ST06.Checkpoint.v1\x00'

def command(*args):
    r=subprocess.run(args,capture_output=True,timeout=10)
    require(r.returncode==0,'cryptographic tool failed')
    return r.stdout

class CheckpointSigner:
    def __init__(self,key,pub):
        self.key=Path(key);self.pub=Path(pub)
        self.kid=sha(command('openssl','pkey','-pubin','-in',str(self.pub),'-outform','DER')).hex()
        require(command('openssl','pkey','-in',str(self.key),'-pubout','-outform','DER')==command('openssl','pkey','-pubin','-in',str(self.pub),'-outform','DER'),'signer key mismatch')
    def __call__(self,device,repository,epoch,nonce,generation,digest):
        body=canonical({'schema':1,'type':'checkpoint','policy':'st06-lab-v1','keyId':self.kid,'device':device,'repository':repository,'epoch':epoch,'challenge':nonce.hex(),'generation':str(generation),'digest':digest.hex()})
        with tempfile.TemporaryDirectory(prefix='vl-sign-checkpoint-') as d:
            p=Path(d)/'payload';p.write_bytes(CHECKPOINT_DOMAIN+body)
            signature=command('openssl','pkeyutl','-sign','-rawin','-inkey',str(self.key),'-in',str(p))
        require(len(signature)==64,'Ed25519 signature bounds')
        return body,signature

def verify_checkpoint(pub,body,signature,identity,nonce,generation,digest):
    require(type(body) is bytes and 0<len(body)<=2048 and type(signature) is bytes and len(signature)==64,'checkpoint bounds')
    kid=sha(command('openssl','pkey','-pubin','-in',str(pub),'-outform','DER')).hex()
    wanted=canonical({'schema':1,'type':'checkpoint','policy':'st06-lab-v1','keyId':kid,'device':identity[0],'repository':identity[1],'epoch':identity[2],'challenge':nonce.hex(),'generation':str(generation),'digest':digest.hex()})
    require(hmac.compare_digest(body,wanted),'checkpoint context mismatch')
    with tempfile.TemporaryDirectory(prefix='vl-verify-checkpoint-') as d:
        p=Path(d)/'payload';s=Path(d)/'sig';p.write_bytes(CHECKPOINT_DOMAIN+body);s.write_bytes(signature)
        command('openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(pub),'-in',str(p),'-sigfile',str(s))
    return True

class SecureEnrollment(Authority):
    def __init__(self,file,signer):
        super().__init__(file,signer)
        with closing(self.connect()) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS enrollment_snapshot(nonce BLOB PRIMARY KEY,bundle BLOB NOT NULL,approval BLOB NOT NULL) STRICT')
            db.execute('''CREATE TABLE IF NOT EXISTS enrollment(
              nonce BLOB PRIMARY KEY,device TEXT NOT NULL,repository TEXT NOT NULL,epoch TEXT NOT NULL,
              ek_hash BLOB NOT NULL,ak_name BLOB NOT NULL,pem BLOB NOT NULL,signer BLOB NOT NULL,nv BLOB NOT NULL,
              receipt BLOB NOT NULL,digest BLOB NOT NULL,secret_hash BLOB NOT NULL,
              expires INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0,UNIQUE(device,repository,epoch)) STRICT''')
    def enroll_fixture(self,*args):
        raise ValueError('credential activation mandatory')
    def begin_certified(self,ids,ek_public,ak_public,leaf,intermediates,roots,index,receipt,digest,attributes=0x20020042,bootstrap=None,approval=None):
        from ek_certificate import validate_evidence
        ak_name,pem,signer=validate_evidence(ek_public,ak_public,leaf,intermediates,roots)
        return self.begin_approved(ids,ek_public,ak_name,pem,signer,index,receipt,digest,attributes,bootstrap,approval)
    def begin_approved(self,ids,ek_public,ak_name,pem,signer,index,receipt,digest,attributes=0x20020042,bootstrap=None,approval=None):
        # Only authenticated admin/provisioner may call. These keys are approved fixture inputs, not client declarations.
        require(set(ids)=={'device','repository','epoch','policy'} and all(identifier(ids[k]) for k in ('device','repository','epoch')) and ids['policy']=='st06-lab-v1','approval scope')
        require(type(ek_public) is bytes and 0<len(ek_public)<=4096 and len(ak_name)==34 and ak_name[:2]==b'\x00\x0b' and len(signer)==34 and signer[:2]==b'\x00\x0b' and 0<len(pem)<=4096,'approved key bounds')
        r,calc=receipt_transition(receipt,ids,bytes(32),0)
        require(calc==digest,'initial receipt digest')
        packed=None
        if bootstrap is not None:
            from trust_continuity import encode_bundle
            require(self.snapshot_validator is not None and type(approval) is bytes and len(approval)==32,'independent validator and approval digest required')
            packed,hashes=encode_bundle(bootstrap)
            require(r['metadata']==hashes,'approved bootstrap mismatch')
            require(r['timeFloorMs']<=int(time.time()*1000)+60000,'future receipt floor')
            self.snapshot_validator.verify_pair(packed,packed)
        secret=secrets.token_bytes(32);nonce=secrets.token_bytes(32)
        with tempfile.TemporaryDirectory(prefix='vl-makecredential-') as d:
            p=Path(d);(p/'ek.pub').write_bytes(ek_public);(p/'secret').write_bytes(secret)
            # MakeCredential is genuinely independent of the simulator.
            command('tpm2_makecredential','-Q','-T','none','-u',str(p/'ek.pub'),'-s',str(p/'secret'),'-n',ak_name.hex(),'-o',str(p/'blob'))
            blob=(p/'blob').read_bytes()
        ident=tuple(ids[k] for k in ('device','repository','epoch'))
        with closing(self.connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            require(not db.execute('SELECT 1 FROM device WHERE device=? AND repository=?',ident[:2]).fetchone(),'already enrolled; explicit rotation required')
            # An expired unused challenge can be replaced; a completed enrollment cannot.
            old=db.execute('SELECT nonce,expires,used FROM enrollment WHERE device=? AND repository=? AND epoch=?',ident).fetchone()
            if old:
                require(old[1]<=int(time.time()) and old[2]==0,'enrollment already pending or consumed')
                db.execute('DELETE FROM enrollment_snapshot WHERE nonce=?',(old[0],))
                db.execute('DELETE FROM enrollment WHERE nonce=?',(old[0],))
            db.execute('INSERT INTO enrollment VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0)',(nonce,*ident,sha(ek_public),ak_name,pem,signer,nv_name(index,attributes),receipt,digest,sha(secret),int(time.time())+120))
            if packed is not None:db.execute('INSERT INTO enrollment_snapshot VALUES(?,?,?)',(nonce,packed,approval))
            db.commit()
        return nonce,blob
    def complete(self,identity,nonce,secret,raw,sig,approval=None):
        require(type(nonce) is bytes and len(nonce)==32 and type(secret) is bytes and len(secret)==32,'credential bounds')
        proof=parse_nv_attest(raw)
        with closing(self.connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT device,repository,epoch,pem,signer,nv,receipt,digest,secret_hash,expires,used FROM enrollment WHERE nonce=?',(nonce,)).fetchone()
            require(row is not None and row[:3]==identity and row[9]>int(time.time()) and row[10]==0,'invalid or consumed enrollment')
            pem,signer,index,receipt,digest,secret_hash=row[3:9]
            require(hmac.compare_digest(sha(secret),secret_hash),'credential activation failed')
            require(proof['nonce']==nonce and proof['signer']==signer and proof['index']==index and proof['digest']==digest,'initial evidence mismatch')
            verify_signature(pem,raw,sig)
            require(not db.execute('SELECT 1 FROM device WHERE device=? AND repository=?',identity[:2]).fetchone(),'already enrolled')
            snapshot=db.execute('SELECT bundle,approval FROM enrollment_snapshot WHERE nonce=?',(nonce,)).fetchone()
            if snapshot:
                require(self.snapshot_validator is not None and self.checkpoint_signer is not None and type(approval) is bytes and hmac.compare_digest(snapshot[1],approval),'bootstrap approval changed or unavailable')
                self.snapshot_validator.verify_pair(snapshot[0],snapshot[0])
                db.execute('CREATE TABLE IF NOT EXISTS authority_snapshot(device TEXT,repository TEXT,epoch TEXT,bundle BLOB NOT NULL,PRIMARY KEY(device,repository,epoch)) STRICT')
                db.execute('INSERT INTO authority_snapshot VALUES(?,?,?,?)',(*identity,snapshot[0]))
                body,signature=self.checkpoint_signer(*identity,nonce,1,digest)
                db.execute('INSERT INTO signed_checkpoint VALUES(?,?,?)',(nonce,body,signature))
                db.execute('DELETE FROM enrollment_snapshot WHERE nonce=?',(nonce,))
            db.execute('INSERT INTO device VALUES(?,?,?,?,?,?,?,?,?)',(*identity,pem,signer,index,1,digest,receipt))
            require(db.execute('UPDATE enrollment SET used=1 WHERE nonce=? AND used=0',(nonce,)).rowcount==1,'enrollment race')
            db.commit()
            return (body,signature) if snapshot else None
