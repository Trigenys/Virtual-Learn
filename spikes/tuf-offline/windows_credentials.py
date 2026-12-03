"""User-scoped DPAPI wrapper for a dedicated Windows service identity.
No machine-wide decryption, plaintext fallback or file-permission claims.
"""
import ctypes
import sys
from ctypes import wintypes
from trust_continuity import require,sha

class Blob(ctypes.Structure):
    _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]

def transform(data,context,protect):
    require(sys.platform=='win32','DPAPI Windows only')
    require(type(data) is bytes and 0<len(data)<=16384 and type(context) is bytes and 0<len(context)<=1024,'DPAPI bounds')
    entropy=sha(b'Trigenys.VirtualLearn.ST06.NV.Credential.v1\x00'+context)
    def blob(raw):
        arr=(ctypes.c_ubyte*len(raw)).from_buffer_copy(raw)
        return arr,Blob(len(raw),ctypes.cast(arr,ctypes.POINTER(ctypes.c_ubyte)))
    src,inp=blob(data);ent,extra=blob(entropy);out=Blob()
    c=ctypes.WinDLL('crypt32.dll',use_last_error=True);k=ctypes.WinDLL('kernel32.dll',use_last_error=True)
    fn=c.CryptProtectData if protect else c.CryptUnprotectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL
    k.LocalFree.argtypes=[ctypes.c_void_p];k.LocalFree.restype=ctypes.c_void_p
    try:
        # CRYPTPROTECT_UI_FORBIDDEN; never CRYPTPROTECT_LOCAL_MACHINE.
        if not fn(ctypes.byref(inp),None,ctypes.byref(extra),None,None,1,ctypes.byref(out)):
            raise OSError('DPAPI operation refused: %d'%ctypes.get_last_error())
        require(0<out.cbData<=16384 and bool(out.pbData),'DPAPI output bounds')
        return ctypes.string_at(out.pbData,out.cbData)
    finally:
        ctypes.memset(src,0,len(src));ctypes.memset(ent,0,len(ent))
        if out.pbData:
            ctypes.memset(out.pbData,0,out.cbData)
            k.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))
def seal(credential,context):
    require(type(credential) is bytes and 16<=len(credential)<=32,'NV credential bounds')
    return transform(credential,context,True)
def unseal(blob,context):
    credential=transform(blob,context,False)
    require(16<=len(credential)<=32,'unsealed credential bounds')
    return credential
