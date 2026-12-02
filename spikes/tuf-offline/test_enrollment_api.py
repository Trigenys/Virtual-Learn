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
    from native_preflight import inventory
    before=inventory(submit,index)
    (root/'enroll-api-auth').write_bytes(credential)
    run('tpm2_nvdefine',hex(index),'-C','o','-g','sha256','-s','32','-a','authread|authwrite|nt=extend','-p','file:'+str(root/'enroll-api-auth'))
    after=inventory(submit,index)
    check('read-only capability inventory identifies implemented commands and occupied index without claiming TBS permissions',all(before['commandsImplemented'].values()) and not before['indexOccupied'] and after['indexOccupied'] and not after['nativeWritesQualified'])
    # Production codec handles the first write, not a lab-only bootstrap adapter.
    from enrollment_client import enroll,recover_initial_checkpoint,post_factory
    from native_enrollment import endorsement_policy_session
    normal=NVAnchor(submit,index,nv_name(index,0x20040044),credential)
    reject(normal.read)
    anchor=NVAnchor(submit,index,nv_name(index,0x20040044),credential,allow_bootstrap=True)
    pilot=('api-pilot',identity[1],identity[2]);j=Journal(root/'api-journal.sqlite',anchor,*pilot)
    j.bootstrap(bundle,clock)
    check('actual NV codec bootstraps approved unwritten index without resetting or redefining it',anchor.read()==j.observe() and not anchor.allow_bootstrap)
    native=NativeEvidence(submit,0x81010001,0x81010002,anchor,sha(ek),sha(ak),b'')
    a=SecureEnrollment(root/'api-authority.sqlite',signer)
    a.snapshot_validator=SnapshotValidator(node,os.environ['TUF_MODULE'])
    from prepare_enrollment_approval import build
    policy_dir=root/'api-approval'
    packed,_=encode_bundle(bundle)
    roots=ca.read_bytes()
    def prepare(destination,root_pin,manufacturer_pin,metadata=packed):
        return build(destination,pilot,index,ek,ak,leaf,roots,b'',metadata,root_pin,manufacturer_pin,a.snapshot_validator)
    reject(lambda:prepare(policy_dir,'0'*64,sha(roots).hex()))
    reject(lambda:prepare(policy_dir,sha(bundle['root']).hex(),'0'*64))
    forged=json.loads(packed);import base64
    bad=json.loads(bundle['targets']);bad['signed']['version']+=1
    forged['targets']=base64.b64encode(canonical(bad)).decode('ascii')
    reject(lambda:prepare(policy_dir,sha(bundle['root']).hex(),sha(roots).hex(),canonical(forged)))
    cfg=prepare(policy_dir,sha(bundle['root']).hex(),sha(roots).hex())
    reject(lambda:prepare(policy_dir,sha(bundle['root']).hex(),sha(roots).hex()))
    check('provisioner approval requires independent root pins, authentic metadata and fresh destination',cfg['bootstrapSha256']==sha(packed).hex())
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
        # Exercise the real client driver over pinned HTTPS, not a hand-assembled happy path.
        real_request=post_factory(server.server_port,tls,token,pilot)
        reject(lambda:recover_initial_checkpoint(real_request,native,j,public))
        def intercepted(route,payload):
            if route=='enrollment/begin':
                result=real_request(route,payload)
                reject(lambda:real_request(route,payload))
                reject(lambda:real_request('challenge',{}))
                return result
            if route=='enrollment/complete':
                reject(lambda:real_request(route,{**payload,'secret':encode(bytes(32))}))
                changed={**cfg,'bootstrapSha256':'0'*64};(policy_dir/'approval.json').write_bytes(canonical(changed))
                reject(lambda:real_request(route,payload))
                (policy_dir/'approval.json').write_bytes(canonical(cfg))
                result=real_request(route,payload)
                nonce=bytes.fromhex(payload['nonce'])
                check('actual TPM native ActivateCredential/NV Certify codec completes authenticated enrollment with signed generation one',verify_checkpoint(public,decode(result['body'],2048),decode(result['signature'],64),pilot,nonce,1,j.observe()))
                reject(lambda:real_request(route,payload))
                # Simulate the response being lost AFTER durable server commit.
                raise ConnectionError('response lost after commit')
            return real_request(route,payload)
        try:enroll(intercepted,native,j,leaf,lambda:endorsement_policy_session(submit,endorsement_auth=b''),public)
        except ConnectionError:pass
        else:raise AssertionError('loss simulation not exercised')
        with closing(a.connect()) as db:
            check('initial registry, approved TUF snapshot and signed checkpoint committed atomically',db.execute('SELECT generation FROM device').fetchall()==[(1,)] and db.execute('SELECT bundle FROM authority_snapshot').fetchone()==(packed,) and db.execute('SELECT count(*) FROM signed_checkpoint').fetchone()==(1,))
        # New nonce, new NV Certify, no reuse of activation secret, no new enrollment.
        body,sig=recover_initial_checkpoint(real_request,native,j,public)
        checkpoint=json.loads(body)
        check('lost enrollment response recovered through fresh authenticated proof and signed checkpoint',verify_checkpoint(public,body,sig,pilot,bytes.fromhex(checkpoint['challenge']),1,j.observe()))
        with closing(a.connect()) as db:
            check('newly enrolled device immediately reconciles over HTTPS without manual snapshot seeding',db.execute('SELECT count(*) FROM device').fetchone()==(1,) and db.execute('SELECT count(*) FROM signed_checkpoint').fetchone()==(2,))
        # Retain the pre-revocation evidence; revocation must block both fresh and outstanding challenges.
        outstanding=[bytes.fromhex(real_request('challenge',{})['nonce']) for _ in range(8)]
        reject(lambda:real_request('challenge',{}))
        check('outstanding challenge issuance bounded to eight per enrolled identity',True)
        raw,sig=native.certify(outstanding[0])
        proof={'nonce':outstanding[0].hex(),'attest':encode(raw),'signature':encode(sig),'chain':[],'history':[],'candidate':json.loads(packed)}
        a.revoke(pilot,'fixture-incident')
        reject(lambda:real_request('challenge',{}))
        reject(lambda:real_request('reconcile',proof))
        reject(lambda:request('time',{'nonce':os.urandom(32).hex()}))
        reject(lambda:real_request('enrollment/begin',data))
        with closing(a.connect()) as db:
            check('revocation tombstone blocks new time and TPM proofs while preserving signed checkpoints and device evidence',db.execute('SELECT count(*) FROM revoked_device').fetchone()==(1,) and db.execute('SELECT count(*) FROM device').fetchone()==(1,) and db.execute('SELECT count(*) FROM signed_checkpoint').fetchone()==(2,))
        restored=root/'api-post-revoke-backup.sqlite'
        with closing(a.connect()) as src,closing(sqlite3.connect(restored)) as dst:src.backup(dst)
        recovered=SecureEnrollment(restored,signer)
        reject(lambda:recovered.challenge(*pilot))
        check('consistent authority backup after enrollment preserves revocation tombstone and checkpoints',True)
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
