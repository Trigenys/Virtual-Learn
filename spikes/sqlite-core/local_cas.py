"""Private local filesystem CAS spike: one trusted writer, no destructive GC."""
import hashlib
import os
import re
import sqlite3
import stat
import tempfile
from pathlib import Path

CHUNK = 65536
class StorageError(ValueError): pass

def plain_path(path, directory=False, missing=False):
    try: st=path.lstat()
    except FileNotFoundError:
        if missing: return False
        raise StorageError('missing path')
    if (getattr(st,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)) or stat.S_ISLNK(st.st_mode): raise StorageError('reparse or symbolic link')
    if directory:
        if not stat.S_ISDIR(st.st_mode): raise StorageError('invalid directory')
    elif not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise StorageError('invalid or linked object')
    return True

def hash_name(digest):
    if type(digest) is not str or not re.fullmatch('[0-9a-f]{64}', digest):
        raise StorageError('invalid SHA256')
    return digest

class LocalCAS:
    def __init__(self, root, max_object=64*1024*1024):
        if type(max_object) is not int or max_object < 0:
            raise StorageError('invalid object limit')
        self._mutation_guard=None
        self.root=Path(root).absolute(); self.max_object=max_object
        self.root.mkdir(parents=True,exist_ok=True)
        plain_path(self.root,directory=True)
        self.objects=self.directory(self.root/'objects')
        self.staging=self.directory(self.root/'staging')

    def bind_mutation_guard(self, guard):
        if self._mutation_guard is not None or not callable(guard): raise StorageError('CAS already managed or invalid guard')
        self._mutation_guard=guard

    def require_writer(self):
        if self._mutation_guard is not None and not self._mutation_guard(): raise StorageError('managed CAS write outside operation')

    def directory(self, path):
        if not plain_path(path,directory=True,missing=True):
            self.require_writer();path.mkdir(exist_ok=True)
        plain_path(path,directory=True)
        return path

    def path(self,digest):
        digest=hash_name(digest)
        plain_path(self.root,directory=True);plain_path(self.objects,directory=True)
        parent=self.directory(self.objects/digest[:2]); p=parent/digest
        plain_path(p,missing=True)
        return p

    def verify(self,digest,size):
        if type(size) is not int or not 0<=size<=self.max_object: raise StorageError('object size limit')
        p=self.path(digest)
        if not p.is_file(): raise StorageError('missing object')
        h=hashlib.sha256(); n=0
        with p.open('rb') as f:
            while chunk:=f.read(CHUNK):
                n+=len(chunk)
                if n>size: raise StorageError('size mismatch')
                h.update(chunk)
        if n!=size or h.hexdigest()!=digest: raise StorageError('object corrupt')
        return p

    def put(self,source,digest,size,fail=lambda:None,*,budget=None):
        """Stream into same-volume staging, verify, then publish. Never replace corrupt object."""
        self.require_writer()
        if budget is not None and not callable(budget): raise StorageError('invalid storage budget')
        if type(size) is not int or not 0<=size<=self.max_object: raise StorageError('object size limit')
        if budget is not None: budget(size)
        dst=self.path(digest)
        plain_path(self.staging,directory=True)
        fd,tmp=tempfile.mkstemp(prefix='asset-',dir=self.staging)
        try:
            h=hashlib.sha256();n=0
            with os.fdopen(fd,'wb') as out:
                while chunk:=source.read(CHUNK):
                    if type(chunk) is not bytes or len(chunk)>CHUNK: raise StorageError('invalid source chunk')
                    n+=len(chunk)
                    if n>size: raise StorageError('size mismatch')
                    if budget is not None: budget(len(chunk))
                    h.update(chunk)
                    if out.write(chunk)!=len(chunk): raise StorageError('short CAS write')
                if n!=size or h.hexdigest()!=digest: raise StorageError('source integrity mismatch')
                out.flush();os.fsync(out.fileno())
            fail()
            if budget is not None: budget(0)
            if dst.exists(): self.verify(digest,size)
            else: os.replace(tmp,dst)
            return self.verify(digest,size)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def register(self,db,release_id,digest,size,purpose,now,fail=lambda:None):
        """Register only verified bytes. On DB failure keep harmless orphan; never delete a file."""
        self.require_writer()
        self.verify(digest,size)
        if db.in_transaction or db.execute('PRAGMA foreign_keys').fetchone()!=(1,) or db.execute('PRAGMA recursive_triggers').fetchone()!=(1,):
            raise StorageError('unsafe transaction context')
        key=bytes.fromhex(digest)
        db.execute('BEGIN IMMEDIATE')
        try:
            db.execute('INSERT INTO asset_objects VALUES(?,?,?) ON CONFLICT(sha256) DO NOTHING',(key,size,now))
            if db.execute('SELECT byte_size FROM asset_objects WHERE sha256=?',(key,)).fetchone()!=(size,): raise StorageError('registry size conflict')
            db.execute('INSERT INTO pack_asset_references VALUES(?,?,?) ON CONFLICT(release_id,asset_digest,purpose) DO NOTHING',(release_id,key,purpose))
            fail();db.commit()
        except BaseException:
            db.rollback();raise
