"""Synthetic signed GLB admission through the existing guarded archive path."""
import base64
import io
from unittest.mock import patch
import hashlib
import json
import re
import sqlite3
import sys
import zipfile
from pathlib import Path
from qualify import model, reference

HERE=Path(__file__).resolve().parent
CORE=HERE.parent/'sqlite-core'
TUF=HERE.parent/'tuf-offline'
sys.path[:0]=[str(CORE),str(TUF)]
from local_cas import LocalCAS,StorageError
from trusted_pack_session import TrustedPacks,TrustSession

def fixtures():
    return [model(), model(indices=(0,1,3)), b'not a GLB', model(change=lambda d:d['asset'].update(generator='mislabel-fixture'))]

def main():
    if sys.argv[1]=='fixtures':
        print(json.dumps([base64.b64encode(x).decode() for x in fixtures()]))
        return
    f=json.load(sys.stdin)
    root=Path(f['dir'])
    db=sqlite3.connect(root/'packs.db',cached_statements=0)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    ddl=(CORE/'001_autonomous_core.sql').read_text()
    match=re.search(r'CREATE TABLE content_releases \([\s\S]*?\) STRICT;',ddl)
    assert match
    for sql in (match.group(),*((CORE/n).read_text() for n in ('013_asset_registry.sql','014_pack_lifecycle.sql'))):
        db.executescript(sql)
    cas=LocalCAS(root/'cas')
    import os
    trust=TrustSession(f['node'],TUF/'trust_session.cjs',os.environ['TUF_MODULE'],f['cache'],f['anchorPath'],f['identity'])
    manifests=list(map(base64.b64decode,f['manifests']))
    assets=list(map(base64.b64decode,f['assets']))
    metadata={k:base64.b64decode(v) for k,v in f['metadata'].items()}
    calls=[]
    def validator(raw):
        calls.append(hashlib.sha256(raw).hexdigest())
        report=reference(raw)
        return report['errors']==0 and report['warnings']==0
    packs=TrustedPacks(db,cas,'win-x64',trust)
    def import_one(i):
        raw,asset=manifests[i],assets[i]
        h=hashlib.sha256(asset).hexdigest()
        archive=root/'candidate.zip'
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('manifest.json',raw)
            z.writestr('assets/'+h,asset)
        with archive.open('rb') as source:
            return packs.import_archive(source,raw,metadata,1)
    def reject(i,reason):
        try:import_one(i)
        except StorageError as e:assert reason in str(e),str(e)
        else:raise AssertionError('unexpected admission')
        assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)
        assert not list(cas.objects.rglob(hashlib.sha256(assets[i]).hexdigest()))
        assert not list(cas.staging.iterdir())
    reject(0,'validator unavailable')
    packs.glb_validator=validator
    reject(1,'reference rejected')
    reject(2,'GLB file bounds')
    reject(3,'mislabeled GLB')
    assert calls==[hashlib.sha256(assets[1]).hexdigest()]
    # Legacy raw asset ingestion may leave an unregistered CAS object, but
    # direct signed staging cannot register it without the same media gate.
    bad=assets[1]; bad_hash=hashlib.sha256(bad).hexdigest()
    packs.put_asset(io.BytesIO(bad),bad_hash,len(bad))
    try:packs.stage(manifests[1],metadata,1)
    except StorageError as e:assert 'reference rejected' in str(e),str(e)
    else:raise AssertionError('direct stage bypass')
    assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)
    before=len(calls)
    with patch('trusted_pack_session.GLB_MAX_CHECKS',1):
        try:import_one(0)
        except StorageError as e:assert 'operation budget' in str(e),str(e)
        else:raise AssertionError('GLB aggregate budget bypass')
    assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)
    # The already verified CAS bytes may remain after the rejected SQL stage.
    assert not list(cas.staging.iterdir())
    before=len(calls)
    release=import_one(0)
    assert len(calls)==before+1 # staged and CAS paths reuse only exact bytes
    assert import_one(0)==release
    assert len(calls)==before+2 # no cross-operation reuse
    assert db.execute('SELECT state FROM installed_packs').fetchall()==[('verified',)]
    # A staged release cannot activate (even on retry) without the validator.
    packs.glb_validator=None
    try:packs.activate(release,metadata,2)
    except StorageError as e:assert 'validator unavailable' in str(e),str(e)
    else:raise AssertionError('activation bypass')
    assert db.execute('SELECT state FROM installed_packs').fetchall()==[('verified',)]
    packs.glb_validator=validator
    packs.activate(release,metadata,2)
    assert db.execute('SELECT state FROM installed_packs').fetchall()==[('active',)]
    packs.glb_validator=None
    try:packs.activate(release,metadata,3)
    except StorageError as e:assert 'validator unavailable' in str(e),str(e)
    else:raise AssertionError('active retry bypass')
    assert db.execute('SELECT state FROM installed_packs').fetchall()==[('active',)]
    assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert cas.verify(hashlib.sha256(assets[0]).hexdigest(),len(assets[0])).read_bytes()==assets[0]
    # Signed dependent containing no GLB of its own must still validate closure.
    dependent=base64.b64decode(f['dependent'])
    probe=b'dependency-probe'
    ph=hashlib.sha256(probe).hexdigest()
    archive=root/'dependent.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json',dependent)
        z.writestr('assets/'+ph,probe)
    def import_dependent():
        with archive.open('rb') as source:
            return packs.import_archive(source,dependent,metadata,3)
    try:import_dependent()
    except StorageError as e:assert 'validator unavailable' in str(e),str(e)
    else:raise AssertionError('dependency media gate bypass')
    assert not list(cas.objects.rglob(ph))
    assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(1,)
    packs.glb_validator=validator
    before=len(calls)
    dependent_release=import_dependent()
    assert len(calls)==before+1
    assert db.execute('SELECT state FROM installed_packs WHERE release_id=?',(dependent_release,)).fetchone()==('verified',)
    assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    db.close()
    print('PASS signed GLB admission: missing validator, invalid geometry structure, malformed file rejected; valid signed asset staged once')
if __name__=='__main__':main()
