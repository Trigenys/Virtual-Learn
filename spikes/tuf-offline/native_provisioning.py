"""Explicit application-only TPM provisioner.
No auto-provision CLI, ownerAuth retrieval, password guessing, persistent handle replacement,
undefine/clear, Windows policy changes or BitLocker operations. Raw password sessions are
a pilot candidate, not hardened production transport. Caller controls authorization custody.
"""
import struct
from contextlib import contextmanager
from dataclasses import dataclass,field
from pathlib import Path
from windows_native_anchor import NVAnchor,header,parse_response,tpm2b
from native_enrollment import take2,password,session,call,read_public,endorsement_policy_session
from native_preflight import inventory
from trust_continuity import require,sha
from ek_certificate import rsa_public,validate_certificate
from nv_attestation import nv_name

ENDORSEMENT=0x4000000b
OWNER=0x40000001
EK_POLICY=bytes.fromhex('837197674484b3f81a90cc8d46a5d724fd52d76e06520b64f2a1da1b331469aa')
EK_TEMPLATE=tpm2b(struct.pack('>HHI',1,0x000b,0x000300b2)+tpm2b(EK_POLICY)+struct.pack('>HHHHHI',6,128,0x43,0x10,2048,0)+tpm2b(bytes(256)))
AK_TEMPLATE=tpm2b(struct.pack('>HHI',1,0x000b,0x00050072)+tpm2b(b'')+struct.pack('>HHHHI',0x10,0x14,0x000b,2048,0)+tpm2b(b''))

def authorization(value):
    require(type(value) is bytes and len(value)<=32,'explicit authorized hierarchy credential required')
    return value

def key_auth(value):
    require(type(value) is bytes and len(value)==32,'dedicated application credential must be 32 bytes')
    return value

def creation_params(auth,template):
    return tpm2b(tpm2b(auth)+tpm2b(b''))+template+tpm2b(b'')+bytes(4)

def creation_tail(raw):
    _,raw=take2(raw,2048);_,raw=take2(raw,64)
    require(len(raw)>=6 and raw[:2]==bytes.fromhex('8021'),'creation ticket')
    _,raw=take2(raw[6:],64)
    return raw

def flush(submit,handle):
    require(type(handle) is int and handle>>24==0x80,'only own transient object may be flushed')
    require(parse_response(submit(header(0x8001,0x165,struct.pack('>I',handle))),0x8001)==b'','flush response')

@contextmanager
def open_ek(submit,*,endorsement_auth):
    handles,raw=call(submit,0x131,[ENDORSEMENT],password(authorization(endorsement_auth)),creation_params(b'',EK_TEMPLATE),1,out_handles=1)
    handle=handles[0];require(handle>>24==0x80,'transient EK handle required')
    try:
        public,rest=take2(raw,4096);name,rest=take2(creation_tail(rest),68)
        public=tpm2b(public);_,_,derived=rsa_public(public,'ek')
        require(not rest and name==derived,'EK creation name mismatch')
        actual,read_name,qn=read_public(submit,handle,'ek')
        require(actual==public and read_name==name and qn==b'\x00\x0b'+sha(struct.pack('>I',ENDORSEMENT)+name),'EK ancestry mismatch')
        yield handle,public,qn
    finally:flush(submit,handle)

@dataclass(frozen=True)
class KeyBlobs:
    ek_public:bytes=field(repr=False)
    ak_public:bytes=field(repr=False)
    ak_private:bytes=field(repr=False)

@contextmanager
def load_ak(submit,ek_handle,ek_qn,blobs,*,endorsement_auth):
    private,rest=take2(blobs.ak_private,2048)
    require(private and not rest,'wrapped private blob bounds')
    with endorsement_policy_session(submit,endorsement_auth=authorization(endorsement_auth)) as policy:
        handles,raw=call(submit,0x157,[ek_handle],session(policy),blobs.ak_private+blobs.ak_public,1,out_handles=1)
    handle=handles[0];require(handle>>24==0x80,'transient AK handle required')
    try:
        name,rest=take2(raw,68)
        actual,read_name,qn=read_public(submit,handle,'ak')
        require(not rest and actual==blobs.ak_public and read_name==name and qn==b'\x00\x0b'+sha(ek_qn+name),'loaded AK identity mismatch')
        yield handle
    finally:flush(submit,handle)

def create_application_keys(submit,*,endorsement_auth,ak_auth,leaf,intermediates,approved_roots,approved_roots_sha256):
    """Create only transient EK and wrapped application AK; validate manufacturer before AK creation.
    Manufacturer pin obtained independently, not from the device. Caller durably stores wrapped blobs and DPAPI-sealed application credential before any NV definition.
    """
    ak_auth=key_auth(ak_auth)
    require(isinstance(approved_roots,Path) and approved_roots.is_file() and not approved_roots.is_symlink() and approved_roots.stat().st_size<=65536,'approved roots required')
    require(type(approved_roots_sha256) is bytes and len(approved_roots_sha256)==32 and sha(approved_roots.read_bytes())==approved_roots_sha256,'manufacturer roots pin mismatch')
    with open_ek(submit,endorsement_auth=endorsement_auth) as (ek,ek_public,qn):
        spki,_,_=rsa_public(ek_public,'ek')
        validate_certificate(leaf,intermediates,approved_roots,spki)
        with endorsement_policy_session(submit,endorsement_auth=endorsement_auth) as policy:
            response=call(submit,0x153,[ek],session(policy),creation_params(ak_auth,AK_TEMPLATE),1)
        private,rest=take2(response,2048);public,rest=take2(rest,4096)
        require(private and not creation_tail(rest),'AK creation response')
        public=tpm2b(public);rsa_public(public,'ak')
        blobs=KeyBlobs(ek_public,public,tpm2b(private))
        with load_ak(submit,ek,qn,blobs,endorsement_auth=endorsement_auth):pass
        return blobs

@contextmanager
def open_application_keys(submit,blobs,*,endorsement_auth):
    """Reload exact wrapped AK after reboot; no persistent handles installed or replaced."""
    with open_ek(submit,endorsement_auth=endorsement_auth) as (ek,public,qn):
        require(public==blobs.ek_public,'EK changed; explicit recovery required')
        with load_ak(submit,ek,qn,blobs,endorsement_auth=endorsement_auth) as ak:
            yield ek,ak

def define_application_index(submit,index,*,expected_name,owner_auth,nv_auth,approval_confirmed):
    """One explicitly authorized definition of a free exact application index.
    Caller MUST have durably sealed the application credential and wrapped key blobs first.
    Ambiguous response is an incident: never undefine/retry automatically.
    """
    require(approval_confirmed is True,'explicit provisioning approval required')
    owner_auth=authorization(owner_auth);nv_auth=key_auth(nv_auth)
    require(type(index) is int and 0x01500000<=index<=0x0150ffff and expected_name==nv_name(index,0x20040044),'exact approved NV index required')
    report=inventory(submit,index)
    require(all(report['commandsImplemented'].values()) and not report['indexOccupied'],'required command missing or index occupied')
    public=struct.pack('>IHIHH',index,0x000b,0x00040044,0,32)
    response=call(submit,0x12a,[OWNER],password(owner_auth),tpm2b(nv_auth)+tpm2b(public),1)
    require(not response,'NV define response')
    anchor=NVAnchor(submit,index,expected_name,nv_auth,allow_bootstrap=True)
    require(anchor.check_index() is False,'new NV index is not unwritten')
    return anchor
