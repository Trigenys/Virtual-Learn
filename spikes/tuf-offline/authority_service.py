"""Standalone private authority service; explicit persistent state and approved keys only.
This is a deployable restricted staging service, not a public production qualification.
"""
import argparse
import os
import stat
import sqlite3
from contextlib import closing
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
    p.add_argument('--port',type=int,default=8794)
    p.add_argument('--bind',choices=['127.0.0.1','0.0.0.0'],default='127.0.0.1')
    p.add_argument('--initialize',action='store_true');args=p.parse_args()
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
    dbfile=args.state/'authority.sqlite'
    if args.initialize:
        require(not dbfile.exists(),'initialization refuses existing authority state')
        fd=os.open(dbfile,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        authority=SecureEnrollment(dbfile,signer)
        with closing(authority.connect()) as db,db:
            db.execute('CREATE TABLE authority_identity(kid TEXT PRIMARY KEY) STRICT')
            db.execute('INSERT INTO authority_identity VALUES(?)',(signer.kid,))
        return
    require(dbfile.is_file() and not dbfile.is_symlink(),'authority state missing; no automatic reset')
    with closing(sqlite3.connect(dbfile,timeout=2)) as db:
        require(db.execute('PRAGMA integrity_check').fetchone()==('ok',),'authority database integrity')
        require(db.execute('SELECT kid FROM authority_identity').fetchall()==[(signer.kid,)],'authority signing identity mismatch')
        required={'device','challenge','audit','signed_checkpoint','enrollment'}
        tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        require(required<=tables,'authority schema missing; recovery required')
    keys=OIDCKeys(ISSUER);keys.refresh()
    authority=SecureEnrollment(dbfile,signer)
    authority.snapshot_validator=SnapshotValidator('node',args.tuf_module)
    from enrollment_policy import EnrollmentPolicy
    approval=args.keys/'enrollment-approval'
    policy=EnrollmentPolicy(approval) if approval.is_dir() else None
    server=serve(authority,ReloadingGate(keys,args.config),TimeSigner(args.keys/'time.key'),args.keys/'tls.crt',args.keys/'tls.key',port=args.port,bind=args.bind,enrollment_policy=policy)
    try:server.serve_forever()
    finally:server.server_close()
if __name__=='__main__':main()
