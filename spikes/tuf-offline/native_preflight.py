"""Read-only capability inventory; never modifies TPM or OS policy.
Implemented command capability != Windows TBS permission. No unique key material in output.
"""
import argparse
import json
import struct
from windows_native_anchor import WindowsTBS,header,parse_response
from trust_continuity import require

COMMANDS={'NV_DefineSpace':0x12a,'CreatePrimary':0x131,'NV_Extend':0x136,'ActivateCredential':0x147,'NV_Read':0x14e,'PolicySecret':0x151,'Create':0x153,'Load':0x157,'NV_ReadPublic':0x169,'ReadPublic':0x173,'StartAuthSession':0x176,'NV_Certify':0x184}

def capability(submit,cap,first,count):
    require(1<=count<=64,'capability count')
    data=parse_response(submit(header(0x8001,0x17a,struct.pack('>III',cap,first,count))),0x8001)
    require(len(data)>=9 and data[0] in (0,1),'capability response')
    more=data[0];kind,n=struct.unpack('>II',data[1:9])
    require(kind==cap and n<=count and len(data)==9+4*n,'capability bounds')
    values=list(struct.unpack('>'+'I'*n,data[9:])) if n else []
    return more,values

def inventory(submit,index):
    require(type(index) is int and 0x01500000<=index<=0x0150ffff,'application NV range')
    commands={}
    for name,cc in COMMANDS.items():
        _,values=capability(submit,2,cc,1)
        commands[name]=bool(values and values[0]&0x0000ffff==cc and not(values[0]&0x20000000))
    _,handles=capability(submit,1,index,1)
    return {'schema':1,'scope':'read_only_capabilities_not_tbs_permissions','commandsImplemented':commands,'applicationIndex':hex(index),'indexOccupied':bool(handles and handles[0]==index),'provisioned':False,'nativeWritesQualified':False}

def main():
    p=argparse.ArgumentParser();p.add_argument('--index',type=lambda x:int(x,0),required=True);a=p.parse_args()
    with WindowsTBS() as tbs:report=inventory(tbs.submit,a.index)
    print(json.dumps(report,sort_keys=True))
if __name__=='__main__':main()
