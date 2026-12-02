"""Windows-only, user-scoped DPAPI storage for a pilot provisioner.
The service account's private directory is an external ACL boundary. No owner/endorsement
authorization stored, no automatic reset, no plaintext fallback, no system-wide DPAPI flag.
"""
import base64
import os
import stat
from dataclasses import dataclass,field
from pathlib import Path
from authority_transport import strict_json,decode,encode
from trust_continuity import canonical,require,identifier,sha
from native_provisioning import KeyBlobs,create_application_keys,define_application_index,open_application_keys
from native_enrollment import take2
from nv_attestation import nv_name
from ek_certificate import rsa_public,validate_evidence
from windows_credentials import transform

@dataclass(frozen=True)
class PilotState:
    identity:tuple
    index:int
    blobs:KeyBlobs=field(repr=False)
    ak_auth:bytes=field(repr=False)
    nv_auth:bytes=field(repr=False)
    leaf_hash:bytes=field(repr=False)

def scope(identity,index):
    require(type(identity) is tuple and len(identity)==3 and all(map(identifier,identity)),'exact pilot tuple')
    require(type(index) is int and 0x01500000<=index<=0x0150ffff,'approved NV range')
    return canonical({'type':'vl-pilot-state-v1','identity':list(identity),'index':index})

def serialize(state):
    scope(state.identity,state.index)
    require(type(state.ak_auth) is bytes and len(state.ak_auth)==32 and type(state.nv_auth) is bytes and len(state.nv_auth)==32 and state.ak_auth!=state.nv_auth,'distinct application credentials required')
    require(type(state.leaf_hash) is bytes and len(state.leaf_hash)==32,'EK certificate pin')
    rsa_public(state.blobs.ek_public,'ek');rsa_public(state.blobs.ak_public,'ak')
    private,rest=take2(state.blobs.ak_private,2048);require(private and not rest,'wrapped AK blob')
    return canonical({'schema':1,'identity':list(state.identity),'index':state.index,'ek':encode(state.blobs.ek_public),'ak':encode(state.blobs.ak_public),'wrappedAk':encode(state.blobs.ak_private),'akAuth':encode(state.ak_auth),'nvAuth':encode(state.nv_auth),'leafHash':state.leaf_hash.hex()})

def save(path,state):
    path=Path(path);ctx=scope(state.identity,state.index)
    require(path.is_absolute() and path.parent.is_dir() and not path.parent.is_symlink(),'private absolute service directory required')
    require(not path.exists() and not path.is_symlink(),'existing state; explicit recovery required')
    blob=transform(serialize(state),ctx,True)
    # An interrupted initial write leaves a non-valid record and cannot be silently reset.
    # No TPM persistent mutation is allowed until this record has been durably written and read back.
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_BINARY',0),0o600)
    with os.fdopen(fd,'wb') as out:out.write(blob);out.flush();os.fsync(out.fileno())
    require(load(path,state.identity,state.index)==state,'DPAPI state readback mismatch')

def load(path,identity,index):
    path=Path(path);ctx=scope(identity,index)
    st=path.lstat()
    require(path.is_absolute() and stat.S_ISREG(st.st_mode) and 0<st.st_size<=16384 and not path.parent.is_symlink(),'private state bounds')
    raw=transform(path.read_bytes(),ctx,False);r=strict_json(raw)
    require(type(r) is dict and set(r)=={'schema','identity','index','ek','ak','wrappedAk','akAuth','nvAuth','leafHash'} and type(r['schema']) is int and r['schema']==1 and r['identity']==list(identity) and r['index']==index,'state scope')
    state=PilotState(identity,index,KeyBlobs(decode(r['ek'],4096),decode(r['ak'],4096),decode(r['wrappedAk'],2050)),decode(r['akAuth'],32),decode(r['nvAuth'],32),bytes.fromhex(r['leafHash']))
    require(serialize(state)==raw,'canonical protected record required')
    return state

def prepare(path,identity,index,submit,*,endorsement_auth,leaf,intermediates,approved_roots,approved_roots_sha256):
    """Transient keys only; persist wrapped AK and credentials before any NV write.
    Returns public evidence only for independent approval, never hierarchy/application secrets.
    """
    scope(identity,index)
    require(not Path(path).exists() and not Path(path).is_symlink(),'existing state; explicit recovery required')
    ak_auth=os.urandom(32);nv_auth=os.urandom(32)
    blobs=create_application_keys(submit,endorsement_auth=endorsement_auth,ak_auth=ak_auth,leaf=leaf,intermediates=intermediates,approved_roots=approved_roots,approved_roots_sha256=approved_roots_sha256)
    save(path,PilotState(identity,index,blobs,ak_auth,nv_auth,sha(leaf)))
    return {'identity':list(identity),'index':index,'ek':blobs.ek_public,'ak':blobs.ak_public,'leafSha256':sha(leaf).hex()}

def define_from_state(path,identity,index,submit,*,owner_auth,endorsement_auth,leaf,approval,validator,approval_confirmed):
    """The approval directory is independently authenticated by the operator.
    The exact approved public evidence and fresh TUF bootstrap must match the durable local state.
    A pre-existing or ambiguously created index is never reset or reused automatically.
    """
    require(approval_confirmed is True,'explicit provisioning approval required')
    state=load(path,identity,index)
    cfg,roots,intermediates,bundle=approval.approved(identity)
    require(cfg['index']==index and cfg['ekSha256']==sha(state.blobs.ek_public).hex() and cfg['akSha256']==sha(state.blobs.ak_public).hex() and cfg['leafSha256']==state.leaf_hash.hex() and sha(leaf)==state.leaf_hash,'approved evidence mismatch')
    validate_evidence(state.blobs.ek_public,state.blobs.ak_public,leaf,intermediates,roots)
    from trust_continuity import encode_bundle
    validator.verify_bootstrap(encode_bundle(bundle)[0])
    # Recreate the certified EK and reload the approved wrapped AK on this same TPM.
    # A copied local record or replaced motherboard must fail before NV definition.
    with open_application_keys(submit,state.blobs,endorsement_auth=endorsement_auth):
        return define_application_index(submit,index,expected_name=nv_name(index,0x20040044),owner_auth=owner_auth,nv_auth=state.nv_auth,approval_confirmed=True)
