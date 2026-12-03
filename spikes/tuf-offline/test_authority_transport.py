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

def exercise(root,authority,j,identity,certify,bundle,next_clock,public,node,manifests,check,reject):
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
    from oidc_keys import OIDCKeys,DiscoveredTokenGate
    from authority_transport import b64url
    def jwk(pub,identifier):
        raw=command('openssl','pkey','-pubin','-in',str(pub),'-outform','DER')
        return {'kty':'OKP','crv':'Ed25519','alg':'EdDSA','use':'sig','kid':identifier,'x':b64url(raw[-32:])}
    current=[jwk(issuer_pub,kid)]
    clock=[10.]
    def discovery(url):
        if url==issuer+'/.well-known/openid-configuration':return {'issuer':issuer,'jwks_uri':issuer+'/jwks'}
        if url==issuer+'/jwks':return {'keys':current.copy()}
        raise ValueError('unexpected discovery URL')
    source=OIDCKeys(issuer,fetch=discovery,clock=lambda:clock[0])
    gate=DiscoveredTokenGate(source,audience,{('operator','school',identity)})
    next_key,next_pub=keypair('issuer-next')
    assert source.resolve(kid)
    current.append(jwk(next_pub,'next'));clock[0]+=3
    assert source.resolve('next') and source.resolve(kid)
    current[:]=[jwk(next_pub,'next')];clock[0]+=61
    assert source.resolve('next')
    reject(lambda:source.resolve(kid))
    current[:]=[jwk(issuer_pub,kid)];clock[0]+=3
    assert source.resolve(kid)
    check('OIDC discovery JWKS rotation overlap and retired key refusal',True)
    bad_source=OIDCKeys(issuer,fetch=lambda url:{'issuer':issuer,'jwks_uri':'https://other.invalid/jwks'})
    reject(lambda:bad_source.resolve(kid))
    check('OIDC refuses cross-origin JWKS discovery',True)
    def token(**overrides):
        now=int(time.time())
        claims={'iss':issuer,'aud':[audience],'sub':'operator','org':{'id':'school'},'app':'virtual-learn','client_id':'virtual-learn-trust','roles':['trust-operator'],'scope':'openid org roles','iat':now,'exp':now+300,**overrides}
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
        reject(lambda:request('challenge',{},token(client_id='other-client')))
        reject(lambda:request('challenge',{},token(exp=int(time.time())-1)))
        reject(lambda:request('challenge',{},tok[:-1]+('A' if tok[-1]!='A' else 'B')))
        check('HTTPS rejects wrong audience, tenant, role, expiry and modified token',True)
        previous=j.observe()
        assert j.prepare(bundle(3),next_clock)
        j.commit(bundle(3),next_clock)
        history=j.export_chain(3,previous,include_bundles=True)
        chain=[r for r,b in history]
        check('offline device advanced while HTTPS authority retained checkpoint 3',len(chain)==1 and j.observe()!=previous)
        nonce=bytes.fromhex(request('challenge',{})['nonce'])
        raw,sig=certify(root,nonce)
        data={'nonce':nonce.hex(),'attest':encode(raw),'signature':encode(sig),'chain':[encode(r) for r in chain],'history':[{k:encode(v) for k,v in b.items()} for r,b in history],'candidate':{k:encode(v) for k,v in j.accepted().items()}}
        wrong={**data,'candidate':{**data['candidate'],'targets':encode(b'{}')}}
        reject(lambda:request('reconcile',wrong))
        reject(lambda:request('reconcile',{**data,'history':[]}))
        reject(lambda:request('reconcile',{**data,'history':[wrong['candidate']]}))
        out=request('reconcile',data)
        check('authority requires exact metadata for every historical receipt',True)
        check('HTTPS proof reconciled with independent TUF validation and signed checkpoint',verify_checkpoint(public,decode(out['body'],2048),decode(out['signature'],64),identity,nonce,4,j.observe()))
        reject(lambda:request('reconcile',data))
        check('HTTPS replay rejected after successful atomic reconciliation',True)
        # Fresh authority time proof, separate key, local monotonic bound.
        from boot_clock import boot_elapsed_ns
        tn=secrets.token_bytes(32);start=boot_elapsed_ns()
        proof=request('time',{'nonce':tn.hex()})
        body,signature=decode(proof['body'],2048),decode(proof['signature'],64)
        window=TimeWindow(time_pub,identity,tn,body,signature,start)
        check_expirations(j.accepted(),window.latest())
        check('signed authority time bounds real TUF metadata expiration',True)
        reject(lambda:TimeWindow(time_pub,identity,secrets.token_bytes(32),body,signature,start))
        reject(lambda:TimeWindow(time_pub,identity,tn,body,signature,start-61_000_000_000))
        reject(lambda:check_expirations(j.accepted(),window.latest()+365*86400000))
        regressed=TimeWindow(time_pub,identity,tn,body,signature,start,clock=lambda:start+1_000_000)
        regressed.clock=lambda:start
        reject(regressed.latest)
        check('suspend-inclusive time window rejects monotonic regression',True)
        check('time nonce replay, stale window and expired metadata refused',True)
        # Exercise the actual opt-in verifier with the signed time proof, not just a helper.
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).parent.parent/'sqlite-core'))
        from continuity_session import ContinuityTrustSession
        from local_cas import StorageError
        from hashlib import sha256
        accepted=j.accepted()
        update={('timestamp.json' if role=='timestamp' else str(json.loads(raw)['signed']['version'])+'.'+role+'.json'):raw for role,raw in accepted.items() if role!='root'}
        raws=[base64.b64decode(x,validate=True) for x in manifests]
        try:ContinuityTrustSession(node,os.environ['TUF_MODULE'],j,require_signed_time=True)
        except StorageError:pass
        else:raise AssertionError('strict pilot accepted no time window')
        session=ContinuityTrustSession(node,os.environ['TUF_MODULE'],j,time_window=window,require_signed_time=True)
        before=j.observe()
        check('real TUF authorization accepts a fresh signed time window',session.authorize(update,raws)==frozenset(sha256(r).hexdigest() for r in raws))
        window.clock=lambda:start+61_000_000_000
        try:session.authorize(update,raws)
        except StorageError:pass
        else:raise AssertionError('expired time proof authorized pack')
        check('runtime refuses expired signed time without wall-clock fallback or new NV write',j.observe()==before)
        try:session.assert_fresh()
        except (StorageError,ValueError):pass
        else:raise AssertionError('expired authorization passed final commit check')
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
