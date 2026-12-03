"""Bounded OIDC discovery/JWKS adapter for Trigenys Auth EdDSA access tokens.
Issuer and resource are trusted config; no token-directed URLs, redirects, or stale-key fallback.
"""
import json
import ssl
import time
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path
from authority_transport import strict_json,unurl,require,TokenGate,verify_ed25519
from tempfile import TemporaryDirectory
from base64 import b64encode

def origin(url):
    p=urlsplit(url)
    require(p.scheme=='https' and p.hostname and p.username is None and p.password is None and not p.fragment and not p.query,'HTTPS issuer required')
    return (p.scheme,p.hostname,p.port or 443)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('OIDC redirect denied')

class OIDCKeys:
    def __init__(self,issuer,*,context=None,fetch=None,clock=time.monotonic):
        require(type(issuer) is str and not issuer.endswith('/'),'canonical issuer required')
        self.issuer=issuer;self.origin=origin(issuer)
        self.clock=clock;self.keys={};self.expires=0;self.last_refresh=-float('inf')
        self.fetch=fetch or self._fetch
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=context or ssl.create_default_context()))
    def _fetch(self,url):
        require(origin(url)==self.origin,'cross-origin OIDC endpoint')
        r=urllib.request.Request(url,headers={'Accept':'application/json'})
        with self.opener.open(r,timeout=5) as response:
            require(response.status==200,'OIDC HTTP status')
            data=response.read(65537);require(len(data)<=65536,'OIDC response bounds')
            return strict_json(data)
    def refresh(self):
        now=self.clock()
        require(now-self.last_refresh>=2,'OIDC refresh rate')
        self.last_refresh=now
        self.keys={};self.expires=0 # fail closed if discovery/refresh fails
        d=self.fetch(self.issuer+'/.well-known/openid-configuration')
        require(type(d) is dict and d.get('issuer')==self.issuer and type(d.get('jwks_uri')) is str,'issuer discovery mismatch')
        uri=d['jwks_uri'];require(origin(uri)==self.origin,'JWKS origin mismatch')
        doc=self.fetch(uri);keys=doc.get('keys')
        require(type(keys) is list and 1<=len(keys)<=16,'JWKS size')
        result={}
        seen=set()
        for k in keys:
            require(type(k) is dict and type(k.get('kid')) is str and 0<len(k['kid'])<=128 and k['kid'] not in seen,'ambiguous key identifier')
            seen.add(k['kid'])
            if k.get('kty')!='OKP' or k.get('crv')!='Ed25519' or k.get('alg','EdDSA')!='EdDSA' or k.get('use','sig')!='sig':continue
            require('d' not in k,'private key material in JWKS')
            x=unurl(k.get('x'),64);require(len(x)==32,'Ed25519 key length')
            # RFC 8410 SubjectPublicKeyInfo for Ed25519 public key.
            der=bytes.fromhex('302a300506032b6570032100')+x
            result[k['kid']]=b'-----BEGIN PUBLIC KEY-----\n'+b64encode(der)+b'\n-----END PUBLIC KEY-----\n'
        require(result,'no accepted issuer key')
        self.keys=result;self.expires=now+60
    def resolve(self,kid):
        require(type(kid) is str and 0<len(kid)<=128,'kid bounds')
        if self.clock()>=self.expires or kid not in self.keys:self.refresh()
        require(kid in self.keys and self.clock()<self.expires,'issuer key unavailable')
        return self.keys[kid]

class DiscoveredTokenGate(TokenGate):
    def __init__(self,keys,audience,assignments):
        self.key_source=keys
        self.issuer=keys.issuer;self.audience=audience;self.assignments=assignments
    def authorize(self,token,identity):
        require(type(token) is str and len(token)<=8192,'token bounds')
        pieces=token.split('.');require(len(pieces)==3,'compact token required')
        head=strict_json(unurl(pieces[0],512))
        require(type(head) is dict and set(head)=={'alg','typ','kid'} and head['alg']=='EdDSA' and head['typ']=='at+jwt','token algorithm/type')
        pem=self.key_source.resolve(head['kid'])
        with TemporaryDirectory(prefix='vl-jwks-') as d:
            pub=Path(d)/'issuer.pem';pub.write_bytes(pem)
            return TokenGate(pub,self.issuer,self.audience,head['kid'],self.assignments).authorize(token,identity)
