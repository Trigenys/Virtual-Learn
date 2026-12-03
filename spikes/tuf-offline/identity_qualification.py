"""Interactive qualification of real Auth, exact ACL, verified TLS and signed time.
No enrollment or persistent access token. Run on the operator's PC, not the VPS."""
import argparse
import secrets
import ssl
import urllib.request
import urllib.error
from pathlib import Path
from auth_client import login,ISSUER,RESOURCE
from oidc_keys import OIDCKeys,DiscoveredTokenGate,NoRedirect
from authority_transport import TimeWindow,decode,strict_json
from boot_clock import boot_elapsed_ns
from trust_continuity import canonical,identifier,require

def qualify(args):
    identity=(args.device,args.repository,args.epoch)
    require(all(identifier(v) for v in (args.sub,args.org,*identity)),'identity bounds')
    require(1024<=args.port<=65535,'port bounds')
    context=ssl.create_default_context(cafile=str(args.tls_bundle))
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=context))
    base='https://127.0.0.1:'+str(args.port)
    with opener.open(base+'/health',timeout=8) as r:
        require(r.status==200 and strict_json(r.read(4096))=={'status':'ok'},'TLS health')
    token=login()
    require(DiscoveredTokenGate(OIDCKeys(ISSUER),RESOURCE,{(args.sub,args.org,identity)}).authorize(token,identity),'actual signed Auth token rejected')
    def post(scope,credential):
        nonce=secrets.token_bytes(32)
        payload=canonical({'identity':list(scope),'nonce':nonce.hex()})
        headers={'Content-Type':'application/json'}
        if credential is not None:headers['Authorization']='Bearer '+credential
        req=urllib.request.Request(base+'/v1/time',data=payload,headers=headers)
        start=boot_elapsed_ns()
        try:
            with opener.open(req,timeout=15) as r:
                raw=r.read(8193);require(len(raw)<=8192,'response bounds')
                return r.status,strict_json(raw),nonce,start
        except urllib.error.HTTPError as e:
            code=e.code;e.close();return code,None,nonce,start
    require(post(identity,None)[0]==403,'anonymous request not refused')
    for n,label in enumerate(('device','repository','epoch')):
        wrong=list(identity);wrong[n]='wrong-'+secrets.token_hex(16)
        require(post(wrong,token)[0]==403,'wrong '+label+' accepted')
    status,data,nonce,start=post(identity,token)
    require(status==200 and set(data)=={'body','signature'},'approved assignment refused')
    window=TimeWindow(args.time_pub,identity,nonce,decode(data['body'],2048),decode(data['signature'],64),start)
    window.latest()
    print('ST06_IDENTITY_QUALIFICATION_OK: signed JWT, TLS, exact ACL, anonymous/wrong device/repository/epoch denied, signed time verified')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('sub','org','device','repository','epoch'):p.add_argument('--'+k,required=True)
    p.add_argument('--port',type=int,default=18797)
    p.add_argument('--tls-bundle',type=Path,required=True)
    p.add_argument('--time-pub',type=Path,required=True)
    qualify(p.parse_args())
