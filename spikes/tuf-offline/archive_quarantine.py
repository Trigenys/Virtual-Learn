"""Non-destructive, bounded archive residue quarantine under TrustedPacks guard.

Private root and cooperative writers only. Caller must be authorized for
maintenance, have quiesced external writers and completed existing lock recovery.
Never identifies or deletes CAS objects, or breaks orphan operation markers.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from local_cas import CHUNK, StorageError, plain_path

MAX_BYTES = 80 * 1024 * 1024
MAX_FILES = 258

def _require(ok, msg):
    if not ok:
        raise StorageError(msg)

def _source(root, name):
    _require(type(name) is str and re.fullmatch(r'pack-import-[a-z0-9_]{8}',name) is not None,
             'invalid archive residue name')
    root=Path(root)
    plain_path(root,directory=True)
    return root/name

def _inventory(path):
    plain_path(path,directory=True)
    files=[]
    total=0
    with os.scandir(path) as entries:
        for entry in entries:
            _require(len(files)<MAX_FILES,'residue entry limit')
            name=entry.name
            _require(name in ('archive.zip','manifest.bin') or
                     re.fullmatch(r'[0-9a-f]{64}',name) is not None,'unexpected residue entry')
            p=path/name
            plain_path(p,directory=False)
            before=p.stat()
            _require(before.st_nlink==1 and 0<=before.st_size<=MAX_BYTES-total,'residue size/link limit')
            h=hashlib.sha256()
            count=0
            with p.open('rb') as f:
                opened=os.fstat(f.fileno())
                _require(os.path.samestat(before,opened) and opened.st_nlink==1,'residue identity changed')
                while chunk:=f.read(CHUNK):
                    count+=len(chunk)
                    _require(count<=before.st_size and total+count<=MAX_BYTES,'residue grew')
                    h.update(chunk)
                after=os.fstat(f.fileno())
            _require(count==before.st_size and after.st_size==count and
                     after.st_mtime_ns==before.st_mtime_ns,'residue changed')
            total+=count
            files.append({'name':name,'size':count,'sha256':h.hexdigest()})
    return sorted(files,key=lambda x:x['name'])

def inspect(root,name):
    path=_source(root,name)
    try:
        files=_inventory(path)
    except OSError as e:
        raise StorageError('residue inspection failed') from e
    digest=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'name':name,'files':files,'sha256':digest}

def _sync_directory(path):
    # Windows directory durability not claimed; POSIX failures propagate.
    if os.name=='posix':
        fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

def quarantine(root,name,expected,incident):
    source=_source(root,name)
    _require(type(expected) is str and re.fullmatch(r'[0-9a-f]{64}',expected) is not None,
             'exact inventory digest required')
    _require(type(incident) is str and re.fullmatch(r'[A-Za-z0-9._-]{1,96}',incident) is not None,
             'incident identifier required')
    root=source.parent
    dest=root/('quarantine-'+name)
    receipt=root/('quarantine-'+name+'.json')
    try:
        _require(not os.path.lexists(dest) and not os.path.lexists(receipt),'prior quarantine requires reconciliation')
        snapshot=inspect(root,name)
        _require(snapshot['sha256']==expected,'inventory changed')
        # Intent is exclusive, persisted before rename. No overwrite or copy fallback.
        record={'version':1,'incident':incident,'destination':dest.name,'inventory':snapshot}
        with receipt.open('x',encoding='utf-8') as f:
            json.dump(record,f,sort_keys=True)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        _sync_directory(root)
        _require(inspect(root,name)==snapshot and not os.path.lexists(dest),'residue changed before rename')
        os.rename(source,dest)
        _sync_directory(root)
        _require(_inventory(dest)==snapshot['files'],'quarantine readback mismatch')
        return record
    except OSError as e:
        raise StorageError('quarantine incomplete; inspect intent/source/destination before retry') from e
