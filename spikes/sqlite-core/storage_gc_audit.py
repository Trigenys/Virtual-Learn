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

MAX_ROWS=100000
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


def audit(db,root,db_name,*,external_pins=()):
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
    for r,state in _rows(db,'SELECT release_id,state FROM installed_packs'):
        kind={'active':'active','superseded':'previous','verified':'verified'}.get(state)
        if kind is None: raise StorageError('unknown pack state')
        roots[kind].add(_hex(r,16))
    blockers={'external-pin-providers-unqualified','registered-assets-immutable'}
    for release, in _rows(db,'SELECT release_id FROM content_references'):
        if release is None: blockers.add('unresolved-content-reference')
        else: roots['work'].add(_hex(release,16))
    for release, in _rows(db,'SELECT c.release_id FROM run_execution_manifests m JOIN content_references c ON c.reference_id=m.content_reference_id'):
        if release is None: blockers.add('unresolved-replay-reference')
        else: roots['replay'].add(_hex(release,16))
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
                    physical[entry.name]=amount(p.stat().st_size)
    missing=sorted(registered.keys()-physical.keys())
    mismatched=sorted(h for h,n in registered.items() if h in physical and physical[h]!=n)
    if missing: blockers.add('missing-registered-object')
    if mismatched: blockers.add('size-mismatch')
    if unknown: blockers.add('unknown-CAS-layout')
    report=dict(roots={k:sorted(v) for k,v in roots.items()},
                reachable_releases=sorted(reached),
                reachable_assets=sorted(reachable),
                registered_protected=sorted(registered),
                registered_not_reached=sorted(registered.keys()-reachable),
                unregistered_observed=sorted(physical.keys()-registered.keys()),
                missing=missing,size_mismatch=mismatched,unknown_entries=unknown,
                logical_cas_bytes=observed.used.cas,
                blockers=sorted(blockers),complete=False,
                delete_authorized=False,quota_release_authorized=False)
    report['observation_digest']=hashlib.sha256(json.dumps(report,sort_keys=True,
        separators=(',',':')).encode()).hexdigest()
    return report


def audit_offline(installation,*,external_pins=()):
    """Existing owner, SQLite mode=ro, no GC SQL or filesystem writes."""
    from dc03_runtime import maintenance
    with maintenance(installation) as path:
        path=Path(path).absolute()
        root=Path(installation.root).absolute()
        if path.parent!=root:
            raise StorageError('invalid GC installation layout')
        plain_path(path)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,autocommit=True)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            try:
                return audit(db,root,path.name,external_pins=external_pins)
            finally:
                db.execute('ROLLBACK')
