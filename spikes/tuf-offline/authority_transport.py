"""Isolated HTTPS reference adapter for a draft Trigenys Auth contract.
Pinned test issuer key, explicit resource ACL, no discovery/rotation/deployment. No client admin secrets.
"""
import base64
import hmac
import http.server
import json
import ssl
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from secure_enrollment import command
from trust_continuity import canonical,encode_bundle,decode_bundle,sha,identifier,ROLES
from nv_attestation import require

def strict_json(raw):
    def unique(pairs):
        out={}
        for k,v in pairs:
            require(k not in out,'duplicate JSON member');out[k]=v
        return out
    return json.loads(raw,object_pairs_hook=unique)

def b64url(b):return base64.urlsafe_b64encode(b).rstrip(b'=').decode('ascii')
def unurl(v,limit):
    require(type(v) is str and 0<len(v)<=limit,'token bounds')
    b=base64.urlsafe_b64decode(v+'='*(-len(v)%4))
    require(b64url(b)==v,'noncanonical token encoding')
    return b
def encode(b):return base64.b64encode(b).decode('ascii')
def decode(v,max_bytes):
    require(type(v) is str and len(v)<=4*((max_bytes+2)//3),'request field bounds')
    b=base64.b64decode(v,validate=True)
    require(len(b)<=max_bytes and encode(b)==v,'invalid request encoding');return b

def sign_ed25519(key,message):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'message';p.write_bytes(message)
        s=command('openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(p))
        require(len(s)==64,'signature size');return s
def verify_ed25519(pub,message,sig):
    require(type(sig) is bytes and len(sig)==64,'signature size')
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'message';s=Path(d)/'signature';p.write_bytes(message);s.write_bytes(sig)
        command('openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(pub),'-in',str(p),'-sigfile',str(s))

class TokenGate:
    def __init__(self,pub,issuer,audience,kid,assignments):
        self.pub,self.issuer,self.audience,self.kid,self.assignments=pub,issuer,audience,kid,assignments
    def authorize(self,token,identity):
        require(type(token) is str and len(token)<=8192,'token bounds')
        pieces=token.split('.');require(len(pieces)==3,'compact token required')
        h,p,s=pieces;head=strict_json(unurl(h,512));claims=strict_json(unurl(p,6000))
        require(head=={'alg':'EdDSA','typ':'at+jwt','kid':self.kid},'token type/algorithm/key')
        verify_ed25519(self.pub,(h+'.'+p).encode('ascii'),unurl(s,128))
        now=int(time.time());aud=claims.get('aud');aud=[aud] if isinstance(aud,str) else aud
        require(claims.get('iss')==self.issuer and type(aud) is list and self.audience in aud and all(isinstance(x,str) for x in aud),'issuer/audience')
        require(type(claims.get('exp')) is int and type(claims.get('iat')) is int and claims['iat']<=now<claims['exp'] and claims['exp']-claims['iat']<=900,'token time')
        require(claims.get('app')=='virtual-learn' and claims.get('client_id')=='virtual-learn-trust' and type(claims.get('scope')) is str and {'org','roles'}<=set(claims['scope'].split()) and type(claims.get('roles')) is list and 'trust-operator' in claims['roles'],'application permission')
        org=claims.get('org');require(type(org) is dict and isinstance(org.get('id'),str) and isinstance(claims.get('sub'),str),'identity claims')
        require((claims['sub'],org['id'],identity) in self.assignments,'resource permission')
        return True

class SnapshotValidator:
    def __init__(self,node,module):
        self.command=[str(node),str(Path(__file__).with_name('authority_tuf.cjs')),str(module)]
    def seed(self,authority,identity,bundle):
        packed,hashes=encode_bundle(bundle)
        with closing(authority.connect()) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS authority_snapshot(device TEXT,repository TEXT,epoch TEXT,bundle BLOB NOT NULL,PRIMARY KEY(device,repository,epoch)) STRICT')
            row=db.execute('SELECT receipt FROM device WHERE device=? AND repository=? AND epoch=?',identity).fetchone()
            require(row is not None and json.loads(row[0])['metadata']==hashes,'approved bootstrap mismatch')
            db.execute('INSERT INTO authority_snapshot VALUES(?,?,?,?)',(*identity,packed))
    def __call__(self,db,identity,receipt,candidate,chain,history):
        require(type(candidate) is dict,'snapshot required')
        packed,hashes=encode_bundle(candidate)
        require(json.loads(receipt)['metadata']==hashes,'receipt/metadata mismatch')
        row=db.execute('SELECT bundle FROM authority_snapshot WHERE device=? AND repository=? AND epoch=?',identity).fetchone()
        require(row is not None,'independent trusted snapshot missing')
        require(type(history) is list and len(history)==len(chain) and len(history)<=8,'historical snapshot batch required')
        active=row[0]
        for raw,historical in zip(chain,history):
            nxt,hashes=encode_bundle(historical)
            require(json.loads(raw)['metadata']==hashes,'historical receipt mismatch')
            self.verify_pair(active,nxt);active=nxt
        require(active==packed,'final snapshot differs from verified history')
        self.verify_pair(active,packed) # Freshness even for empty chain.

        require(db.execute('UPDATE authority_snapshot SET bundle=? WHERE device=? AND repository=? AND epoch=?',(packed,*identity)).rowcount==1,'snapshot update failed')

    def verify_bootstrap(self,packed):
        self.verify_pair(packed,packed,bootstrap=True)

    def verify_pair(self,active,packed,*,bootstrap=False):
        data={'active':json.loads(active),'candidate':json.loads(packed)}
        if bootstrap:data['bootstrap']=True
        request=canonical(data)
        result=subprocess.run(self.command,input=request,capture_output=True,timeout=15)
        require(result.returncode==0 and result.stdout==b'verified','independent TUF validation failed')

from boot_clock import boot_elapsed_ns

TIME_DOMAIN=b'Trigenys.VirtualLearn.ST06.Time.v1\x00'
class TimeSigner:
    def __init__(self,key):self.key=key
    def issue(self,identity,nonce):
        require(type(nonce) is bytes and len(nonce)==32,'time nonce')
        now=time.time_ns()//1_000_000
        body=canonical({'schema':1,'type':'time','device':identity[0],'repository':identity[1],'epoch':identity[2],'nonce':nonce.hex(),'issuedMs':now,'ttlMs':60000})
        return body,sign_ed25519(self.key,TIME_DOMAIN+body)

class TimeWindow:
    """In-process conservative UTC upper bound. Requires trusted server time and monotonic OS timer.
    No persistence/reboot reuse, no hardware-clock assurance, no automatic offline extension."""
    def __init__(self,pub,identity,nonce,body,sig,start,clock=boot_elapsed_ns):
        require(type(body) is bytes and len(body)<=2048,'time response size')
        verify_ed25519(pub,TIME_DOMAIN+body,sig)
        r=strict_json(body)
        require(canonical(r)==body and set(r)=={'schema','type','device','repository','epoch','nonce','issuedMs','ttlMs'} and r['schema']==1 and r['type']=='time' and (r['device'],r['repository'],r['epoch'])==identity and r['nonce']==nonce.hex(),'time response context')
        require(type(r['issuedMs']) is int and 0<r['issuedMs']<2**53 and r['ttlMs']==60000,'time response bounds')
        self.identity=identity;self.issued=r['issuedMs'];self.start=start;self.clock=clock;self.last=start
        self.latest()
    def latest(self):
        current=self.clock()
        require(current>=self.last and 0<=current-self.start<60_000_000_000,'time window expired or monotonic regression')
        self.last=current
        return self.issued+(current-self.start+999999)//1000000+50 # conservative timer-resolution allowance; not a certified drift bound

def check_expirations(bundle,latest):
    from datetime import datetime,timezone
    require(type(latest) is int and latest>0,'time bound')
    for role in ROLES:
        expiry=json.loads(bundle[role])['signed']['expires']
        dt=datetime.fromisoformat(expiry.replace('Z','+00:00'))
        require(dt.tzinfo is not None and int(dt.timestamp()*1000)>latest,'expired TUF metadata at authenticated upper bound')

def serve(authority,gate,time_signer,cert,key,*,port=0,bind='127.0.0.1',enrollment_policy=None):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path!='/health':
                self.send_error(404);return
            raw=b'{"status":"ok"}'
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        def do_POST(self):
            code=400;reply={'error':'invalid_request'}
            try:
                self.connection.settimeout(20)
                require(self.path in ('/v1/challenge','/v1/reconcile','/v1/time','/v1/enrollment/begin','/v1/enrollment/complete'),'unknown route')
                require(self.headers.get('Transfer-Encoding') is None and self.headers.get('Content-Type')=='application/json','request content type')
                n=int(self.headers.get('Content-Length','0'));require(0<n<=14000000,'request length')
                data=strict_json(self.rfile.read(n))
                identity=tuple(data['identity']);require(len(identity)==3 and all(identifier(x) for x in identity),'identity')
                code=403;reply={'error':'access_denied'}
                token=self.headers.get('Authorization','')
                require(token.startswith('Bearer ') and gate.authorize(token[7:],identity),'authorization')
                code=400;reply={'error':'invalid_request'}
                if self.path.startswith('/v1/enrollment/'):
                    require(enrollment_policy is not None,'enrollment disabled')
                    fn=enrollment_policy.begin if self.path.endswith('/begin') else enrollment_policy.complete
                    reply=fn(authority,identity,data)
                elif self.path=='/v1/challenge':
                    require(set(data)=={'identity'},'challenge schema')
                    reply={'nonce':authority.challenge(*identity).hex()}
                elif self.path=='/v1/time':
                    require(set(data)=={'identity','nonce'},'time schema')
                    nonce=bytes.fromhex(data['nonce'])
                    body,sig=authority.issue_time(identity,nonce,time_signer)
                    reply={'body':encode(body),'signature':encode(sig)}
                else:
                    require(set(data)=={'identity','nonce','attest','signature','chain','candidate','history'},'reconciliation schema')
                    nonce=bytes.fromhex(data['nonce']);require(type(data['chain']) is list and len(data['chain'])<=8 and type(data['history']) is list and len(data['history'])==len(data['chain']),'chain bounds')
                    candidate={k:decode(v,262144) for k,v in data['candidate'].items()}
                    history=[{k:decode(v,262144) for k,v in item.items()} for item in data['history']]
                    authority.reconcile(*identity,nonce,decode(data['attest'],1024),decode(data['signature'],256),[decode(x,4096) for x in data['chain']],candidate,history)
                    with closing(authority.connect()) as db:
                        body,sig=db.execute('SELECT body,signature FROM signed_checkpoint WHERE nonce=?',(nonce,)).fetchone()
                    reply={'body':encode(body),'signature':encode(sig)}
                code=200
            except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError,subprocess.SubprocessError):pass
            raw=canonical(reply)
            self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    require(authority.snapshot_validator is not None and authority.checkpoint_signer is not None,'authority verification mandatory')
    server=http.server.HTTPServer((bind,port),Handler)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.load_cert_chain(cert,key)
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    return server
