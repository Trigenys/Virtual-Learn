"""Read-only Windows TBS capability probe. Never enroll, clear or modify TPM or OS policy."""
import ctypes
import json
import sys
from pathlib import Path
report={'scope':'native TBS capability detection only','nv_qualified':False,'physical_qualified':False}
if sys.platform!='win32':
    report['status']='NOT_EXECUTED'
else:
    class TPM_DEVICE_INFO(ctypes.Structure):
        _fields_=[('structVersion',ctypes.c_uint32),('tpmVersion',ctypes.c_uint32),('tpmInterfaceType',ctypes.c_uint32),('tpmImpRevision',ctypes.c_uint32)]
    assert ctypes.sizeof(TPM_DEVICE_INFO)==16
    try:
        dll=ctypes.WinDLL('tbs.dll')
        get=dll.Tbsi_GetDeviceInfo;get.argtypes=[ctypes.c_uint32,ctypes.POINTER(TPM_DEVICE_INFO)];get.restype=ctypes.c_uint32
        info=TPM_DEVICE_INFO()
        rc=get(ctypes.sizeof(info),ctypes.byref(info))
        report['result']='0x%08x'%rc
        if rc==0:
            report.update(status='DETECTED',version=info.tpmVersion,interface=info.tpmInterfaceType,revision=info.tpmImpRevision)
        else:report['status']='UNAVAILABLE_OR_BLOCKED'
    except (OSError,AttributeError) as e:
        report.update(status='UNAVAILABLE_OR_BLOCKED',reason=type(e).__name__)
print(json.dumps(report));Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+'\n')
