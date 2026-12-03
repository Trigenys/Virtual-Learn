"""Explicit single-device pilot approval. Files are provisioner-controlled, not supplied by the client.
No enrollment is enabled by default. Roots and exact bootstrap metadata pinned independently.
"""
import hashlib
import stat
from pathlib import Path
from authority_transport import decode,strict_json,encode
from trust_continuity import require,identifier,decode_bundle,sha,canonical

def bounded(path,limit):
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size<=limit,'approved file bounds')
    return path.read_bytes()
def check_hash(raw,wanted):
    require(type(wanted) is str and sha(raw).hex()==wanted,'approval digest mismatch')

class EnrollmentPolicy:
    def __init__(self,directory):
        self.directory=Path(directory)
    def approved(self,identity):
        d=self.directory
        cfg=strict_json(bounded(d/'approval.json',8192))
        require(type(cfg) is dict and set(cfg)=={'schema','identity','ekSha256','akSha256','leafSha256','rootsSha256','intermediatesSha256','bootstrapSha256','index','attributes'} and type(cfg['schema']) is int and cfg['schema']==1,'approval schema')
        require(type(cfg['identity']) is list and tuple(cfg['identity'])==identity and len(identity)==3 and all(map(identifier,identity)),'device not approved')
        require(type(cfg['index']) is int and 0x01500000<=cfg['index']<=0x0150ffff and cfg['attributes']==0x20040044,'approved application NV template required')
        roots=d/'roots.pem';intermediates=bounded(d/'intermediates.pem',65536)
        check_hash(bounded(roots,65536),cfg['rootsSha256'])
        check_hash(intermediates,cfg['intermediatesSha256'])
        packed=bounded(d/'bootstrap.json',1500000);check_hash(packed,cfg['bootstrapSha256'])
        return cfg,roots,intermediates,decode_bundle(packed)
    def begin(self,authority,identity,data):
        cfg,roots,intermediates,bundle=self.approved(identity)
        require(set(data)=={'identity','ek','ak','leaf','receipt','digest'},'enrollment begin schema')
        ek=decode(data['ek'],4096);ak=decode(data['ak'],4096);leaf=decode(data['leaf'],16384)
        for raw,key in ((ek,'ekSha256'),(ak,'akSha256'),(leaf,'leafSha256')):check_hash(raw,cfg[key])
        ids=dict(zip(('device','repository','epoch'),identity),policy='st06-lab-v1')
        digest=bytes.fromhex(data['digest']);require(len(digest)==32,'anchor digest')
        nonce,blob=authority.begin_certified(ids,ek,ak,leaf,intermediates,roots,cfg['index'],decode(data['receipt'],4096),digest,cfg['attributes'],bootstrap=bundle,approval=sha(canonical(cfg)))
        return {'nonce':nonce.hex(),'credential':encode(blob)}
    def complete(self,authority,identity,data):
        cfg,_,_,_=self.approved(identity) # revocation or modification stops a pending attempt
        require(set(data)=={'identity','nonce','secret','attest','signature'},'enrollment complete schema')
        result=authority.complete(identity,bytes.fromhex(data['nonce']),decode(data['secret'],32),decode(data['attest'],1024),decode(data['signature'],256),approval=sha(canonical(cfg)))
        require(result is not None,'signed initial checkpoint required')
        return {'body':encode(result[0]),'signature':encode(result[1])}
