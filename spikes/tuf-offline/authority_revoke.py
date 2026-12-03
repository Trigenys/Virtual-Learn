"""Host-operator maintenance command; no network revocation endpoint.
Run only with the reviewed authority image and existing DB. No reset or secret output.
"""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from nv_attestation import Authority
from trust_continuity import require,identifier

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--database',type=Path,required=True)
    p.add_argument('--device',required=True);p.add_argument('--repository',required=True);p.add_argument('--epoch',required=True)
    p.add_argument('--incident',required=True);p.add_argument('--apply',action='store_true')
    a=p.parse_args();identity=(a.device,a.repository,a.epoch)
    require(all(map(identifier,(*identity,a.incident))),'invalid identity or incident')
    require(a.database.is_absolute() and a.database.is_file() and not a.database.is_symlink(),'existing authority DB required')
    with closing(sqlite3.connect(a.database.as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute('SELECT generation,digest FROM device WHERE device=? AND repository=? AND epoch=?',identity).fetchone()
        require(row is not None,'unknown enrolled device')
        require(db.execute('SELECT count(*) FROM authority_identity').fetchone()==(1,),'authority identity required')
        require(db.execute('SELECT 1 FROM revoked_device WHERE device=? AND repository=? AND epoch=?',identity).fetchone() is None,'already revoked')
    if not a.apply:
        print('ST06_REVOCATION_PLAN generation='+str(row[0])+' digest='+row[1].hex())
        return
    generation,digest=Authority(a.database).revoke(identity,a.incident)
    print('ST06_DEVICE_REVOKED generation='+str(generation)+' digest='+digest.hex())
if __name__=='__main__':main()
