"""Full authenticated bootstrap with real swtpm evidence and independent approved TUF state."""
import os
import json
import ssl
import sqlite3
import threading
import time
import urllib.request
import urllib.error
from contextlib import closing
from pathlib import Path
from authority_transport import TokenGate,SnapshotValidator,TimeSigner,serve,sign_ed25519,b64url,encode,decode
from secure_enrollment import SecureEnrollment,command,verify_checkpoint
from enrollment_policy import EnrollmentPolicy
from trust_continuity import canonical,encode_bundle,sha,Journal
from nv_attestation import nv_name

def exercise(root,identity,bundle,clock,node,signer,public,ek,ak,leaf,ca,run,submit,check,reject):
    from windows_native_anchor import NVAnchor,header,tpm2b,parse_response
    from native_enrollment import NativeEvidence,password,call,take2
    from test_nv_attestation import read_receipt
    import struct
    index=0x150001b;credential=os.urandom(16).hex().encode()
    (root/'enroll-api-auth').write_bytes(credential)
    run('tpm2_nvdefine',hex(index),'-C','o','-g','sha256','-s','32','-a','authread|authwrite|nt=extend','-p','file:'+str(root/'enroll-api-auth'))
    # First write sets WRITTEN; Journal bootstrap itself must perform the first extend.
    class BootstrapAnchor(NVAnchor):
        def read(self):
            # Simulator-only read of unwritten NV: require exact TPM_RC_NV_UNINITIALIZED.
            try:return super().read()
            except ValueError:
                raw=parse_response(submit(header(0x8001,0x169,struct.pack('>I',index))),0x8001)
                p,_=take2(raw,32);require_unwritten=struct.unpack('>IHIHH',p)[2]==0x00040044
                if require_unwritten:return bytes(32)
                raise
        def extend(self,digest):
            # First initialization deliberately performed by lab provisioning tool, never host.
            raw=parse_response(submit(header(0x8001,0x169,struct.pack('>I',index))),0x8001)
            p,_=take2(raw,32)
            if struct.unpack('>IHIHH',p)[2]==0x00040044:
                f=root/'enroll-api-init';f.write_bytes(digest)
                run('tpm2_nvextend',hex(index),'-C',hex(index),'-P','file:'+str(root/'enroll-api-auth'),'-i',str(f))
            else:super().extend(digest)
    anchor=BootstrapAnchor(submit,index,nv_name(index,0x20040044),credential)
    pilot=('api-pilot',identity[1],identity[2]);j=Journal(root/'api-journal.sqlite',anchor,*pilot)
    j.bootstrap(bundle,clock)
    native=NativeEvidence(submit,0x81010001,0x81010002,anchor,sha(ek),sha(ak),b'')
    a=SecureEnrollment(root/'api-authority.sqlite',signer)
    a.snapshot_validator=SnapshotValidator(node,os.environ['TUF_MODULE'])
    policy_dir=root/'api-approval';policy_dir.mkdir()
    packed,_=encode_bundle(bundle)
    roots=ca.read_bytes()
    for name,data in [('roots.pem',roots),('intermediates.pem',b''),('bootstrap.json',packed)]: (policy_dir/name).write_bytes(data)
    cfg={'schema':1,'identity':list(pilot),'ekSha256':sha(ek).hex(),'akSha256':sha(ak).hex(),'leafSha256':sha(leaf).hex(),'rootsSha256':sha(roots).hex(),'intermediatesSha256':sha(b'').hex(),'bootstrapSha256':sha(packed).hex(),'index':index,'attributes':0x20040044}
    (policy_dir/'approval.json').write_bytes(canonical(cfg))
    private=root/'api-issuer.key';pub=root/'api-issuer.pub'
    command('openssl','genpkey','-algorithm','ED25519','-out',str(private));command('openssl','pkey','-in',str(private),'-pubout','-out',str(pub))
    tls=root/'api-tls.crt';tls_key=root/'api-tls.key'
    command('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(tls_key),'-out',str(tls))
    issuer='https://issuer.invalid';audience='https://authority.invalid'
    gate=TokenGate(pub,issuer,audience,'api',{('operator','school',pilot)})
    now=int(time.time());claims={'iss':issuer,'aud':audience,'sub':'operator','org':{'id':'school'},'app':'virtual-learn','client_id':'virtual-learn-trust','roles':['trust-operator'],'scope':'openid org roles','iat':now,'exp':now+300}
    msg=b64url(canonical({'alg':'EdDSA','typ':'at+jwt','kid':'api'}))+'.'+b64url(canonical(claims))
    token=msg+'.'+b64url(sign_ed25519(private,msg.encode('ascii')))
    server=serve(a,gate,TimeSigner(private),tls,tls_key,enrollment_policy=EnrollmentPolicy(policy_dir))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    ctx=ssl.create_default_context(cafile=str(tls))
    def request(route,data,auth=True,scope=pilot):
        headers={'Content-Type':'application/json'}
        if auth:headers['Authorization']='Bearer '+token
        req=urllib.request.Request('https://127.0.0.1:'+str(server.server_port)+'/v1/'+route,data=canonical({'identity':list(scope),**data}),headers=headers)
        try:
            with urllib.request.urlopen(req,context=ctx,timeout=30) as r:return json.load(r)
        except urllib.error.HTTPError as e:
            e.close();raise ValueError('request refused') from e
    try:
        data={'ek':encode(ek),'ak':encode(ak),'leaf':encode(leaf),'receipt':encode(read_receipt(j)),'digest':j.observe().hex()}
        reject(lambda:request('enrollment/begin',data,False))
        reject(lambda:request('enrollment/begin',data,scope=('wrong',*pilot[1:])))
        reject(lambda:request('enrollment/begin',{**data,'ak':encode(ek)}))
        check('enrollment endpoint denies anonymous, unassigned and unapproved AK',True)
        out=request('enrollment/begin',data)
        reject(lambda:request('enrollment/begin',data))
        reject(lambda:request('challenge',{}))
        nonce=bytes.fromhex(out['nonce']);blob=decode(out['credential'],2048)
        # Real simulator policy session, empty endorsement auth ONLY in disposable lab.
        nonce_caller=os.urandom(32)
        start=struct.pack('>II',0x40000007,0x40000007)+tpm2b(nonce_caller)+tpm2b(b'')+b'\x01'+bytes.fromhex('0010000b')
        response=parse_response(submit(header(0x8001,0x176,start)),0x8001)
        session=int.from_bytes(response[:4],'big');_,rest=take2(response[4:],64);assert not rest
        try:
            call(submit,0x151,[0x4000000b,session],password(b''),tpm2b(b'')*3+struct.pack('>i',0),1)
            secret=native.activate(blob,session)
        finally:
            # Session may already have been consumed. No retry of activation.
            submit(header(0x8001,0x165,struct.pack('>I',session)))
        raw,sig=native.certify(nonce)
        payload={'nonce':nonce.hex(),'secret':encode(secret),'attest':encode(raw),'signature':encode(sig)}
        reject(lambda:request('enrollment/complete',{**payload,'secret':encode(bytes(32))}))
        # Changed approval after begin must not consume or accept pending evidence.
        changed={**cfg,'bootstrapSha256':'0'*64};(policy_dir/'approval.json').write_bytes(canonical(changed))
        reject(lambda:request('enrollment/complete',payload))
        (policy_dir/'approval.json').write_bytes(canonical(cfg))
        result=request('enrollment/complete',payload)
        check('actual TPM native ActivateCredential/NV Certify codec completes authenticated enrollment with signed generation one',verify_checkpoint(public,decode(result['body'],2048),decode(result['signature'],64),pilot,nonce,1,j.observe()))
        reject(lambda:request('enrollment/complete',payload))
        with closing(a.connect()) as db:
            check('initial registry, approved TUF snapshot and signed checkpoint committed atomically',db.execute('SELECT generation FROM device').fetchall()==[(1,)] and db.execute('SELECT bundle FROM authority_snapshot').fetchone()==(packed,) and db.execute('SELECT count(*) FROM signed_checkpoint').fetchone()==(1,))
        challenge=bytes.fromhex(request('challenge',{})['nonce']);raw,sig=native.certify(challenge)
        r=request('reconcile',{'nonce':challenge.hex(),'attest':encode(raw),'signature':encode(sig),'chain':[],'history':[],'candidate':json.loads(packed)})
        check('newly enrolled device immediately reconciles over HTTPS without manual snapshot seeding',verify_checkpoint(public,decode(r['body'],2048),decode(r['signature'],64),pilot,challenge,1,j.observe()))
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
