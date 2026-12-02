"""Native operator login using Trigenys Auth public client. No client secret, password or persistent token.
Browser interaction is explicit; bind exact registered loopback before authorization.
"""
import base64
import hashlib
import http.server
import json
import secrets
import ssl
import time
import urllib.parse
import urllib.request
import webbrowser
from oidc_keys import OIDCKeys,NoRedirect,origin
from authority_transport import require,strict_json

ISSUER='https://auth.trigenys.com'
CLIENT='virtual-learn-trust'
RESOURCE='https://virtual-learn.trigenys.com/trust'
REDIRECT='http://127.0.0.1:43953/callback'
SCOPE='openid org roles'
def b64(raw):return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')

def build_request(discovery,verifier,state):
    require(discovery.get('issuer')==ISSUER,'issuer mismatch')
    auth=discovery['authorization_endpoint'];token=discovery['token_endpoint']
    require(origin(auth)==origin(ISSUER) and origin(token)==origin(ISSUER),'cross-origin endpoint')
    require('S256' in discovery.get('code_challenge_methods_supported',[]),'PKCE S256 required')
    challenge=b64(hashlib.sha256(verifier.encode('ascii')).digest())
    return auth+'?'+urllib.parse.urlencode({'response_type':'code','client_id':CLIENT,'redirect_uri':REDIRECT,'resource':RESOURCE,'scope':SCOPE,'state':state,'code_challenge':challenge,'code_challenge_method':'S256'}),token

def callback_code(path,state):
    parsed=urllib.parse.urlsplit(path)
    require(parsed.path=='/callback' and not parsed.fragment and len(parsed.query)<=8192,'callback path')
    q=urllib.parse.parse_qs(parsed.query,strict_parsing=True,max_num_fields=8)
    require(set(q)<= {'code','state','iss'} and len(q.get('code',[]))==1 and len(q.get('state',[]))==1 and secrets.compare_digest(q['state'][0],state),'invalid authorization callback')
    require('iss' not in q or q['iss']==[ISSUER],'callback issuer')
    code=q['code'][0];require(0<len(code)<=4096,'code bounds')
    return code

def login(open_browser=webbrowser.open):
    keys=OIDCKeys(ISSUER);d=keys._fetch(ISSUER+'/.well-known/openid-configuration')
    verifier=b64(secrets.token_bytes(48));state=b64(secrets.token_bytes(32));url,token_endpoint=build_request(d,verifier,state)
    class Callback(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            try:
                require(self.headers.get('Host')=='127.0.0.1:43953','callback host')
                code=callback_code(self.path,state)
                self.server.authorization_code=code
                body=b'Authorization received. You may close this tab.'
                status=200
            except (ValueError,KeyError):
                body=b'Invalid authorization callback.';status=400
            self.send_response(status);self.send_header('Cache-Control','no-store');self.send_header('Content-Type','text/plain');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    with http.server.HTTPServer(('127.0.0.1',43953),Callback) as server:
        server.authorization_code=None;server.timeout=1
        require(open_browser(url),'system browser unavailable')
        deadline=time.monotonic()+180
        while not server.authorization_code and time.monotonic()<deadline:server.handle_request()
        require(server.authorization_code is not None,'login expired')
        code=server.authorization_code
    body=urllib.parse.urlencode({'grant_type':'authorization_code','client_id':CLIENT,'redirect_uri':REDIRECT,'resource':RESOURCE,'code':code,'code_verifier':verifier}).encode('ascii')
    request=urllib.request.Request(token_endpoint,data=body,headers={'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json'})
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(request,timeout=15) as response:
        raw=response.read(65537);require(len(raw)<=65536,'token response bounds')
    result=strict_json(raw)
    token=result.get('access_token')
    require(type(token) is str and 0<len(token)<=8192 and token.count('.')==2 and str(result.get('token_type','')).lower()=='bearer','access token required')
    return token
