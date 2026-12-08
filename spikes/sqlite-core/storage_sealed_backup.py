"""ST11 sealed transport of an already verified reference backup.

Adapt DB06 OpenPGP and the existing archive/owner contracts. Only opaque
ciphertext is published on the sealed destination; existing plaintext source
is retained. Temporary plaintext is confined to a dedicated private local
workspace; normal cleanup is not secure erasure or crash cleanup.
"""
import hashlib
import json
import os
from pathlib import Path
from contextlib import contextmanager
import uuid
import zipfile
import shutil

from dc03_owner import InstallationOwner, MARKER
from local_cas import plain_path, hash_name, StorageError, CHUNK
from storage_gc_audit import _fingerprint
from storage_quota import amount, Bytes, admit
from storage_inventory import inventory
from storage_consistent_backup import (
    _verify_owned, _target, _space, _bytes, restore_candidate,
    require, MAX_BYTES, MAX_RECORD,
)
import migration_runner as runner
import migration_durability as durability

MAX_ASSETS=1024
MAX_ARCHIVE=MAX_BYTES+MAX_RECORD+4*1024*1024
MAX_CIPHER=MAX_ARCHIVE+4*1024*1024


def _private(path,directory=False):
    plain_path(path,directory=directory)
    if os.name=='nt':
        from dc03_windows_security import assert_private_acl
        assert_private_acl(path)
    else:
        s=path.stat()
        require(s.st_uid==os.getuid() and not s.st_mode&0o077,'private backup path required')


def _mkdir_private(path,*,exist_ok=False):
    # Python 3.13 special-cases mode 0700 on Windows and may introduce
    # a different DACL. Use inheritance from the validated private parent,
    # then check the actual child's DACL before any sensitive write.
    _private(path.parent,True)
    path.mkdir(mode=0o700 if os.name=='posix' else 0o777,exist_ok=exist_ok)
    _private(path,True)


@contextmanager
def _workspace(root,prefix):
    path=root/(prefix+uuid.uuid4().hex)
    _mkdir_private(path)
    try:
        yield path
    finally:
        shutil.rmtree(path)


def _restrict(path):
    if os.name=='posix':
        path.chmod(0o600)
    _private(path)


def _empty(root):
    require({p.name for p in root.iterdir()}=={MARKER},'empty private workspace required')


def _paths(backup,dest,workspace,distinct):
    a=Path(backup).absolute();b=Path(dest).absolute();c=Path(workspace).absolute()
    _target(a,b,distinct)
    _target(a,c,False)
    _target(b,c,False)
    return a,b,c


def _keyhome(home,*roots):
    p=Path(home).absolute()
    for root in roots: _target(root,p,False)
    for ancestor in p.parents: plain_path(ancestor,directory=True)
    _private(p,directory=True)
    return p


def _write_member(z,name,path,size,digest):
    """Fixed destination only; never extract a pathname from archive metadata."""
    info=z.getinfo(name)
    require(info.compress_type==zipfile.ZIP_STORED and info.file_size==size and
            info.compress_size==size and not info.flag_bits&1,'sealed member bounds')
    h=hashlib.sha256();n=0
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as out,z.open(info) as src:
        while chunk:=src.read(CHUNK):
            n+=len(chunk)
            require(n<=size,'sealed member overflow')
            h.update(chunk)
            require(out.write(chunk)==len(chunk),'short sealed member write')
        require(n==size and h.hexdigest()==digest,'sealed member digest mismatch')
        out.flush();os.fsync(out.fileno())
    _private(path)


def _unpack(archive,stage,expected_digest):
    _private(archive)
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist()
        require(2<=len(infos)<=MAX_ASSETS+2,'sealed entry count')
        names=[i.filename for i in infos]
        require(len(set(names))==len(names) and all(i.compress_type==zipfile.ZIP_STORED and
                i.compress_size==i.file_size and not i.flag_bits&1 for i in infos),'sealed member policy')
        require('completion.json' in names and z.getinfo('completion.json').file_size<=MAX_RECORD,
                'sealed completion bound')
        raw=z.read('completion.json')
        require(hashlib.sha256(raw).hexdigest()==hash_name(expected_digest),'sealed completion digest mismatch')
        record=json.loads(raw)
        require(type(record) is dict and _bytes(record)==raw and record.get('schema')=='vl-backup/1',
                'sealed completion policy')
        db=record['database'];name=db['name']
        require(type(name) is str and Path(name).name==name and name.endswith('.sqlite') and
                not any(c in name for c in '/\\:'),'sealed database name')
        assets=record['assets']
        require(type(assets) is list and len(assets)<=MAX_ASSETS,'sealed asset count')
        descriptors={}
        for h,n in assets:
            require(hash_name(h) not in descriptors,'duplicate sealed asset')
            descriptors[h]=amount(n)
        dbbytes=amount(db['bytes'])
        require(dbbytes+sum(descriptors.values())<=MAX_BYTES,'sealed payload bound')
        require(set(names)=={'completion.json','database.sqlite'}|{'assets/'+h for h in descriptors},
                'unexpected sealed member')
        _write_member(z,'completion.json',stage/'completion.json',len(raw),expected_digest)
        _write_member(z,'database.sqlite',stage/name,dbbytes,hash_name(db['sha256']))
        objects=stage/'objects';_mkdir_private(objects)
        for h,n in sorted(descriptors.items()):
            shard=objects/h[:2];_mkdir_private(shard,exist_ok=True)
            _write_member(z,'assets/'+h,shard/h,n,h)
    # The stage is a new private backup root with no active DB runtime.
    marker=stage/MARKER
    fd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f: f.write(b'0')
    _private(marker)


def seal_backup(backup,destination,workspace,*,expected_digest,recipient,gnupg_home,
                require_distinct_volume=True):
    """Encrypt all exact backup bytes with DB06's public-only keyring policy.

    Only snapshot.gpg is published. Caller must retain returned receipt in
    a trusted separate record; encryption is not origin authentication.
    """
    src,dest,work=_paths(backup,destination,workspace,require_distinct_volume)
    home=_keyhome(gnupg_home,src,dest,work)
    with InstallationOwner(src),InstallationOwner(dest),InstallationOwner(work):
        _empty(dest);_empty(work)
        record=_verify_owned(src,expected_digest=hash_name(expected_digest))
        require(len(record['assets'])<=MAX_ASSETS,'sealed asset count')
        _space(work,MAX_ARCHIVE)
        _space(dest,MAX_CIPHER)
        with _workspace(work,'st11-seal-') as temp:
            archive=temp/'snapshot.zip'
            with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_STORED,allowZip64=False) as z:
                z.write(src/'completion.json','completion.json')
                z.write(src/record['database']['name'],'database.sqlite')
                for h,_ in record['assets']:
                    z.write(src/'objects'/h[:2]/h,'assets/'+h)
            _restrict(archive)
            require(archive.stat().st_size<=MAX_ARCHIVE,'sealed archive bound')
            partial=dest/'snapshot.partial'
            try:
                runner._encrypt(archive,partial,recipient,home)
                _restrict(partial)
                observed=_fingerprint(partial,MAX_CIPHER)
                require(observed['bytes']>0,'empty sealed backup')
                durability.publish_backup(partial,dest/'snapshot.gpg')
                _private(dest/'snapshot.gpg')
                return dict(cipher=observed,backup_digest=expected_digest,recipient=recipient,
                            plaintext_source_retained=True,
                            separate_volume=src.stat().st_dev!=dest.stat().st_dev)
            finally:
                partial.unlink(missing_ok=True)


def restore_sealed(backup,destination,workspace,*,expected_cipher_digest,expected_backup_digest,
                   gnupg_home,policy,require_distinct_volume=True):
    """Decrypt within a private bounded workspace, then reuse R1 restore.

    Workspace must be on the ciphertext volume so the R1 distinct-volume
    observation describes the transfer from that volume. No secret key copied.
    """
    src,dest,work=_paths(backup,destination,workspace,require_distinct_volume)
    home=_keyhome(gnupg_home,src,dest,work)
    with InstallationOwner(src),InstallationOwner(work):
        _empty(work)
        require(src.stat().st_dev==work.stat().st_dev,'recovery workspace volume mismatch')
        require({p.name for p in src.iterdir()}=={MARKER,'snapshot.gpg'},'sealed backup layout')
        cipher=src/'snapshot.gpg';_private(cipher)
        require(_fingerprint(cipher,MAX_CIPHER)['sha256']==hash_name(expected_cipher_digest),
                'sealed ciphertext digest mismatch')
        # Separate workspace capacity and reserve: archive + decoded backup
        # can coexist. This is a conservative preflight, not reservation.
        _space(work,MAX_ARCHIVE+MAX_BYTES+MAX_RECORD)
        with _workspace(work,'st11-open-') as temp:
            archive=temp/'snapshot.zip'
            fd=os.open(archive,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'wb') as out,cipher.open('rb') as inp:
                runner._gpg(home,'--max-output',str(MAX_ARCHIVE),'--decrypt',
                            stdin=inp,stdout=out,timeout=300)
                out.flush();os.fsync(out.fileno())
            _private(archive)
            require(0<archive.stat().st_size<=MAX_ARCHIVE,'decrypted archive bound')
            stage=temp/'verified';_mkdir_private(stage)
            _unpack(archive,stage,expected_backup_digest)
            return restore_candidate(stage,dest,expected_digest=expected_backup_digest,
                                     policy=policy,require_distinct_volume=require_distinct_volume)
