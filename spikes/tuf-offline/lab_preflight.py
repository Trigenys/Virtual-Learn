"""No guest boot or paid provisioning. Real QEMU block-driver smoke if qemu-io exists."""
import errno
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

report={'scope':'host preflight and block-driver smoke only','platform':platform.platform(),
        'cpu_count':os.cpu_count(),'kvm_device':Path('/dev/kvm').exists(),
        'tools':{n:shutil.which(n) for n in ('qemu-system-x86_64','qemu-img','qemu-io','swtpm','tpm2_getcap')},
        'windows_guest_booted':False,'tpm_qualified':False,'physical_power_loss_qualified':False,'checks':[]}
output=Path(sys.argv[1])
def command(args):
    return subprocess.run(args,capture_output=True,text=True,timeout=10)
def check(name,ok,details):
    report['checks'].append({'name':name,'status':'PASS' if ok else 'FAIL','details':details[:2000]})
    if not ok: raise RuntimeError(name)
try:
    qio=report['tools']['qemu-io']
    if qio:
        version=command([qio,'--version'])
        report['qemu_io_version']=version.stdout.strip()
        with tempfile.TemporaryDirectory(prefix='st06-blkdebug-') as tmp:
            p=Path(tmp); disk=p/'disk.raw'; disk.write_bytes(bytes(4096))
            for event,operation in [('write_aio','write -P 0x5a 0 512'),('read_aio','read 0 512')]:
                conf=p/'blkdebug.conf'
                conf.write_text('[inject-error]\nevent = "'+event+'"\nerrno = "'+str(errno.EIO)+'"\n')
                result=command([qio,'-f','raw','-c',operation,'blkdebug:'+str(conf)+':'+str(disk)])
                message=result.stdout+'\n'+result.stderr
                check(event,'Input/output error' in message or 'I/O error' in message,message)
            check('failed write left synthetic disk unchanged',disk.read_bytes()==bytes(4096),'compared all 4096 bytes')
            baseline=command([qio,'-f','raw','-c','write -P 0x5a 0 512','-c','flush',str(disk)])
            check('baseline write and flush',baseline.returncode==0 and disk.read_bytes()[:512]==b'\x5a'*512,baseline.stdout+baseline.stderr)
    else:
        report['checks'].append({'name':'QEMU blkdebug','status':'NOT_EXECUTED','details':'qemu-io unavailable; no guest or fault qualification'})
finally:
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
