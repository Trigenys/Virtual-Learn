"""ST11 reference backup: coherent DB + registered CAS + exact manifests.

Operator-owned quiescent installation and separately provisioned private
destination. No restore-in-place, retention, encryption, or trust adoption.
Only a verified completion record denotes a candidate backup.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3

from dc03_owner import InstallationOwner, MARKER
from dc03_runtime import maintenance
from local_cas import StorageError, plain_path, CHUNK, hash_name
from storage_gc_audit import _fingerprint, _rows
from storage_inventory import inventory
from storage_quota import Bytes, amount, admit
from pack_lifecycle import manifest
import migration_runner as runner
import migration_durability as durability

MAX_BYTES=128*1024*1024
MAX_RECORD=4*1024*1024
RESERVE=4096


def require(ok,why):
    if not ok: raise StorageError(why)


def _private(path,directory=False):
    plain_path(path,directory=directory)
    if os.name=='nt':
        from dc03_windows_security import assert_private_acl
        assert_private_acl(path)
    else:
        s=path.stat()
        require(s.st_uid==os.getuid() and not s.st_mode&0o077,'private backup path required')


def _mkdir_private(path,*,exist_ok=False):
    _private(path.parent,True)
    # Match the qualified R2 Windows inheritance policy.
    path.mkdir(mode=0o700 if os.name=='posix' else 0o777,exist_ok=exist_ok)
    _private(path,True)


def _restrict(path):
    if os.name=='posix':
        path.chmod(0o600)
    _private(path)


def _open_private(path):
    _private(path.parent,True)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    out=os.fdopen(fd,'wb')
    try:
        _private(path)
    except BaseException:
        out.close()
        raise
    return out


def inspect_interrupted(root):
    """Owner-exclusive diagnostic only; keep all bytes and deny promotion.

    A receipt's presence is not verification. No cleanup or secure-erasure
    claim. Retry in a newly provisioned empty root, not in this residue.
    """
    root=Path(root).absolute()
    with InstallationOwner(root):
        _private(root,True)
        state=inventory(root,db_name='candidate.sqlite')
        entries=[]
        for directory,dirs,files in os.walk(root,followlinks=False):
            parent=Path(directory)
            _private(parent,True)
            for name in sorted(dirs+files):
                p=parent/name
                _private(p,name in dirs)
                entries.append(dict(path=p.relative_to(root).as_posix(),
                                    directory=name in dirs,bytes=0 if name in dirs else p.stat().st_size))
                require(len(entries)<=100000,'residue entry bound')
        return dict(entries=sorted(entries,key=lambda r:r['path']),logical_bytes=state.used.total(),
                    receipt_present=any((root/n).is_file() for n in ('completion.json','snapshot.gpg','restored.json')),
                    verified=False,activation_authorized=False,delete_authorized=False,
                    quota_release_authorized=False)

def _identity(db,profile,version):
    require(runner.inspect(db,profile)[1]==version and version>=8,'backup schema identity')
    runner._verify(db)
    assets={h.hex():n for h,n in _rows(db,'SELECT sha256,byte_size FROM asset_objects')}
    manifests=[]
    total=0
    for release,h,pack,version_code,platform,sequence,raw in _rows(db,
        'SELECT r.release_id,r.manifest_digest,r.pack_code,r.version,p.platform,p.sequence,p.exact_manifest '
        'FROM content_releases r JOIN pack_manifests p USING(release_id)'):
        total+=len(raw)
        require(total<=MAX_BYTES,'manifest byte bound')
        m=manifest(raw,platform)
        require(hashlib.sha256(raw).digest()==h and (m['pack'],m['version'],m['sequence'])==
                (pack,version_code,sequence),'manifest identity mismatch')
        expected=sorted((a['sha256'],a['purpose']) for a in m['assets'])
        actual=sorted((d.hex(),p) for d,p in db.execute(
            'SELECT asset_digest,purpose FROM pack_asset_references WHERE release_id=?',(release,)))
        require(expected==actual and all(assets.get(a['sha256'])==a['size'] for a in m['assets']),
                'manifest asset mismatch')
        deps=sorted(d.hex() for d, in db.execute(
            'SELECT r.manifest_digest FROM pack_dependencies d JOIN content_releases r ON r.release_id=d.dependency_release_id WHERE d.release_id=?',(release,)))
        require(deps==sorted(m['dependencies']),'manifest dependency mismatch')
        manifests.append((release.hex(),h.hex()))
    require(len(manifests)==db.execute('SELECT count(*) FROM content_releases').fetchone()[0],
            'release without exact manifest')
    return dict(assets=sorted(assets.items()),manifests=sorted(manifests))


def _read_identity(path,profile,version):
    plain_path(path)
    require(not any(Path(str(path)+s).exists() for s in ('-wal','-shm','-journal')),
            'backup database has sidecars')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        return _identity(db,profile,version)


def _bytes(record):
    return json.dumps(record,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def _target(source,destination,distinct):
    a=Path(source).absolute(); b=Path(destination).absolute()
    require(a.resolve()!=b.resolve() and a not in b.parents and b not in a.parents,
            'backup root must be separate')
    require(type(distinct) is bool,'explicit volume policy')
    separate=a.stat().st_dev!=b.stat().st_dev
    require(separate or not distinct,'distinct backup volume required')
    return b,separate


def _space(root,growth):
    require(shutil.disk_usage(root).free>=RESERVE+growth,'backup destination reserve')


def _copy(source,dest,size,digest):
    plain_path(source)
    h=hashlib.sha256(); n=0
    with source.open('rb') as src,_open_private(dest) as out:
        while chunk:=src.read(CHUNK):
            n+=len(chunk)
            require(n<=size,'backup asset growth')
            h.update(chunk)
            require(out.write(chunk)==len(chunk),'short backup copy')
        require(n==size and h.hexdigest()==digest,'backup asset integrity')
        out.flush();os.fsync(out.fileno())
    require(_fingerprint(dest,size)['sha256']==digest,'backup copy verification')


def create_backup(installation,destination,*,require_distinct_volume=True):
    """New empty private destination with stable owner marker. No overwrite."""
    with maintenance(installation) as source:
        source=Path(source).absolute()
        root=Path(installation.root).absolute()
        with InstallationOwner(Path(destination).absolute()):
            dest,separate=_target(root,destination,require_distinct_volume)
            require({p.name for p in dest.iterdir()}=={MARKER},'empty backup destination required')
            profile=next((k for k,v in runner.APPLICATION_ID.items() if v==installation.application_id),None)
            require(profile is not None,'backup profile')
            inventory(root,db_name=source.name)
            with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as db:
                db.execute('PRAGMA query_only=ON')
                expected=_identity(db,profile,installation.version)
                db_estimate=db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0]
            total=sum(n for _,n in expected['assets'])
            require(0<=total+db_estimate<=MAX_BYTES,'backup byte bound')
            _space(dest,total+db_estimate+MAX_RECORD)
            # DB06 already implements SQLite online backup, standalone DELETE,
            # verified publication and file durability. No rotation/encryption here.
            dbfile=runner._backup(source,dest,installation.version)
            _restrict(dbfile)
            database=_fingerprint(dbfile,MAX_BYTES-total)
            identity=_read_identity(dbfile,profile,installation.version)
            require(_bytes(identity)==_bytes(expected),'backup snapshot mismatch')
            objects=dest/'objects';_mkdir_private(objects)
            for digest,n in expected['assets']:
                folder=objects/digest[:2];_mkdir_private(folder,exist_ok=True)
                plain_path(folder,directory=True)
                plain_path(root/'cas',directory=True)
                plain_path(root/'cas'/'objects',directory=True)
                original=root/'cas'/'objects'/digest[:2]
                plain_path(original,directory=True)
                _space(dest,n)
                _copy(original/digest,folder/digest,n,digest)
            if os.name=='posix':
                for p in objects.iterdir(): durability.sync_directory(p)
                durability.sync_directory(objects)
            record=dict(schema='vl-backup/1',profile=profile,version=installation.version,
                        source_journal=installation.journal,separate_volume=separate,
                        database=dict(name=dbfile.name,**database),**identity,
                        scope='registered-db-cas-manifests',encrypted=False,
                        trust_requalification_required=True)
            raw=_bytes(record)
            require(len(raw)<=MAX_RECORD,'backup record bound')
            _space(dest,len(raw))
            partial=dest/'completion.partial'
            with _open_private(partial) as f: f.write(raw)
            durability.publish_backup(partial,dest/'completion.json')
            return record


def _verify_owned(dest,*,expected_digest=None):
    """Internal verifier under the existing backup owner."""
    path=dest/'completion.json'
    plain_path(path)
    with path.open('rb') as f: raw=f.read(MAX_RECORD+1)
    require(len(raw)<=MAX_RECORD,'backup record bound')
    if expected_digest is not None:
        require(hashlib.sha256(raw).hexdigest()==hash_name(expected_digest),'backup receipt mismatch')
    try: record=json.loads(raw)
    except (ValueError,RecursionError) as e: raise StorageError('invalid completion record') from e
    require(type(record) is dict and _bytes(record)==raw and record.get('schema')=='vl-backup/1',
            'invalid completion record')
    require(set(record)=={'schema','profile','version','source_journal','separate_volume','database','assets','manifests','scope','encrypted','trust_requalification_required'} and
            record['profile'] in runner.PROFILES and type(record['version']) is int and record['version']>=8 and
            record['source_journal'] in ('wal','delete') and type(record['separate_volume']) is bool and
            record['scope']=='registered-db-cas-manifests' and record['encrypted'] is False and
            record['trust_requalification_required'] is True,'backup record policy')
    require(type(record['database']) is dict and set(record['database'])=={'name','bytes','sha256'},'backup DB record')
    name=record['database']['name']
    require(type(name) is str and Path(name).name==name and name.endswith('.sqlite') and not any(c in name for c in '/\\:'),
            'invalid backup database name')
    require(set(p.name for p in dest.iterdir())=={MARKER,'completion.json','objects',name},
            'unexpected backup entry')
    dbfile=dest/name
    n=amount(record['database']['bytes'])
    require(_fingerprint(dbfile,min(MAX_BYTES,n))==dict(bytes=n,sha256=hash_name(record['database']['sha256'])),'backup database digest mismatch')
    expected=_read_identity(dbfile,record['profile'],record['version'])
    require(_bytes(expected)==_bytes({k:record[k] for k in ('assets','manifests')}),'backup ledger mismatch')
    total=sum(n for _,n in expected['assets'])
    require(n+total<=MAX_BYTES,'backup byte bound')
    objects=dest/'objects';plain_path(objects,directory=True)
    actual=set()
    for shard in objects.iterdir():
        plain_path(shard,directory=True)
        for p in shard.iterdir():
            plain_path(p);actual.add((shard.name,p.name))
            require(len(actual)<=100000,'backup object count')
    require(actual=={(h[:2],h) for h,_ in expected['assets']},'backup object inventory mismatch')
    for h,n in expected['assets']:
        require(_fingerprint(objects/h[:2]/h,n)==dict(bytes=n,sha256=h),'backup object digest mismatch')
    return record


def verify_backup(destination):
    """Re-open exact published bytes; no restore or trust authorization."""
    dest=Path(destination).absolute()
    with InstallationOwner(dest):
        return _verify_owned(dest)


def restore_candidate(backup,destination,*,expected_digest,policy,require_distinct_volume=True):
    """Recover a sealed candidate under a private parent owner.

    Fixed candidate subdirectory deliberately has no installation marker.
    No runtime admission, trust adoption, journal switch or active-root swap.
    Caller supplies the expected completion digest from a trusted record;
    the digest alone does not authenticate origin or prove freshness.
    """
    from dc02_connection_factory import Installation
    from storage_gc_audit import audit_owned
    source=Path(backup).absolute()
    with InstallationOwner(source):
        with InstallationOwner(Path(destination).absolute()):
            dest,separate=_target(source,destination,require_distinct_volume)
            require({p.name for p in dest.iterdir()}=={MARKER},'empty restore destination required')
            record=_verify_owned(source,expected_digest=hash_name(expected_digest))
            n=record['database']['bytes']
            total=sum(size for _,size in record['assets'])
            root=dest/'candidate'
            state=inventory(dest,db_name='candidate.sqlite')
            # Candidate has its own future layout; the parent is exclusively
            # owned. Apply the same category policy to planned candidate bytes.
            admit(policy,state.used,Bytes(),Bytes(db=n,cas=total,other=MAX_RECORD),free_bytes=state.free_bytes)
            _mkdir_private(root)
            dbfile=root/'candidate.sqlite'
            _copy(source/record['database']['name'],dbfile,n,record['database']['sha256'])
            cas=root/'cas'
            _mkdir_private(cas);objects=cas/'objects';_mkdir_private(objects);_mkdir_private(cas/'staging')
            for digest,size in record['assets']:
                folder=objects/digest[:2];_mkdir_private(folder,exist_ok=True)
                require(shutil.disk_usage(dest).free>=policy.reserve+size,'restore volume reserve')
                _copy(source/'objects'/digest[:2]/digest,folder/digest,size,digest)
            require(_bytes(_read_identity(dbfile,record['profile'],record['version']))==
                    _bytes({k:record[k] for k in ('assets','manifests')}),'restored ledger mismatch')
            installation=Installation(root,Path(dbfile.name),runner.APPLICATION_ID[record['profile']],record['version'],'delete')
            report=audit_owned(installation,dbfile)
            require(not (report['missing'] or report['size_mismatch'] or report['content_digest_mismatch'] or
                         report['unknown_entries'] or report['unregistered_observed']),'restore reconciliation mismatch')
            require(report['registered_protected']==sorted(d for d,_ in record['assets']),
                    'restored protection mismatch')
            receipt=dict(schema='vl-restore-candidate/1',backup_digest=expected_digest,
                         profile=record['profile'],version=record['version'],journal='delete',
                         separate_volume=separate,reconciliation_digest=report['observation_digest'],
                         blockers=report['blockers'],trust_requalification_required=True,
                         activation_authorized=False,delete_authorized=False,quota_release_authorized=False)
            raw=_bytes(receipt)
            require(len(raw)<=MAX_RECORD,'restore receipt bound')
            measured=inventory(root,db_name=dbfile.name)
            admit(policy,measured.used,Bytes(other=state.used.total()),Bytes(other=len(raw)),free_bytes=measured.free_bytes)
            if os.name=='posix':
                for p in objects.iterdir(): durability.sync_directory(p)
                for p in (objects,cas/'staging',cas,root): durability.sync_directory(p)
            partial=dest/'restore.partial'
            with _open_private(partial) as f:
                require(f.write(raw)==len(raw),'short restore receipt')
            durability.publish_backup(partial,dest/'restored.json')
            return receipt
