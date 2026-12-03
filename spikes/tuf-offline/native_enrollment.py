"""TPM command codec for already provisioned application objects.
No automatic CreatePrimary, hierarchy authorization, EvictControl, NV_DefineSpace or TPM clear.
Caller must establish an explicitly authorized EK policy session; no guessed owner credential.
"""
import struct
import secrets
from contextlib import contextmanager
from windows_native_anchor import header,parse_response,tpm2b
from trust_continuity import require,sha
from ek_certificate import rsa_public

def take2(raw,max_bytes):
    require(len(raw)>=2,'truncated TPM2B')
    n=int.from_bytes(raw[:2],'big')
    require(n<=max_bytes and len(raw)>=n+2,'TPM2B bounds')
    return raw[2:2+n],raw[2+n:]

def read_public(submit,handle,kind):
    require(type(handle) is int and handle>>24 in (0x80,0x81),'object handle')
    raw=parse_response(submit(header(0x8001,0x173,struct.pack('>I',handle))),0x8001)
    public,rest=take2(raw,4096);name,rest=take2(rest,68);qn,rest=take2(rest,68)
    public=tpm2b(public);_,_,derived=rsa_public(public,kind)
    require(not rest and name==derived and len(qn)==34 and qn[:2]==b'\x00\x0b','public identity mismatch')
    return public,name,qn

def password(auth):
    require(type(auth) is bytes and len(auth)<=32,'auth bounds')
    return struct.pack('>IH',0x40000009,0)+b'\x00'+tpm2b(auth)
def session(handle):
    require(type(handle) is int and handle>>24==3,'policy session required')
    return struct.pack('>IH',handle,0)+b'\x00\x00\x00'
def call(submit,code,handles,auth,params,auth_count,*,out_handles=0):
    data=struct.pack('>'+'I'*len(handles),*handles)+struct.pack('>I',len(auth))+auth+params
    raw=parse_response(submit(header(0x8002,code,data)),0x8002)
    require(out_handles in (0,1) and len(raw)>=4+4*out_handles,'response parameters')
    result_handles=tuple(struct.unpack('>'+'I'*out_handles,raw[:4*out_handles])) if out_handles else ()
    raw=raw[4*out_handles:]
    n=int.from_bytes(raw[:4],'big')
    require(n<=len(raw)-4,'parameter bounds')
    response=raw[4:4+n];rest=raw[4+n:]
    for i in range(auth_count):
        nonce,rest=take2(rest,64)
        require(len(rest)>=1 and rest[0] in (0,1),'response session attributes')
        mac,rest=take2(rest[1:],64)
        require(not mac,'unsupported authenticated response')
    require(not rest,'extra session response')
    return (result_handles,response) if out_handles else response

def decode_credential(blob):
    require(type(blob) is bytes and len(blob)<=2048 and blob[:8]==bytes.fromhex('badcc0de00000001'),'tpm2-tools credential version')
    cred,rest=take2(blob[8:],1024);seed,rest=take2(rest,512)
    require(not rest and cred and len(seed)==256,'RSA credential format')
    return tpm2b(cred)+tpm2b(seed)

class NativeEvidence:
    def __init__(self,submit,ek_handle,ak_handle,anchor,ek_hash,ak_hash,ak_auth):
        self.submit=submit;self.ek=ek_handle;self.ak=ak_handle;self.anchor=anchor;self.ak_auth=ak_auth
        ek,ek_name,ek_qn=read_public(submit,ek_handle,'ek');ak,ak_name,ak_qn=read_public(submit,ak_handle,'ak')
        require(sha(ek)==ek_hash and sha(ak)==ak_hash,'unapproved public key')
        require(ek_qn==b'\x00\x0b'+sha(bytes.fromhex('4000000b')+ek_name) and ak_qn==b'\x00\x0b'+sha(ek_qn+ak_name),'unapproved key ancestry')
        self.ek_public=ek;self.ak_public=ak;self.ak_qname=ak_qn
    def activate(self,blob,policy_session):
        response=call(self.submit,0x147,[self.ak,self.ek],password(self.ak_auth)+session(policy_session),decode_credential(blob),2)
        secret,rest=take2(response,32)
        require(len(secret)==32 and not rest,'activation response')
        return secret
    def certify(self,nonce):
        require(type(nonce) is bytes and len(nonce)==32,'challenge bounds')
        self.anchor.check_index()
        index=self.anchor.index
        response=call(self.submit,0x184,[self.ak,index,index],password(self.ak_auth)+password(self.anchor.credential),tpm2b(nonce)+bytes.fromhex('0014000b')+struct.pack('>HH',32,0),2)
        raw,rest=take2(response,1024)
        require(rest[:4]==bytes.fromhex('0014000b'),'signature scheme')
        sig,rest=take2(rest[4:],256)
        require(not rest and len(sig)==256,'RSA signature bounds')
        from nv_attestation import parse_nv_attest
        proof=parse_nv_attest(raw)
        require(proof['nonce']==nonce and proof['index']==self.anchor.name and proof['signer']==self.ak_qname,'unexpected TPM evidence')
        return raw,sig

@contextmanager
def endorsement_policy_session(submit,*,endorsement_auth):
    """Explicit authorization from approved provisioner; never infer, retrieve or retry a secret.
    Owns only the session created by this call. No changes to hierarchy or OS settings.
    """
    require(type(endorsement_auth) is bytes and len(endorsement_auth)<=32,'explicit endorsement authorization')
    nonce=secrets.token_bytes(32)
    start=struct.pack('>II',0x40000007,0x40000007)+tpm2b(nonce)+tpm2b(b'')+b'\x01'+bytes.fromhex('0010000b')
    response=parse_response(submit(header(0x8001,0x176,start)),0x8001)
    require(len(response)>=4,'session response')
    handle=int.from_bytes(response[:4],'big')
    require(handle>>24==3,'unexpected policy handle')
    try:
        tpm_nonce,rest=take2(response[4:],64)
        require(len(tpm_nonce)==32 and not rest,'policy nonce bounds')
        call(submit,0x151,[0x4000000b,handle],password(endorsement_auth),tpm2b(b'')*3+struct.pack('>i',0),1)
        yield handle
    finally:
        # ActivateCredential can consume its policy session. Never replay the activation.
        try:submit(header(0x8001,0x165,struct.pack('>I',handle)))
        except (OSError,ValueError):pass
