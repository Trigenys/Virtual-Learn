"""End-to-end enrollment driver for a provisioned application TPM and committed local journal.
No physical TPM provisioning or owner authorization guesses. Auth token and activation secret remain in memory.
"""
import ssl
import urllib.request
import urllib.error
from pathlib import Path
from authority_transport import decode,encode,strict_json
from oidc_keys import NoRedirect
from secure_enrollment import verify_checkpoint
from trust_continuity import canonical,require,identifier,decode_bundle

def post_factory(port,tls_bundle,token,identity):
    require(type(port) is int and 1024<=port<=65535,'tunnel port bounds')
    require(len(identity)==3 and all(map(identifier,identity)),'exact pilot identity')
    ctx=ssl.create_default_context(cafile=str(tls_bundle))
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    def request(route,data):
        require(route in ('enrollment/begin','enrollment/complete','challenge','reconcile'),'unexpected enrollment route')
        r=urllib.request.Request('https://127.0.0.1:'+str(port)+'/v1/'+route,data=canonical({'identity':list(identity),**data}),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        try:
            with opener.open(r,timeout=45) as response:
                raw=response.read(8193);require(len(raw)<=8192,'response bounds')
                return strict_json(raw)
        except urllib.error.HTTPError as e:
            status=e.code;e.close();raise ValueError('enrollment refused HTTP '+str(status)) from None
    return request

def enroll(request,native,journal,leaf,open_policy_session,checkpoint_pub):
    identity=tuple(journal.ids[k] for k in ('device','repository','epoch'))
    # Lock local journal across activation + proof; no writer may advance during bootstrap.
    with journal.locked() as db:
        require(journal.row(db,'pending') is None,'recover pending journal first')
        active,receipt=journal.current(db)
        require(receipt['generation']=='1' and journal.observe()==active[2],'initial anchored state required')
        result=request('enrollment/begin',{'ek':encode(native.ek_public),'ak':encode(native.ak_public),'leaf':encode(leaf),'receipt':encode(active[0]),'digest':active[2].hex()})
        require(set(result)=={'nonce','credential'},'enrollment challenge schema')
        nonce=bytes.fromhex(result['nonce']);require(len(nonce)==32,'challenge bounds')
        with open_policy_session() as session:
            secret=native.activate(decode(result['credential'],2048),session)
        raw,sig=native.certify(nonce)
        require(journal.observe()==active[2],'anchor changed during enrollment')
        result=request('enrollment/complete',{'nonce':nonce.hex(),'secret':encode(secret),'attest':encode(raw),'signature':encode(sig)})
        require(set(result)=={'body','signature'},'checkpoint response schema')
        body,signature=decode(result['body'],2048),decode(result['signature'],64)
        verify_checkpoint(checkpoint_pub,body,signature,identity,nonce,1,active[2])
        return body,signature

def login_and_enroll(port,tls_bundle,native,journal,leaf,open_policy_session,checkpoint_pub):
    from auth_client import login
    identity=tuple(journal.ids[k] for k in ('device','repository','epoch'))
    request=post_factory(port,tls_bundle,login(),identity)
    return enroll(request,native,journal,leaf,open_policy_session,checkpoint_pub)

def recover_initial_checkpoint(request,native,journal,checkpoint_pub):
    """Explicit recovery after ambiguous complete: fresh TPM proof, no reenrollment or replay.
    Only generation 1 and same device/epoch/anchor. If server never committed, fail closed.
    """
    identity=tuple(journal.ids[k] for k in ('device','repository','epoch'))
    with journal.locked() as db:
        require(journal.row(db,'pending') is None,'recover pending journal first')
        active,receipt=journal.current(db)
        require(receipt['generation']=='1' and journal.observe()==active[2],'exact initial anchored state required')
        reply=request('challenge',{})
        require(set(reply)=={'nonce'},'challenge schema')
        nonce=bytes.fromhex(reply['nonce']);require(len(nonce)==32,'challenge bounds')
        raw,sig=native.certify(nonce)
        require(journal.observe()==active[2],'anchor changed during recovery')
        result=request('reconcile',{'nonce':nonce.hex(),'attest':encode(raw),'signature':encode(sig),'chain':[],'history':[],'candidate':{k:encode(v) for k,v in decode_bundle(active[1]).items()}})
        require(set(result)=={'body','signature'},'checkpoint schema')
        body,signature=decode(result['body'],2048),decode(result['signature'],64)
        verify_checkpoint(checkpoint_pub,body,signature,identity,nonce,1,active[2])
        return body,signature
