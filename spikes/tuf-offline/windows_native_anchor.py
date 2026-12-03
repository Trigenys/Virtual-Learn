"""Narrow experimental TPM 2.0 NV adapter through Windows TBS.
Only an explicitly pre-provisioned application index; no define/clear/undefine or policy changes.
Password session candidate; final transport/session protection and service ACL need qualification.
"""
import ctypes
import struct
import sys
from trust_continuity import sha,require

def header(tag,code,payload):return struct.pack('>HII',tag,10+len(payload),code)+payload
def tpm2b(raw):return struct.pack('>H',len(raw))+raw

def parse_response(raw,tag):
    require(type(raw) is bytes and 10<=len(raw)<=4096,'TPM response bounds')
    actual,size,rc=struct.unpack('>HII',raw[:10])
    require(size==len(raw),'TPM response length')
    if rc:raise ValueError('TPM command rejected: 0x%08x'%rc)
    require(actual==tag,'TPM response tag')
    return raw[10:]

class WindowsTBS:
    def __init__(self):
        require(sys.platform=='win32','Windows TBS only')
        self.dll=ctypes.WinDLL('tbs.dll');self.handle=ctypes.c_void_p()
        self.dll.Tbsi_Context_Create.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p)]
        self.dll.Tbsi_Context_Create.restype=ctypes.c_uint32
        self.dll.Tbsip_Context_Close.argtypes=[ctypes.c_void_p]
        self.dll.Tbsip_Context_Close.restype=ctypes.c_uint32
        self.dll.Tbsip_Submit_Command.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint32)]
        self.dll.Tbsip_Submit_Command.restype=ctypes.c_uint32
        # version=2, includeTpm20 bit 2; requestRaw remains unset.
        params=(ctypes.c_uint32*2)(2,4)
        rc=self.dll.Tbsi_Context_Create(ctypes.byref(params),ctypes.byref(self.handle))
        if rc:raise OSError('TBS context unavailable: 0x%08x'%rc)
    def __enter__(self):return self
    def __exit__(self,*args):
        if self.handle:
            self.dll.Tbsip_Context_Close(self.handle);self.handle=ctypes.c_void_p()
    def submit(self,request):
        require(bool(self.handle) and type(request) is bytes and 10<=len(request)<=4096,'TBS command bounds')
        src=ctypes.create_string_buffer(request,len(request));dst=ctypes.create_string_buffer(4096);n=ctypes.c_uint32(len(dst))
        rc=self.dll.Tbsip_Submit_Command(self.handle,0,200,src,len(request),dst,ctypes.byref(n))
        if rc:raise OSError('TBS submission refused: 0x%08x'%rc)
        require(10<=n.value<=len(dst),'TBS response bounds')
        return dst.raw[:n.value]

class NVAnchor:
    def __init__(self,submit,index,name,credential,*,allow_bootstrap=False):
        require(type(index) is int and 0x01500000<=index<=0x0150ffff,'application NV index range')
        require(type(name) is bytes and len(name)==34 and name[:2]==b'\x00\x0b','approved index name')
        require(type(credential) is bytes and 16<=len(credential)<=32,'index credential bounds')
        require(type(allow_bootstrap) is bool,'explicit bootstrap mode')
        self.submit=submit;self.index=index;self.name=name;self.credential=credential;self.allow_bootstrap=allow_bootstrap
    @classmethod
    def from_dpapi(cls,submit,index,name,sealed,context,*,allow_bootstrap=False):
        from windows_credentials import unseal
        return cls(submit,index,name,unseal(sealed,context+b'\x00'+struct.pack('>I',index)+name),allow_bootstrap=allow_bootstrap)
    def check_index(self):
        body=parse_response(self.submit(header(0x8001,0x169,struct.pack('>I',self.index))),0x8001)
        require(len(body)>=4,'NV public bounds')
        n=int.from_bytes(body[:2],'big');public=body[2:2+n]
        name=body[2+n:]
        require(len(public)==14 and name==tpm2b(b'\x00\x0b'+sha(public)),'NV public name mismatch')
        idx,alg,attrs,policy,size=struct.unpack('>IHIHH',public)
        require(idx==self.index and alg==0x000b and attrs in (0x00040044,0x20040044) and policy==0 and size==32,'NV index policy mismatch')
        written=attrs==0x20040044
        final=struct.pack('>IHIHH',idx,alg,0x20040044,policy,size)
        require(b'\x00\x0b'+sha(final)==self.name,'unapproved final index name')
        require(written or self.allow_bootstrap,'unwritten NV requires explicit bootstrap approval')
        return written
    def _session(self,code,params):
        written=self.check_index()
        require(written or (self.allow_bootstrap and code==0x136),'unwritten index not authorized')
        auth=struct.pack('>IH',0x40000009,0)+b'\x00'+tpm2b(self.credential)
        body=struct.pack('>III',self.index,self.index,len(auth))+auth+params
        response=parse_response(self.submit(header(0x8002,code,body)),0x8002)
        require(len(response)>=9,'TPM session response bounds')
        n=int.from_bytes(response[:4],'big');require(n<=len(response)-9,'TPM parameter bounds')
        auth=response[4+n:]
        require(len(auth)==5 and auth[:2]==b'\x00\x00' and auth[2] in (0,1) and auth[3:]==b'\x00\x00','unexpected password session response')
        return response[4:4+n]
    def read(self):
        if not self.check_index():return bytes(32) # exact approved unwritten template; no NV mutation
        data=self._session(0x14e,struct.pack('>HH',32,0))
        require(len(data)==34 and data[:2]==b'\x00\x20','NV read length')
        return data[2:]
    def extend(self,digest):
        require(type(digest) is bytes and len(digest)==32,'NV extend digest')
        require(self._session(0x136,tpm2b(digest))==b'','NV extend response')
        require(self.check_index(),'first extend did not mark index written')
        self.allow_bootstrap=False
