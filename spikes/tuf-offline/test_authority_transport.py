"""Reuse real enrolled TPM and journal from the existing lab. Real loopback TLS, fixture issuer keys."""
import base64
import json
import os
import secrets
import ssl
import threading
import time
import urllib.request
import urllib.error
from authority_transport import TokenGate,SnapshotValidator,TimeSigner,TimeWindow,check_expirations,serve,sign_ed25519,b64url,encode,decode
from secure_enrollment import command,verify_checkpoint
from trust_continuity import canonical

def exercise(root,authority,j,identity,certify,bundle,checkpoint,public,node,check,reject):
    # New fixture issuer key and time key (separate from checkpoint).
    def keypair(name):
        private=root/(name+'.key');pub=root/(name+'.pub')
        command('openssl','genpkey','-algorithm','ED25519','-out',str(private))
        command('openssl','pkey','-in',str(private),'-pubout','-out',str(pub))
        return private,pub
    issuer_key,issuer_pub=keypair('issuer');time_key,time_pub=keypair('time')
    cert=root/'tls.crt';key=root/'tls.key'
    command('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert))
    issuer='https://auth.fixture.invalid';audience='https://trust.fixture.invalid';kid='fixture'
    gate=TokenGate(issuer_pub,issuer,audience,kid,{('operator','school',identity)})
    def token(**overrides):
        now=int(time.time())
        claims={'iss':issuer,'aud':[audience],'sub':'operator','org':{'id':'school'},'app':'virtual-learn','roles':['trust-operator'],'scope':'openid org roles','iat':now,'exp':now+300,**overrides}
        msg=b64url(canonical({'alg':'EdDSA','typ':'at+jwt','kid':kid}))+'.'+b64url(canonical(claims))
        return msg+'.'+b64url(sign_ed25519(issuer_key,msg.encode('ascii')))
    tok=token()
    validator=SnapshotValidator(node,os.environ['TUF_MODULE'])
    # Server is initialized with an independent authorized, exact current snapshot.
    validator.seed(authority,identity,j.accepted())
    authority.snapshot_validator=validator
    server=serve(authority,gate,TimeSigner(time_key),cert,key)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    ctx=ssl.create_default_context(cafile=str(cert))
    def request(route,data,credential=tok):
        r=urllib.request.Request('https://127.0.0.1:'+str(server.server_port)+'/v1/'+route,data=canonical({'identity':list(identity),**data}),headers={'Authorization':'Bearer '+credential,'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(r,context=ctx,timeout=25) as response:return json.load(response)
        except urllib.error.HTTPError as e:raise ValueError('HTTP '+str(e.code)) from e
    try:
        reject(lambda:request('challenge',{},token(aud=['wrong'])))
        reject(lambda:request('challenge',{},token(org={'id':'other-school'})))
        reject(lambda:request('challenge',{},token(roles=['student'])))
        reject(lambda:request('challenge',{},token(exp=int(time.time())-1)))
        reject(lambda:request('challenge',{},tok[:-1]+('A' if tok[-1]!='A' else 'B')))
        check('HTTPS rejects wrong audience, tenant, role, expiry and modified token',True)
        nonce=bytes.fromhex(request('challenge',{})['nonce'])
        raw,sig=certify(root,nonce)
        data={'nonce':nonce.hex(),'attest':encode(raw),'signature':encode(sig),'chain':[],'candidate':{k:encode(v) for k,v in j.accepted().items()}}
        wrong={**data,'candidate':{**data['candidate'],'targets':encode(b'{}')}}
        reject(lambda:request('reconcile',wrong))
        out=request('reconcile',data)
        check('HTTPS proof reconciled with independent TUF validation and signed checkpoint',verify_checkpoint(public,decode(out['body'],2048),decode(out['signature'],64),identity,nonce,3,j.observe()))
        reject(lambda:request('reconcile',data))
        check('HTTPS replay rejected after successful atomic reconciliation',True)
        # Fresh authority time proof, separate key, local monotonic bound.
        tn=secrets.token_bytes(32);start=time.monotonic_ns()
        proof=request('time',{'nonce':tn.hex()})
        body,signature=decode(proof['body'],2048),decode(proof['signature'],64)
        window=TimeWindow(time_pub,identity,tn,body,signature,start)
        check_expirations(j.accepted(),window.latest())
        check('signed authority time bounds real TUF metadata expiration',True)
        reject(lambda:TimeWindow(time_pub,identity,secrets.token_bytes(32),body,signature,start))
        reject(lambda:TimeWindow(time_pub,identity,tn,body,signature,start-61_000_000_000))
        reject(lambda:check_expirations(j.accepted(),window.latest()+365*86400000))
        check('time nonce replay, stale window and expired metadata refused',True)
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
