"""Opt-in TrustSession candidate for existing TrustedPacks, no implicit migration or fallback."""
import base64
import json
import subprocess
import time
from pathlib import Path
from local_cas import StorageError
from trusted_pack_session import LIMIT,BUDGET,digest,require
from trust_continuity import ROLES,encode_bundle

class ContinuityTrustSession:
    def __init__(self,node,module,journal,inject=lambda phase:None):
        self.journal=journal
        self.cache=journal.file.absolute() # existing TrustedPacks resource guard
        self.command=[str(Path(node).absolute()),str(Path(__file__).with_name('continuity_candidate.cjs')),str(Path(module).absolute())]
        self.inject=inject
    def authorize(self,metadata,raws):
        require(type(metadata) is dict and len(metadata)<=64 and 1<=len(raws)<=257,'batch bounds')
        require(all(type(b) is bytes and 0<len(b)<=LIMIT for b in [*metadata.values(),*raws]) and sum(map(len,[*metadata.values(),*raws]))<=BUDGET,'batch size')
        expected=sorted(digest(b) for b in raws)
        require(len(set(expected))==len(expected),'duplicate manifest')
        enc=lambda b:base64.b64encode(b).decode('ascii')
        def verify(active):
            request=json.dumps({'active':{k:enc(v) for k,v in active.items()},'metadata':{k:enc(v) for k,v in metadata.items()},'manifests':[enc(b) for b in raws]}).encode()
            result=subprocess.run(self.command,input=request,capture_output=True,timeout=30,check=True)
            require(len(result.stdout)<=1500000,'candidate response bounds')
            reply=json.loads(result.stdout)
            require(type(reply) is dict and set(reply)=={'metadata','verified'} and type(reply['metadata']) is dict and set(reply['metadata'])==set(ROLES),'invalid candidate response')
            bundle={k:base64.b64decode(v,validate=True) for k,v in reply['metadata'].items()}
            encode_bundle(bundle)
            require(reply['verified'] is None or reply['verified']==expected,'incomplete target authorization')
            return bundle,reply['verified']
        try:
            result=self.journal.authorize_transition(verify,time.time_ns()//1_000_000,self.inject)
        except Exception as e:
            raise StorageError('anchored TUF verification failed') from e
        require(result==expected,'target rejected by anchored TUF snapshot')
        return frozenset(expected)
