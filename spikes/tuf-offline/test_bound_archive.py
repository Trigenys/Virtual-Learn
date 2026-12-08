"""ST-07 strict variant admission: real signed fixture, both trust implementations."""
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
CORE=Path(os.environ['VL_ST07_COMPOSED_CORE']).resolve(strict=True) if 'VL_ST07_COMPOSED_CORE' in os.environ else HERE.parent/'sqlite-core'
sys.path.insert(0,str(CORE))
from local_cas import LocalCAS,StorageError
from pack_archive import ArchiveIdentity
from storage_quota import Bytes, Quota
from storage_admission import ZipQuota, PackWriteAdmission
from tholos_candidate import TholosLabBridge
from trusted_pack_session import TrustSession,TrustedPacks
from continuity_session import ContinuityTrustSession
from trust_continuity import Journal
from test_nv_binding import MemoryAnchor

def sha(b): return hashlib.sha256(b).hexdigest()
def decode(m): return {k:base64.b64decode(v,validate=True) for k,v in m.items()}

def build(raw,reverse=False):
    data=b'asset'
    entries=[('manifest.json',raw),('assets/'+sha(data),data)]
    if reverse: entries.reverse()
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name,value in entries:
            z.writestr(zipfile.ZipInfo(name,date_time=(2020,1,1,0,0,0)),value)
    return out.getvalue()

def build_tholos(raw, extra=False):
    with tempfile.TemporaryDirectory() as work:
        root=Path(work); src=root/'src'; src.mkdir(); (src/'assets').mkdir()
        (src/'manifest.json').write_bytes(raw)
        (src/'assets'/sha(b'asset')).write_bytes(b'asset')
        if extra: (src/'assets'/sha(b'extra')).write_bytes(b'extra')
        out=root/'fixture.tholos'
        subprocess.run([os.environ['VL_THOLOS_WRITER'],'pack',str(src),str(out),'--parity','0'],
                       check=True,timeout=30,stdout=subprocess.DEVNULL)
        return out.read_bytes()

def reject(fn):
    try: fn()
    except StorageError: return
    raise AssertionError('expected rejection')

def exercise(root,trust,f):
    root.mkdir()
    raw=base64.b64decode(f['base'],validate=True)
    archive=base64.b64decode(f['archive'],validate=True)
    tholos=f.get('format')=='tholos-v1'
    repack=base64.b64decode(f['extra'],validate=True) if tholos else build(raw,True)
    assert sha(archive)!=sha(repack)
    if not tholos: assert len(archive)==len(repack)
    exact=ArchiveIdentity(sha(archive),len(archive))
    other=ArchiveIdentity(sha(repack),len(repack))
    unsigned,approved,revoked=(decode(f[k]) for k in ('unsigned','approved','revoked'))
    path=root/'candidate.zip'
    path.write_bytes(archive)
    with sqlite3.connect(root/'packs.db',cached_statements=0) as db:
        db.execute('PRAGMA foreign_keys=ON');db.execute('PRAGMA recursive_triggers=ON')
        ddl=(CORE/'001_autonomous_core.sql').read_text()
        match=re.search(r'CREATE TABLE content_releases \([\s\S]*?\) STRICT;',ddl)
        for script in (match.group(),*((CORE/n).read_text() for n in ('013_asset_registry.sql','014_pack_lifecycle.sql'))): db.executescript(script)
        cas=LocalCAS(root/'cas')
        packs=TrustedPacks(db,cas,'win-x64',trust)
        def attempt(meta,identity,quota=None):
            with path.open('rb') as source:
                if tholos:
                    return packs.import_tholos_lab(source,raw,meta,1,identity,
                        TholosLabBridge(Path(os.environ['VL_THOLOS_BRIDGE'])))
                return packs.import_bound_archive(source,raw,meta,1,identity,quota=quota)
        def empty():
            assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)
            assert not list(cas.staging.iterdir()) and not list(cas.objects.rglob(sha(b'asset')))
        stage_name='trusted_pack_session.stage_tholos_candidate' if tholos else 'trusted_pack_session.stage_pack'
        with patch(stage_name,side_effect=AssertionError('unauthorized parser invocation')) as parser:
            reject(lambda:attempt(unsigned,exact))
            if not tholos: reject(lambda:attempt(approved,other))
            reject(lambda:attempt(approved,None))
            parser.assert_not_called()
        empty()
        if tholos:
            path.write_bytes(repack)
            reject(lambda:attempt(decode(f['extraApproved']),other))
            empty()
        path.write_bytes(repack)
        parser_name='tholos_candidate.TholosLabBridge.run' if tholos else 'pack_archive._canonical_layout'
        with patch(parser_name,side_effect=AssertionError('wrong physical bytes reached parser')) as parser:
            reject(lambda:attempt(approved,exact))
            parser.assert_not_called()
        empty()
        path.write_bytes(archive)
        quota=None
        if not tholos:
            mib=1024*1024
            caps=Bytes(db=64*mib,wal=64*mib,journal=64*mib,cas=64*mib,
                       staging=64*mib,cache=64*mib,backups=64*mib,other=64*mib)
            allowance=Bytes(db=mib,wal=mib,journal=mib)
            tiny=ZipQuota(Quota(caps,1,64*mib),allowance)
            with patch(stage_name,side_effect=AssertionError('quota refusal reached staging')) as parser:
                reject(lambda:attempt(approved,exact,tiny))
                parser.assert_not_called()
            empty()
            quota=ZipQuota(Quota(caps,128*mib,64*mib),allowance)
            with patch('storage_admission.ZipAdmission.before_cas',side_effect=StorageError('injected quota refusal')):
                reject(lambda:attempt(approved,exact,quota))
            empty()
        # Timed positive import, not setup or prior negative cases.
        # Only the dedicated lab job opts in to the sampling dependency.
        report_dir=os.environ.get('VL_SIGNED_REPORT_DIR')
        if report_dir:
            sys.path.insert(0,str(HERE.parent/'tholos-bridge'))
            from tree_sampler import TreeSampler
            with TreeSampler() as sampler:
                started=time.perf_counter_ns()
                release=attempt(approved,exact,quota)
                import_ns=time.perf_counter_ns()-started
            result=dict(schema='vl-st07-signed-import/1',format='tholos-v1' if tholos else 'zip32',
                        trust_adapter=type(trust).__name__,archive_bytes=len(archive),
                        manifest_sha256=sha(raw),import_wall_ns=import_ns,
                        stage='verified',**sampler.result())
            out=Path(report_dir)/(result['format']+'-'+result['trust_adapter']+'.json')
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(json.dumps(result,sort_keys=True)+'\n',encoding='utf-8')
            print('SIGNED_IMPORT',json.dumps(result,sort_keys=True))
        else:
            release=attempt(approved,exact,quota)
        assert attempt(approved,exact,quota)==release
        assert db.execute('SELECT state FROM installed_packs').fetchone()==('verified',)
        if not tholos:
            # Exercise the fixed-policy mode with a second private DB/CAS and the
            # same still-approved trust metadata, before the revocation campaign.
            managed=root/'managed';managed.mkdir()
            with sqlite3.connect(managed/'packs.db',cached_statements=0) as md:
                md.execute('PRAGMA foreign_keys=ON');md.execute('PRAGMA recursive_triggers=ON')
                for script in (match.group(),*((CORE/n).read_text() for n in ('013_asset_registry.sql','014_pack_lifecycle.sql'))):
                    md.executescript(script)
                mc=LocalCAS(managed/'cas')
                policy=ZipQuota(Quota(Bytes(db=64*mib,wal=64*mib,journal=64*mib,cas=16,
                    staging=64*mib,cache=64*mib,backups=64*mib,other=64*mib),128*mib,64*mib),allowance)
                mp=TrustedPacks(md,mc,'win-x64',trust,storage_quota=policy)
                with patch('trusted_pack_session.stage_pack',side_effect=AssertionError('unmanaged path reached parser')) as parser:
                    reject(lambda:mp.import_archive(io.BytesIO(archive),raw,approved,1))
                    reject(lambda:mp.import_bound_archive(io.BytesIO(archive),raw,approved,1,exact,quota=quota))
                    parser.assert_not_called()
                with patch('trusted_pack_session.stage_pack',side_effect=AssertionError('refused import reached parser')) as parser:
                    with patch.object(PackWriteAdmission,'before',side_effect=StorageError('injected quota refusal')):
                        reject(lambda:mp.import_bound_archive(io.BytesIO(archive),raw,approved,1,exact))
                    parser.assert_not_called()
                assert md.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)
                assert not list(mc.staging.iterdir())
                with patch.object(mc,'put',side_effect=AssertionError('refused CAS reached writer')) as put:
                    reject(lambda:mp.put_asset(io.BytesIO(b'x'*17),sha(b'x'*17),17))
                    put.assert_not_called()
                assert not list(mc.staging.iterdir())
                assert mp.put_asset(io.BytesIO(b'asset'),sha(b'asset'),5).read_bytes()==b'asset'
                with patch.object(PackWriteAdmission,'before_commit',side_effect=StorageError('injected commit refusal')):
                    reject(lambda:mp.stage(raw,approved,1))
                assert md.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)
                mid=mp.stage(raw,approved,1)
                with path.open('rb') as source:
                    assert mp.import_bound_archive(source,raw,approved,1,exact)==mid
                with patch.object(PackWriteAdmission,'before_commit',side_effect=StorageError('injected commit refusal')):
                    reject(lambda:mp.activate(mid,approved,2))
                assert md.execute('SELECT state FROM installed_packs').fetchone()==('verified',)
                mp.activate(mid,approved,2)
                assert md.execute('SELECT state FROM installed_packs').fetchone()==('active',)
                assert md.execute('PRAGMA integrity_check').fetchone()==('ok',)
                assert md.execute('PRAGMA foreign_key_check').fetchall()==[]
                assert not list(mc.staging.iterdir())
                reject(lambda:mp.quarantine_archive_residue('missing',{},'fixture'))
            print('PASS fixed quota: refused legacy/override, signed preflight, CAS, stage/activation rollback, integrity')
        with patch(stage_name,side_effect=AssertionError('revoked parser invocation')) as parser:
            reject(lambda:attempt(revoked,exact))
            reject(lambda:attempt(approved,exact))
            parser.assert_not_called()
        assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(1,)
        assert cas.verify(sha(b'asset'),5).read_bytes()==b'asset'

def exercise_composed(root,trust,f):
    """Reuse the real signed fixture through the DC03 writer, not a new trust adapter."""
    from contextlib import closing
    from dc02_connection_factory import Installation,ReferenceFactory
    from dc03_owner import InstallationOwner,MARKER
    from dc03_runtime import RuntimeConnections
    from dc03_test_fixtures import prepare_private_fixture
    from storage_dc03_bridge import PackWriter
    from dc03_storage_integration_test import POLICY,GROWTH,LIMITS
    import migration_runner as runner
    journal=os.environ['VL_ST07_COMPOSED_JOURNAL']
    assert journal in ('wal','delete') and f.get('format','zip32')=='zip32'
    root.mkdir(mode=0o700 if os.name=='posix' else 0o777)
    root=root.resolve()
    prepare_private_fixture(root)
    marker=root/MARKER
    marker.write_bytes(b'0');marker.chmod(0o600)
    dbfile=root/'candidate.sqlite'
    raw=base64.b64decode(f['base'],validate=True)
    data=base64.b64decode(f['archive'],validate=True)
    path=root/'candidate.zip'
    path.write_bytes(data)
    exact=ArchiveIdentity(sha(data),len(data))
    unsigned,approved,revoked=(decode(f[k]) for k in ('unsigned','approved','revoked'))
    with InstallationOwner(root):
        migrated=runner.migrate(dbfile,'A',app_version='st07-composed',journal_mode=journal)
        LocalCAS(root/'cas')
    install=Installation(root,Path(dbfile.name),runner.APPLICATION_ID['A'],migrated['to'],journal)
    pool=RuntimeConnections(ReferenceFactory(install),**LIMITS)
    try:
        writer=PackWriter(pool,quota=ZipQuota(POLICY,GROWTH),trust=trust,platform='win-x64')
        def attempt(meta):
            return writer.import_bound_archive(path,raw,meta,1,exact,size=16384).result(45)
        def states():
            return pool.read(lambda db:db.execute('SELECT state FROM installed_packs').fetchall())
        reject(lambda:attempt(unsigned))
        assert states()==[] and not list((root/'cas'/'staging').iterdir())
        release=attempt(approved)
        assert states()==[('verified',)]
        assert attempt(approved)==release
        writer.activate(release,approved,2,size=16384).result(45)
        assert states()==[('active',)]
        reject(lambda:attempt(revoked))
        reject(lambda:attempt(approved))
        assert states()==[('active',)]
        assert (root/'cas'/'objects'/sha(b'asset')[:2]/sha(b'asset')).read_bytes()==b'asset'
        assert not list((root/'cas'/'staging').iterdir())
    finally:
        assert pool.close(45)
    with closing(sqlite3.connect(dbfile)) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert db.execute('SELECT state FROM installed_packs').fetchall()==[('active',)]
    print('VL_ST07_SIGNED_COMPOSED_PASS',type(trust).__name__,journal,
          'unsigned=refused','activation=ok','revoked=refused','rollback=refused',flush=True)


def main():
    if sys.argv[1] in ('build','build-tholos','build-tholos-extra'):
        raw=base64.b64decode(sys.stdin.read(),validate=True)
        data=build(raw) if sys.argv[1]=='build' else build_tholos(raw,sys.argv[1]=='build-tholos-extra')
        print(base64.b64encode(data).decode())
        return
    f=json.load(sys.stdin);root=Path(f['dir'])
    legacy=TrustSession(f['node'],HERE/'trust_session.cjs',os.environ['TUF_MODULE'],f['cache'],f['anchorPath'],f['identity'])
    campaign=exercise_composed if 'VL_ST07_COMPOSED_CORE' in os.environ else exercise
    campaign(root/'legacy-bound',legacy,f)
    journal=Journal(root/'bound-journal.sqlite',MemoryAnchor(),'fixture-device','fixture-repo','fixture-epoch')
    journal.bootstrap(decode(f['initial']),f['clock'])
    anchored=ContinuityTrustSession(f['node'],os.environ['TUF_MODULE'],journal)
    campaign(root/'anchored-bound',anchored,f)
    print('PASS both trust adapters: missing, wrong, valid, repacked, revoked and rollback variants')

if __name__=='__main__': main()
