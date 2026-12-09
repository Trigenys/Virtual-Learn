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
    def __init__(self,node,module,journal,inject=lambda phase:None,*,time_window=None,require_signed_time=False):
        self.journal=journal
        self.cache=journal.file.absolute() # existing TrustedPacks resource guard
        self.command=[str(Path(node).absolute()),str(Path(__file__).with_name('continuity_candidate.cjs')),str(Path(module).absolute())]
        self.inject=inject
        self.time_window=time_window # Explicit lab mode, no implicit downgrade on a failed proof.
        self.require_signed_time=require_signed_time
        self._authorized_bundle=None
        if require_signed_time:self._check_time_window()
    def _check_time_window(self):
        from authority_transport import TimeWindow
        identity=tuple(self.journal.ids[k] for k in ('device','repository','epoch'))
        require(isinstance(self.time_window,TimeWindow) and self.time_window.identity==identity,'signed time proof for exact device required')
        self.time_window.latest()

    def assert_fresh(self):
        # Called again immediately before the SQL transaction commits; expiry
        # rolls back pack changes, never rolls back the monotonic trust journal.
        if self.require_signed_time or self.time_window is not None:
            require(self._authorized_bundle is not None,'no authorized snapshot')
            self._check_time_window()
            require(self.journal.accepted()==self._authorized_bundle,'anchored snapshot changed during operation')
            from authority_transport import check_expirations
            check_expirations(self._authorized_bundle,self.time_window.latest())

    def authorize(self,metadata,raws,*,artifact=None):
        self._authorized_bundle=None
        require(type(metadata) is dict and len(metadata)<=64 and 1<=len(raws)<=257,'batch bounds')
        require(all(type(b) is bytes and 0<len(b)<=LIMIT for b in [*metadata.values(),*raws]) and sum(map(len,[*metadata.values(),*raws]))<=BUDGET,'batch size')
        expected=sorted(digest(b) for b in raws)
        require(len(set(expected))==len(expected),'duplicate manifest')
        enc=lambda b:base64.b64encode(b).decode('ascii')
        def final_check(bundle):
            if self.require_signed_time or self.time_window is not None:
                self._check_time_window()
                from authority_transport import check_expirations
                check_expirations(bundle,self.time_window.latest())
            self._authorized_bundle=bundle
        def verify(active):
            request={'active':{k:enc(v) for k,v in active.items()},'metadata':{k:enc(v) for k,v in metadata.items()},'manifests':[enc(b) for b in raws]}
            if artifact is not None: request['artifact']=artifact
            request=json.dumps(request).encode()
            result=subprocess.run(self.command,input=request,capture_output=True,timeout=30,check=True)
            require(len(result.stdout)<=1500000,'candidate response bounds')
            reply=json.loads(result.stdout)
            require(type(reply) is dict and set(reply)=={'metadata','verified'} and type(reply['metadata']) is dict and set(reply['metadata'])==set(ROLES),'invalid candidate response')
            bundle={k:base64.b64decode(v,validate=True) for k,v in reply['metadata'].items()}
            encode_bundle(bundle)
            require(reply['verified'] is None or reply['verified']==expected,'incomplete target authorization')
            final_check(bundle)
            return bundle,reply['verified']
        try:
            if self.require_signed_time or self.time_window is not None:self._check_time_window()
            clock=self.time_window.latest() if self.time_window is not None else time.time_ns()//1_000_000
            result=self.journal.authorize_transition(verify,clock,self.inject,final_check)
        except Exception as e:
            raise StorageError('anchored TUF verification failed') from e
        require(result==expected,'target rejected by anchored TUF snapshot')
        return frozenset(expected)
