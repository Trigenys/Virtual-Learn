"""ST-09 reference: bounded, disposable derived bytes only.

Trusted caller holds the installation writer for mutations; no UI-thread I/O.
Never store canonical science, submissions, credentials or backup data here.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from local_cas import StorageError, hash_name, plain_path
from storage_inventory import inventory
from storage_quota import Bytes, Quota, admit, amount, add

MAGIC=b'VLDC1'
HEADER=5+32+32+8
MAX_ENTRY=4*1024*1024
MAX_FILES=1024
NAME=re.compile(r'[0-9a-f]{64}\.cache')


@dataclass(frozen=True)
class CacheKey:
    source_digest: str
    transform: str
    version: str
    parameters_digest: str

    def __post_init__(self):
        hash_name(self.source_digest)
        hash_name(self.parameters_digest)
        for value in (self.transform,self.version):
            if type(value) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',value):
                raise StorageError('invalid cache identity')

    def digest(self):
        raw=json.dumps(['vl-derived-cache/1',self.source_digest,self.transform,
                        self.version,self.parameters_digest],
                       separators=(',',':')).encode('ascii')
        return hashlib.sha256(raw).hexdigest()


class DerivedCache:
    def __init__(self,root,db_name,policy,*,max_entry=MAX_ENTRY):
        if type(policy) is not Quota or not 0<amount(max_entry)<=MAX_ENTRY:
            raise StorageError('invalid cache policy')
        self.root=Path(root).absolute()
        if type(db_name) is not str or Path(db_name).name!=db_name or db_name in ('','.','..'):
            raise StorageError('invalid database identity')
        self.db_name,self.policy,self.max_entry=db_name,policy,max_entry
        self.directory=self.root/'cache'/'derived-v1'
        for p in (self.root,self.root/'cache',self.directory):
            plain_path(p,directory=True)
        plain_path(self.root/db_name)

    def _path(self,key):
        if type(key) is not CacheKey:
            raise StorageError('explicit cache key required')
        plain_path(self.directory,directory=True)
        return self.directory/(key.digest()+'.cache')

    def _read(self,path,identity):
        if not plain_path(path,missing=True):
            return None
        with path.open('rb') as fd:
            raw=fd.read(HEADER+self.max_entry+1)
        if len(raw)<HEADER or len(raw)>HEADER+self.max_entry or raw[:5]!=MAGIC:
            return None
        body=raw[HEADER:]
        if (raw[5:37]!=bytes.fromhex(identity) or raw[37:69]!=hashlib.sha256(body).digest()
                or int.from_bytes(raw[69:77],'big')!=len(body)):
            return None
        return body

    def get(self,key):
        """Read-only cache hit or miss. No LRU metadata writes."""
        return self._read(self._path(key),key.digest())

    def _admit(self,n):
        state=inventory(self.root,db_name=self.db_name)
        return admit(self.policy,state.used,Bytes(),Bytes(cache=n),free_bytes=state.free_bytes)

    def put(self,key,data):
        """Immutable key; no eviction side effect on admission refusal."""
        if type(data) is not bytes or len(data)>self.max_entry:
            raise StorageError('cache entry limit')
        path=self._path(key)
        if plain_path(path,missing=True):
            existing=self.get(key)
            if existing==data:
                return False
            raise StorageError('cache key conflict or corrupt entry; invalidate explicitly')
        raw=MAGIC+bytes.fromhex(key.digest())+hashlib.sha256(data).digest()+len(data).to_bytes(8,'big')+data
        self._admit(len(raw))
        if sum(1 for _ in self._entries())>=MAX_FILES:
            raise StorageError('cache entry count')
        fd,tmp=tempfile.mkstemp(prefix='.pending-',dir=self.directory)
        try:
            with os.fdopen(fd,'wb') as out:
                if shutil.disk_usage(self.root).free<add(self.policy.reserve,len(raw)):
                    raise StorageError('volume reserve')
                if out.write(raw)!=len(raw):
                    raise StorageError('short cache write')
                out.flush()
                os.fsync(out.fileno())
            self._admit(0)  # includes the temporary bytes
            os.replace(tmp,path)
            return True
        finally:
            Path(tmp).unlink(missing_ok=True)

    def invalidate(self,key):
        """Exact identity only, never a caller-provided filename."""
        path=self._path(key)
        if not plain_path(path,missing=True):
            return False
        path.unlink()
        return True

    def _entries(self):
        plain_path(self.directory,directory=True)
        with os.scandir(self.directory) as scan:
            for i,entry in enumerate(scan,1):
                if i>MAX_FILES:
                    raise StorageError('cache directory entry limit')
                if NAME.fullmatch(entry.name):
                    path=Path(entry.path)
                    plain_path(path)
                    st=path.stat()
                    yield (st.st_mtime_ns,entry.name,st.st_size,path)

    def trim(self,target_bytes):
        """Explicit FIFO-by-mtime eviction, stable digest tie break.

        All cache bytes count, but only verified entries in this namespace are
        eligible. Unknown/corrupt files are not automatically deleted.
        """
        target=amount(target_bytes)
        used=inventory(self.root,db_name=self.db_name).used.cache
        plan=[]
        for _,name,n,path in sorted(self._entries()):
            if used<=target:
                break
            if self._read(path,name[:-6]) is None:
                continue
            plan.append(path)
            used-=n
        if used>target:
            raise StorageError('cache target unreachable without unknown entries')
        for path in plan:
            path.unlink()
        return len(plan)
