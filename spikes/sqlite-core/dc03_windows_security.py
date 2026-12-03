"""Conservative Windows DACL admission for the cooperative owner marker/root.
Local user, LocalSystem and builtin Administrators are the trusted principals.
Not a substitute for installer provisioning or a defence against administrators.
"""
import ctypes
from ctypes import wintypes
import os


class WindowsAclError(RuntimeError):
    pass


def _windows_api():
    if os.name != 'nt':
        raise WindowsAclError('Windows-only ACL check')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    adv = ctypes.WinDLL('advapi32', use_last_error=True)
    def bind(dll, name, args, result):
        fn = getattr(dll, name)
        fn.argtypes, fn.restype = args, result
        return fn
    p = ctypes.c_void_p
    pp = ctypes.POINTER(p)
    pd = ctypes.POINTER(wintypes.DWORD)
    return dict(
        current=bind(kernel, 'GetCurrentProcess', [], wintypes.HANDLE),
        close=bind(kernel, 'CloseHandle', [wintypes.HANDLE], wintypes.BOOL),
        free=bind(kernel, 'LocalFree', [p], p),
        token=bind(adv, 'OpenProcessToken', [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)], wintypes.BOOL),
        info=bind(adv, 'GetTokenInformation', [wintypes.HANDLE, ctypes.c_int, p, wintypes.DWORD, pd], wintypes.BOOL),
        sid=bind(adv, 'ConvertSidToStringSidW', [p, ctypes.POINTER(wintypes.LPWSTR)], wintypes.BOOL),
        security=bind(adv, 'GetNamedSecurityInfoW', [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, pp, pp, pp, pp, pp], wintypes.DWORD),
        ace=bind(adv, 'GetAce', [p, wintypes.DWORD, pp], wintypes.BOOL),
    )


def _sid_string(api, sid):
    value = wintypes.LPWSTR()
    if not sid or not api['sid'](sid, ctypes.byref(value)):
        raise WindowsAclError('SID unavailable')
    try:
        return value.value
    finally:
        api['free'](ctypes.cast(value, ctypes.c_void_p))


def _user_sid(api):
    token = wintypes.HANDLE()
    if not api['token'](api['current'](), 0x0008, ctypes.byref(token)):
        raise WindowsAclError('process token unavailable')
    try:
        size = wintypes.DWORD()
        api['info'](token, 1, None, 0, ctypes.byref(size))
        if not size.value:
            raise WindowsAclError('TokenUser unavailable')
        buf = ctypes.create_string_buffer(size.value)
        if not api['info'](token, 1, buf, size.value, ctypes.byref(size)):
            raise WindowsAclError('TokenUser read failed')
        return _sid_string(api, ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0])
    finally:
        api['close'](token)


def current_user_sid():
    return _user_sid(_windows_api())


class ACL(ctypes.Structure):
    _fields_ = [('revision', ctypes.c_ubyte), ('reserved', ctypes.c_ubyte),
                ('size', wintypes.WORD), ('count', wintypes.WORD), ('reserved2', wintypes.WORD)]


def assert_private_acl(path):
    """Reject NULL/unknown DACLs and any allow ACE outside the trusted SID set."""
    api = _windows_api()
    trusted = {_user_sid(api), 'S-1-5-18', 'S-1-5-32-544'}
    owner, dacl, descriptor = (ctypes.c_void_p() for _ in range(3))
    code = api['security'](str(path), 1, 5, ctypes.byref(owner), None,
                           ctypes.byref(dacl), None, ctypes.byref(descriptor))
    try:
        if code or not owner.value or not dacl.value:
            raise WindowsAclError('owner or non-NULL DACL unavailable')
        if _sid_string(api, owner) not in trusted:
            raise WindowsAclError('untrusted owner')
        header = ctypes.cast(dacl, ctypes.POINTER(ACL)).contents
        for i in range(header.count):
            ace = ctypes.c_void_p()
            if not api['ace'](dacl, i, ctypes.byref(ace)) or not ace.value:
                raise WindowsAclError('ACE unavailable')
            kind = ctypes.c_ubyte.from_address(ace.value).value
            if kind not in (0, 1):
                raise WindowsAclError('unsupported ACE type')
            if kind == 0 and _sid_string(api, ace.value + 8) not in trusted:
                raise WindowsAclError('untrusted allow ACE')
    finally:
        if descriptor.value:
            api['free'](descriptor)
