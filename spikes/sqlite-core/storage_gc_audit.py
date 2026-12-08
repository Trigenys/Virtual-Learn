"""ST-10 conservative read-only candidate for the SQLite/CAS reference layout.

No deletion API, no migration, no authorization, no credit to storage quota.
Run offline under the existing installation owner. External pin coverage is
not yet proved; an unregistered object is only an observation.
"""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

from local_cas import StorageError, plain_path
from storage_inventory import inventory
from storage_quota import amount
from storage_gc_authors import scan_authors

MAX_ROWS=100000
MAX_BACKUPS=32
MAX_BACKUP_BYTES=64*1024*1024
MAX_CAS_HASH_BYTES=128*1024*1024
KINDS=frozenset(('active','previous','work','backup','replay','verified'))
HEX=re.compile(r'[0-9a-f]{64}')


@dataclass(frozen=True)
class Pin:
    kind: str
    release: bytes

    def __post_init__(self):
        if self.kind not in KINDS or type(self.release) is not bytes or len(self.release)!=16:
            raise StorageError('invalid release pin')


def _rows(db,sql):
    rows=db.execute(sql+' LIMIT '+str(MAX_ROWS+1)).fetchall()
    if len(rows)>MAX_ROWS:
        raise StorageError('GC reference scan bound')
    return rows


def _hex(value,size):
    if type(value) is not bytes or len(value)!=size:
        raise StorageError('invalid registry identity')
    return value.hex()


def _fingerprint(path,limit):
    plain_path(path)
    before=path.stat()
    if before.st_size>limit: raise StorageError('GC fingerprint byte bound')
    h=hashlib.sha256(); n=0
    with path.open('rb') as fd:
        while chunk:=fd.read(65536):
            n+=len(chunk)
            if n>limit: raise StorageError('GC fingerprint byte bound')
            h.update(chunk)
    after=path.stat()
    fields=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    if fields(before)!=fields(after) or n!=before.st_size:
        raise StorageError('GC file changed during observation')
    return dict(bytes=n,sha256=h.hexdigest())


def _backup_pins(root,db_name,profile):
    """Read actual plain DB06 backups, never open encrypted/unknown artifacts.

    Complete coverage is not claimed. A backup can contain references absent
    from the current DB; retain its registered digests independently.
    """
    import migration_runner as runner
    directory=root/'backups'
    releases=set()
    digests=set()
    evidence=[]
    blockers=set()
    total=0
    if not plain_path(directory,directory=True,missing=True):
        return releases,digests,evidence,blockers
    pattern=runner._backup_name(Path(db_name).stem)
    with os.scandir(directory) as scan:
        entries=[]
        for i,entry in enumerate(scan,1):
            if i>MAX_BACKUPS:
                raise StorageError('GC backup scan bound')
            entries.append(entry.name)
    for name in sorted(entries):
        p=directory/name
        match=pattern.fullmatch(name)
        if match is None or match[3] is not None:
            blockers.add('backup-artifact-unqualified')
            continue
        plain_path(p)
        n=amount(p.stat().st_size)
        total+=n
        if total>MAX_BACKUP_BYTES:
            raise StorageError('GC backup byte bound')
        if any(Path(str(p)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            blockers.add('backup-not-self-contained')
            continue
        try:
            with closing(sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True,autocommit=True)) as b:
                b.execute('PRAGMA query_only=ON')
                b.execute('BEGIN')
                _,version=runner.inspect(b,profile)
                if version!=int(match[1]) or not version:
                    raise StorageError('backup version mismatch')
                if b.execute('PRAGMA quick_check').fetchall()!=[('ok',)] or b.execute('PRAGMA foreign_key_check').fetchone():
                    raise StorageError('backup integrity')
                # Every content release and asset in a retained backup is a
                # conservative root, not just its formerly active versions.
                rs={_hex(r,16) for r, in _rows(b,'SELECT release_id FROM content_releases')}
                ds=set()
                if version>=7:
                    ds={_hex(h,32) for h, in _rows(b,'SELECT sha256 FROM asset_objects')}
                if b.execute('SELECT 1 FROM content_references WHERE release_id IS NULL LIMIT 1').fetchone():
                    blockers.add('backup-unresolved-content-reference')
                author_report=scan_authors(b,profile,version=version)
                blockers.update('backup-'+v for v in author_report['blockers'])
                releases.update(rs);digests.update(ds)
                evidence.append(dict(file=name,version=version,bytes=n,sha256=_fingerprint(p,n)['sha256'],
                                     releases=sorted(rs),assets=sorted(ds),authors=author_report))
        except (sqlite3.Error,ValueError,RuntimeError,OSError):
            blockers.add('backup-unreadable-or-unverified')
    return releases,digests,evidence,blockers


def audit(db,root,db_name,*,external_pins=(),profile=None):
    """Caller owns installation and read-only transaction; no mutations.

    Explicit external release pins are advisory inputs, not proof of complete
    backup/work/replay providers. Keep ALL registered assets protected under
    current migrations even if no known root reaches them.
    """
    if not db.in_transaction or db.execute('PRAGMA query_only').fetchone()!=(1,):
        raise StorageError('GC requires read-only snapshot')
    root=Path(root).absolute()
    observed=inventory(root,db_name=db_name)
    releases={_hex(r,16) for r, in _rows(db,'SELECT release_id FROM content_releases')}
    manifests={_hex(r,16) for r, in _rows(db,'SELECT release_id FROM pack_manifests')}
    registered={_hex(h,32):amount(n) for h,n in _rows(db,'SELECT sha256,byte_size FROM asset_objects')}
    roots={k:set() for k in sorted(KINDS)}
    provenance=[]
    if profile not in ('A','S','T'):
        raise StorageError('explicit GC database profile required')
    for installation_id,r,state in _rows(db,'SELECT installation_pack_id,release_id,state FROM installed_packs'):
        kind={'active':'active','superseded':'previous','verified':'verified'}.get(state)
        if kind is None: raise StorageError('unknown pack state')
        roots[kind].add(_hex(r,16))
        provenance.append((kind,'installed_packs',_hex(installation_id,16),_hex(r,16)))
    blockers={'external-pin-providers-unqualified','registered-assets-immutable'}
    for reference,release in _rows(db,'SELECT reference_id,release_id FROM content_references'):
        if release is None: blockers.add('unresolved-content-reference')
        else:
            roots['work'].add(_hex(release,16))
            provenance.append(('work','content_references',_hex(reference,16),_hex(release,16)))
    if profile in ('A','S'):
        for reference,release in _rows(db,'SELECT m.manifest_id,c.release_id FROM run_execution_manifests m LEFT JOIN content_references c ON c.reference_id=m.content_reference_id'):
            if release is None: blockers.add('unresolved-replay-reference')
            else:
                roots['replay'].add(_hex(release,16))
                provenance.append(('replay','run_execution_manifests',_hex(reference,16),_hex(release,16)))
    else:
        blockers.add('teacher-received-replay-provider-unqualified')
    author_report=scan_authors(db,profile)
    roots['work'].update(author_report['roots'])
    blockers.update(author_report['blockers'])
    backup_releases,backup_assets,backup_evidence,backup_blockers=_backup_pins(root,db_name,profile)
    roots['backup'].update(backup_releases)
    blockers.update(backup_blockers)
    for i,pin in enumerate(external_pins,1):
        if i>MAX_ROWS or type(pin) is not Pin: raise StorageError('invalid external pins')
        roots[pin.kind].add(pin.release.hex())
    deps={}
    for release,dep in _rows(db,'SELECT release_id,dependency_release_id FROM pack_dependencies'):
        a,b=_hex(release,16),_hex(dep,16)
        if a not in manifests or b not in manifests: blockers.add('unresolved-dependency')
        deps.setdefault(a,set()).add(b)
    assets={}
    for release,h in _rows(db,'SELECT release_id,asset_digest FROM pack_asset_references'):
        a,b=_hex(release,16),_hex(h,32)
        if a not in releases or b not in registered: blockers.add('unresolved-asset-reference')
        assets.setdefault(a,set()).add(b)
    reached=set()
    pending=list(set().union(*roots.values()))
    while pending:
        r=pending.pop()
        if r in reached: continue
        if r not in manifests or r not in releases:
            blockers.add('unresolved-release-pin')
            continue
        reached.add(r)
        pending.extend(deps.get(r,()))
    reachable=set().union(*(assets.get(r,set()) for r in reached))
    cas=root/'cas'
    objects=cas/'objects'
    plain_path(cas,directory=True)
    plain_path(objects,directory=True)
    physical={}
    fingerprints={}
    hashed=0
    unknown=0
    count=0
    with os.scandir(objects) as shards:
        for shard in shards:
            count+=1
            if count>MAX_ROWS: raise StorageError('GC filesystem bound')
            if not re.fullmatch(r'[0-9a-f]{2}',shard.name):
                unknown+=1
                continue
            plain_path(Path(shard.path),directory=True)
            with os.scandir(shard.path) as entries:
                for entry in entries:
                    count+=1
                    if count>MAX_ROWS: raise StorageError('GC filesystem bound')
                    if not HEX.fullmatch(entry.name) or not entry.name.startswith(shard.name):
                        unknown+=1
                        continue
                    p=Path(entry.path)
                    plain_path(p)
                    observation=_fingerprint(p,MAX_CAS_HASH_BYTES-hashed)
                    hashed+=observation['bytes']
                    physical[entry.name]=observation['bytes']
                    fingerprints[entry.name]=observation['sha256']
    missing=sorted(registered.keys()-physical.keys())
    if backup_assets-physical.keys(): blockers.add('missing-backup-protected-object')
    mismatched=sorted(h for h,n in registered.items() if h in physical and physical[h]!=n)
    if missing: blockers.add('missing-registered-object')
    if mismatched: blockers.add('size-mismatch')
    corrupt=sorted(h for h,v in fingerprints.items() if h!=v)
    if corrupt: blockers.add('CAS-content-digest-mismatch')
    if unknown: blockers.add('unknown-CAS-layout')
    report=dict(roots={k:sorted(v) for k,v in roots.items()},
                reachable_releases=sorted(reached),
                reachable_assets=sorted(reachable),
                registered_protected=sorted(registered),
                backup_protected_assets=sorted(backup_assets),
                backup_evidence=backup_evidence,
                durable_pin_sources=sorted(provenance),
                reference_authors=author_report,
                registered_not_reached=sorted(registered.keys()-reachable),
                unregistered_observed=sorted(physical.keys()-registered.keys()),
                protected_assets=sorted(set(registered)|backup_assets|reachable),
                missing=missing,size_mismatch=mismatched,unknown_entries=unknown,
                content_digest_mismatch=corrupt,physical_fingerprints=sorted((h,physical[h],v) for h,v in fingerprints.items()),
                dependency_edges=sorted((a,b) for a,ds in deps.items() for b in ds),
                asset_edges=sorted((a,b) for a,ds in assets.items() for b in ds),
                logical_cas_bytes=observed.used.cas,
                blockers=sorted(blockers),complete=False,
                delete_authorized=False,quota_release_authorized=False)
    report['observation_digest']=hashlib.sha256(json.dumps(report,sort_keys=True,
        separators=(',',':')).encode()).hexdigest()
    return report


def audit_owned(installation,path,*,external_pins=()):
    """Internal observation; caller already holds DC03 maintenance owner."""
    path=Path(path).absolute()
    root=Path(installation.root).absolute()
    if path.parent!=root or path!=Path(installation.path()).absolute():
        raise StorageError('invalid GC installation layout')
    plain_path(path)
    import migration_runner as runner
    profile=next((k for k,v in runner.APPLICATION_ID.items() if v==installation.application_id),None)
    if profile is None: raise StorageError('unknown installation profile')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,autocommit=True)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        try:
            _,version=runner.inspect(db,profile)
            if version!=installation.version or version<8:
                raise StorageError('GC requires current pack registry schema')
            return audit(db,root,path.name,external_pins=external_pins,profile=profile)
        finally:
            db.execute('ROLLBACK')


def audit_offline(installation,*,external_pins=()):
    """Existing owner, SQLite mode=ro, no GC SQL or filesystem writes."""
    from dc03_runtime import maintenance
    with maintenance(installation) as path:
        return audit_owned(installation,path,external_pins=external_pins)
