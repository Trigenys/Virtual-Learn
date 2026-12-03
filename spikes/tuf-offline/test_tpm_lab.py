"""Disposable Linux swtpm experiment; no real TPM device, production credentials or guest."""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OUT=Path(sys.argv[1])
REPORT={'scope':'software TPM protocol laboratory; synthetic receipt only',
        'checks':[], 'tools':{}, 'physical_tpm_qualified':False,
        'windows_guest_booted':False,'production_anchor_qualified':False}
INDEX='0x1500016'
from tpm_lab_support import run,start,stop,assert_free_ports

def check(name,condition,detail):
    REPORT['checks'].append({'name':name,'status':'PASS' if condition else 'FAIL','detail':detail})
    if not condition: raise RuntimeError(name)
def read_counter():
    result=run('tpm2_nvread',INDEX,'-C','o','-s','8')
    if len(result.stdout)!=8: raise RuntimeError('unexpected NV counter encoding')
    return int.from_bytes(result.stdout,'big')
def receipt(generation):
    return json.dumps({'identity':'fixture-only','generation':generation},sort_keys=True).encode()
def accept(raw, counter, authority_floor=None):
    decoded=json.loads(raw)
    return decoded['identity']=='fixture-only' and decoded['generation']==counter and (authority_floor is None or counter>=authority_floor)

try:
    required=('swtpm','tpm2_getcap','tpm2_nvdefine','tpm2_nvincrement','tpm2_nvread','tpm2_nvwrite','tpm2_shutdown')
    for tool in required: REPORT['tools'][tool]=shutil.which(tool)
    if not all(REPORT['tools'].values()):
        REPORT['checks'].append({'name':'TPM lab availability','status':'NOT_EXECUTED','detail':'Required software missing'})
        raise RuntimeError('TPM lab unavailable')
    # Do not connect to or stop an existing simulator. The isolated runner must own both ports.
    assert_free_ports()
    REPORT['swtpm_version']=run('swtpm','--version').stdout.decode(errors='replace').strip()
    REPORT['tpm2_tools_version']=run('tpm2_getcap','--version').stdout.decode(errors='replace').strip()
    with tempfile.TemporaryDirectory(prefix='vl-tpm-lab-') as directory:
        root=Path(directory); state=root/'state'; state.mkdir(mode=0o700)
        snapshot=root/'snapshot'; guest=root/'guest-receipt.json'; old=root/'old-receipt.json'
        with (root/'swtpm.log').open('w+b') as log:
            p=None
            try:
                p=start(state,log)
                run('tpm2_nvdefine',INDEX,'-C','o','-s','8','-a','ownerread|ownerwrite|nt=counter')
                run('tpm2_nvincrement',INDEX,'-C','o'); first=read_counter()
                check('NV counter initialized',first>0,{'counter':first})
                guest.write_bytes(receipt(first));shutil.copyfile(guest,old)
                stop(p);p=None
                shutil.copytree(state,snapshot)
                p=start(state,log)
                check('NV counter survives simulator restart',read_counter()==first,{'counter':read_counter()})
                run('tpm2_nvincrement',INDEX,'-C','o'); second=read_counter()
                check('NV increment monotonic',second==first+1,{'before':first,'after':second})
                guest.write_bytes(receipt(second))
                zero=root/'zero.bin';zero.write_bytes(bytes(8))
                write=run('tpm2_nvwrite',INDEX,'-C','o','-i',str(zero),allow_failure=True)
                check('direct counter overwrite rejected',write.returncode!=0 and read_counter()==second,
                      {'returncode':write.returncode,'counter':read_counter()})
                shutil.copyfile(old,guest)
                check('guest receipt rollback rejected with retained TPM',not accept(guest.read_bytes(),read_counter()),
                      {'guest_generation':first,'tpm_generation':second})
                # Independent fixture floor records the later generation, outside the restored state directory.
                authority_floor=second
                stop(p);p=None
                shutil.rmtree(state);shutil.copytree(snapshot,state)
                p=start(state,log)
                observed=read_counter()
                check('coordinated virtual TPM and guest rollback demonstrates limitation',
                      observed==first and accept(guest.read_bytes(),observed),
                      {'restored_generation':observed,'expected_limitation':'local comparison alone accepts old state'})
                check('retained external floor rejects coordinated rollback',
                      not accept(guest.read_bytes(),observed,authority_floor),
                      {'authority_floor':authority_floor,'restored_generation':observed})
            finally:
                if p is not None: stop(p)
                log.seek(0)
                REPORT['simulator_log_tail']=log.read()[-2000:].decode(errors='replace')
finally:
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(REPORT,indent=2)+'\n')
    print(json.dumps(REPORT,indent=2))
