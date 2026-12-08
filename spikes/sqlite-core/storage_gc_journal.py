"""Non-authorizing ST10 observation journal, one bounded current record.

Only trusted maintenance caller. Same owner as CAS/DB06; no purge API.
A resumed or previously checked observation never authorizes a mutation.
"""
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile
import uuid

from dc03_runtime import maintenance
from local_cas import StorageError, plain_path, hash_name
from storage_gc_audit import audit_owned
from storage_quota import Bytes, Quota, admit
from storage_inventory import inventory

MAX_RECORD=65536
MAX_JOURNAL_ENTRIES=32
TEMP_NAME=re.compile(r'\.observation-[a-z0-9_]{8}')
SCHEMA='vl-gc-observation/1'


def _raw(record):
    return json.dumps(record,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def _seal(record):
    return dict(record,checksum=hashlib.sha256(_raw(record)).hexdigest())


def _scope(installation,path):
    root=Path(installation.root).absolute()
    info=root.stat()
    db=path.stat()
    return dict(root=str(root),root_device=info.st_dev,root_inode=info.st_ino,
                db=path.name,db_device=db.st_dev,db_inode=db.st_ino,
                profile=installation.application_id,version=installation.version,
                journal=installation.journal)


def _path(root):
    directory=root/'gc-audit'
    plain_path(directory,directory=True)
    return directory/'current.json'


def _load(path):
    if not plain_path(path,missing=True): return None
    with path.open('rb') as fd:
        raw=fd.read(MAX_RECORD+1)
    if len(raw)>MAX_RECORD: raise StorageError('GC journal bound')
    try:
        record=json.loads(raw)
        if type(record) is not dict or set(record)!={
            'schema','plan_id','scope','observed','current','state','delete_authorized',
            'quota_release_authorized','checksum'}:
            raise ValueError('record fields')
        checksum=record.pop('checksum')
        hash_name(checksum)
        if _seal(record)['checksum']!=checksum or _raw(dict(record,checksum=checksum))!=raw:
            raise ValueError('record checksum')
        if (record['schema']!=SCHEMA or uuid.UUID(record['plan_id']).hex!=record['plan_id']
                or record['state'] not in ('observed','unchanged','stale')
                or record['delete_authorized'] is not False
                or record['quota_release_authorized'] is not False):
            raise ValueError('record policy')
        hash_name(record['observed']);hash_name(record['current'])
        return dict(record,checksum=checksum)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as e:
        raise StorageError('invalid GC journal; retain for diagnosis') from e


def _save(path,record,installation,policy):
    if type(policy) is not Quota: raise StorageError('explicit journal quota required')
    root=Path(installation.root).absolute()
    raw=_raw(_seal(record))
    if len(raw)>MAX_RECORD: raise StorageError('GC journal bound')
    def preflight(growth):
        state=inventory(root,db_name=Path(installation.path()).name)
        admit(policy,state.used,Bytes(),Bytes(other=growth),free_bytes=state.free_bytes)
    preflight(len(raw))
    fd,tmp=tempfile.mkstemp(prefix='.observation-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            if out.write(raw)!=len(raw): raise StorageError('short GC journal write')
            out.flush();os.fsync(out.fileno())
        preflight(0)
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return _seal(record)


def observe(installation,*,policy,external_pins=()):
    """New explicit observation; replaces prior valid diagnostic record only."""
    with maintenance(installation) as dbpath:
        dbpath=Path(dbpath).absolute()
        path=_path(Path(installation.root))
        _load(path)  # corrupt existing evidence is not silently overwritten
        report=audit_owned(installation,dbpath,external_pins=external_pins)
        digest=report['observation_digest']
        record=dict(schema=SCHEMA,plan_id=uuid.uuid4().hex,scope=_scope(installation,dbpath),
                    observed=digest,current=digest,state='observed',
                    delete_authorized=False,quota_release_authorized=False)
        return _save(path,record,installation,policy)


def resume(installation,*,policy,plan_id,external_pins=()):
    """Always scan again under owner, even for an already resumed record.

    Stale is sticky for one plan, including a change subsequently reverted.
    Missing/invalid state or mismatched installation/plan refuses.
    """
    with maintenance(installation) as dbpath:
        dbpath=Path(dbpath).absolute()
        path=_path(Path(installation.root))
        record=_load(path)
        if record is None or record['plan_id']!=plan_id or record['scope']!=_scope(installation,dbpath):
            raise StorageError('GC observation identity mismatch')
        report=audit_owned(installation,dbpath,external_pins=external_pins)
        digest=report['observation_digest']
        current=dict(record)
        current.pop('checksum')
        current['current']=digest
        current['state']='stale' if record['state']=='stale' or digest!=record['observed'] else 'unchanged'
        return _save(path,current,installation,policy)


def _residues(directory):
    """Observe bounded abandoned journal files, never promote or unlink them."""
    result=[]
    unknown=[]
    with os.scandir(directory) as scan:
        for i,entry in enumerate(scan,1):
            if i>MAX_JOURNAL_ENTRIES:
                raise StorageError('GC journal directory bound')
            if entry.name=='current.json':
                continue
            if not TEMP_NAME.fullmatch(entry.name):
                unknown.append(entry.name)
                continue
            path=Path(entry.path)
            plain_path(path)
            with path.open('rb') as fd:
                raw=fd.read(MAX_RECORD+1)
            if len(raw)>MAX_RECORD:
                raise StorageError('GC journal residue bound')
            result.append(dict(name=entry.name,bytes=len(raw),
                               sha256=hashlib.sha256(raw).hexdigest()))
    return dict(abandoned=sorted(result,key=lambda r:r['name']),
                unknown=sorted(unknown))


def reconcile(installation,*,policy,plan_id,external_pins=()):
    """Resume published record, report residues without trusting their contents.

    The published current.json is the only resumable record. A missing or
    invalid current record fails closed, even with a complete-looking temp.
    No unlink, promotion, quota credit or deletion authority is provided.
    """
    with maintenance(installation) as dbpath:
        dbpath=Path(dbpath).absolute()
        path=_path(Path(installation.root))
        record=_load(path)
        if record is None or record['plan_id']!=plan_id or record['scope']!=_scope(installation,dbpath):
            raise StorageError('GC observation identity mismatch')
        residues=_residues(path.parent)
        report=audit_owned(installation,dbpath,external_pins=external_pins)
        digest=report['observation_digest']
        current=dict(record)
        current.pop('checksum')
        current['current']=digest
        current['state']='stale' if record['state']=='stale' or digest!=record['observed'] else 'unchanged'
        saved=_save(path,current,installation,policy)
        return dict(record=saved,residues=residues,
                    blockers=sorted(set(report['blockers'])|{'purge-not-authorized'}|
                        ({'unreconciled-journal-residues'} if residues['abandoned'] or residues['unknown'] else set())),
                    complete=False,delete_authorized=False,quota_release_authorized=False)


def assess_purge(installation,*,plan_id,digest,external_pins=()):
    """Diagnostic denial only. No deletion capability or caller override."""
    hash_name(digest)
    with maintenance(installation) as dbpath:
        dbpath=Path(dbpath).absolute()
        path=_path(Path(installation.root))
        record=_load(path)
        if record is None or record['plan_id']!=plan_id or record['scope']!=_scope(installation,dbpath):
            raise StorageError('GC observation identity mismatch')
        report=audit_owned(installation,dbpath,external_pins=external_pins)
        residues=_residues(path.parent)
        blockers=set(report['blockers'])|{'purge-not-authorized','reference-coverage-incomplete'}
        if record['state']=='stale' or report['observation_digest']!=record['observed']:
            blockers.add('stale-observation')
        if digest in report['protected_assets']:
            blockers.add('protected-asset')
        if digest not in report['unregistered_observed']:
            blockers.add('not-an-unregistered-observation')
        if digest in report['content_digest_mismatch']:
            blockers.add('CAS-content-digest-mismatch')
        if residues['abandoned'] or residues['unknown']:
            blockers.add('unreconciled-journal-residues')
        return dict(plan_id=plan_id,digest=digest,blockers=sorted(blockers),
                    complete=False,delete_authorized=False,quota_release_authorized=False)
