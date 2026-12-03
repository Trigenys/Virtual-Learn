"""Provisioner-side construction of a pinned pilot approval.
No TPM writes, grants, deployment, or certificate-store changes.
Expected root fingerprints must come from independent trusted sources.
"""
import argparse
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from authority_transport import SnapshotValidator
from ek_certificate import validate_evidence
from enrollment_policy import bounded
from trust_continuity import require,sha,canonical,decode_bundle,identifier

def build(destination,identity,index,ek,ak,leaf,roots,intermediates,packed,root_pin,manufacturer_pin,validator):
    require(len(identity)==3 and all(map(identifier,identity)),'exact device identity')
    require(type(index) is int and 0x01500000<=index<=0x0150ffff,'application NV range')
    for pin in (root_pin,manufacturer_pin):require(type(pin) is str and re.fullmatch(r'[0-9a-f]{64}',pin),'approved SHA256 required')
    bundle=decode_bundle(packed)
    require(sha(bundle['root']).hex()==root_pin,'TUF root does not match independently approved pin')
    require(sha(roots).hex()==manufacturer_pin,'manufacturer root bundle does not match independently approved pin')
    require(not destination.exists() and not destination.is_symlink(),'approval already exists; refuse overwrite')
    with tempfile.TemporaryDirectory(prefix='vl-approve-') as temp:
        root_file=Path(temp)/'roots.pem';root_file.write_bytes(roots)
        validate_evidence(ek,ak,leaf,intermediates,root_file)
    validator.verify_bootstrap(packed)
    cfg={'schema':1,'identity':list(identity),'ekSha256':sha(ek).hex(),'akSha256':sha(ak).hex(),'leafSha256':sha(leaf).hex(),'rootsSha256':sha(roots).hex(),'intermediatesSha256':sha(intermediates).hex(),'bootstrapSha256':sha(packed).hex(),'index':index,'attributes':0x20040044}
    # Create only a fresh private directory. Never replace a deployed approval.
    destination.mkdir(mode=0o700)
    for name,raw in [('roots.pem',roots),('intermediates.pem',intermediates),('bootstrap.json',packed),('approval.json',canonical(cfg))]:
        with (destination/name).open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        (destination/name).chmod(0o600)
    return cfg

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    for x in ('destination','ek','ak','leaf','roots','intermediates','bootstrap','tuf-module'):p.add_argument('--'+x,type=Path,required=True)
    for x in ('device','repository','epoch','root-pin','manufacturer-pin'):p.add_argument('--'+x,required=True)
    p.add_argument('--index',type=lambda x:int(x,0),required=True);p.add_argument('--node',default='node')
    a=p.parse_args()
    require(a.tuf_module.is_absolute(),'absolute qualified TUF module required')
    build(a.destination,(a.device,a.repository,a.epoch),a.index,bounded(a.ek,4096),bounded(a.ak,4096),bounded(a.leaf,16384),bounded(a.roots,65536),bounded(a.intermediates,65536),bounded(a.bootstrap,1500000),a.root_pin,a.manufacturer_pin,SnapshotValidator(a.node,a.tuf_module))
    print('ST06_APPROVAL_PREPARED_NOT_DEPLOYED')
if __name__=='__main__':main()
