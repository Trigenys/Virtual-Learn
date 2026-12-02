"""Standalone private authority service; explicit persistent state and approved keys only.
This is a deployable restricted staging service, not a public production qualification.
"""
import argparse
import os
import stat
import sys
from pathlib import Path
from authority_transport import SnapshotValidator,TimeSigner,serve,strict_json
from secure_enrollment import CheckpointSigner,SecureEnrollment
from oidc_keys import OIDCKeys,DiscoveredTokenGate
from auth_client import ISSUER,RESOURCE
from trust_continuity import identifier,require

def load(path):
    raw=path.read_bytes();require(len(raw)<=65536,'configuration bounds')
    cfg=strict_json(raw)
    require(set(cfg)=={'schema','assignments'} and cfg['schema']==1 and isinstance(cfg['assignments'],list),'configuration schema')
    rows=set()
    for r in cfg['assignments']:
        require(set(r)=={'sub','org','device','repository','epoch'} and all(identifier(x) for x in r.values()),'assignment schema')
        rows.add((r['sub'],r['org'],(r['device'],r['repository'],r['epoch'])))
    return rows

class ReloadingGate:
    def __init__(self,keys,config):
        self.keys=keys;self.config=config
    def authorize(self,token,identity):
        return DiscoveredTokenGate(self.keys,RESOURCE,load(self.config)).authorize(token,identity)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--state',type=Path,required=True);p.add_argument('--keys',type=Path,required=True)
    p.add_argument('--config',type=Path,required=True);p.add_argument('--tuf-module',type=Path,required=True)
    p.add_argument('--port',type=int,default=8794);args=p.parse_args()
    require(args.state.is_absolute() and args.keys.is_absolute() and args.config.is_absolute() and args.tuf_module.is_absolute(),'absolute paths required')
    require(1024<=args.port<=65535,'port range')
    os.umask(0o077)
    require(args.state.is_dir() and not args.state.is_symlink() and args.keys.is_dir() and not args.keys.is_symlink(),'explicit state/key directories required')
    for n in ('checkpoint.key','time.key','tls.key'):
        f=args.keys/n;st=f.lstat()
        require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_mode&0o077==0,'private key permissions')
    signer=CheckpointSigner(args.keys/'checkpoint.key',args.keys/'checkpoint.pub')
    require((args.keys/'time.key').read_bytes()!=(args.keys/'checkpoint.key').read_bytes(),'separate signing keys required')
    require(args.tuf_module.is_dir(),'TUF module unavailable')
    load(args.config)
    keys=OIDCKeys(ISSUER);keys.refresh()
    authority=SecureEnrollment(args.state/'authority.sqlite',signer)
    authority.snapshot_validator=SnapshotValidator('node',args.tuf_module)
    server=serve(authority,ReloadingGate(keys,args.config),TimeSigner(args.keys/'time.key'),args.keys/'tls.crt',args.keys/'tls.key',port=args.port)
    try:server.serve_forever()
    finally:server.server_close()
if __name__=='__main__':main()
