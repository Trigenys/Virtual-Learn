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
MAX_TRIM_CANDIDATES=8
MAX_TRIM_BYTES=8*1024*1024
PENDING=re.compile(r'\.pending-[a-z0-9_]{8}')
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
        with os.scandir(self.directory) as scan:
            for i,_ in enumerate(scan,1):
                if i>=MAX_FILES:
                    raise StorageError('cache entry count')
        fd,tmp=tempfile.mkstemp(prefix='.pending-',dir=self.directory)
        try:
            with os.fdopen(fd,'wb') as out:
                if shutil.disk_usage(self.root).free<add(self.policy.reserve,len(raw)):
                    raise StorageError('volume reserve')
                if out.write(raw)!=len(raw):
                    raise StorageError('short cache write')
                # Cache is disposable: flush userspace buffers, but do not
                # force durable media writes on the interactive writer.
                # On restart, incomplete/corrupt entries are cache misses.
                out.flush()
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

    def _trim(self,target_bytes,*,partial):
        target=amount(target_bytes)
        used=inventory(self.root,db_name=self.db_name).used.cache
        plan=[]
        examined=0
        read_bytes=0
        limited=False
        for _,name,n,path in sorted(self._entries()):
            if used<=target:
                break
            if examined>=MAX_TRIM_CANDIDATES or read_bytes+min(n,HEADER+self.max_entry+1)>MAX_TRIM_BYTES:
                limited=True
                break
            examined+=1
            read_bytes+=min(n,HEADER+self.max_entry+1)
            if self._read(path,name[:-6]) is None:
                continue
            plan.append(path)
            used-=n
        if used>target and (not partial or not limited or not plan):
            raise StorageError('cache target unreachable within bounded eviction')
        for path in plan:
            path.unlink()
        return dict(removed=len(plan),remaining=used,complete=used<=target,
                    examined=examined,read_bytes=read_bytes)

    def trim(self,target_bytes):
        """One bounded all-or-refuse plan, same FIFO semantics as before."""
        return self._trim(target_bytes,partial=False)['removed']

    def trim_step(self,target_bytes):
        """One bounded partial eviction; caller may schedule another idle step."""
        return self._trim(target_bytes,partial=True)

    def recover_pending(self):
        """Remove only our reserved temporary names under the existing owner.

        Caller must have exclusive ownership and no outstanding cache I/O.
        The namespace must be private and dedicated; unknown files retained.
        No attempt to promote interrupted bytes into a valid entry.
        """
        plain_path(self.directory,directory=True)
        candidates=[]
        with os.scandir(self.directory) as scan:
            for i,entry in enumerate(scan,1):
                if i>MAX_FILES:
                    raise StorageError('cache directory entry limit')
                if PENDING.fullmatch(entry.name):
                    path=Path(entry.path)
                    plain_path(path)
                    candidates.append(path)
        plan=sorted(candidates)[:MAX_TRIM_CANDIDATES]
        for path in plan:
            path.unlink()
        return dict(removed=len(plan),remaining=len(candidates)-len(plan))
