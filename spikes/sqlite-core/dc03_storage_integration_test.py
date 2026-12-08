"""Explicit composed-checkout gate (ST-08 + DC-03 #85 + DB-06 #100).

Not auto-discovered on any one uncomposed branch. Run with the selected
reference modules on PYTHONPATH after reviewing the dependency composition.
"""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import perf_counter_ns, monotonic, sleep
from pathlib import Path
import sqlite3
import hashlib
import errno
import os
import subprocess
import sys
import json
import zipfile
import tempfile
import unittest
from unittest.mock import patch

import migration_runner as runner
from dc02_connection_factory import Installation, ReferenceFactory
from dc03_connections import Busy
from dc03_owner import InstallationOwner, MARKER
from dc03_runtime import RuntimeConnections, DiskPressure
from dc03_test_fixtures import prepare_private_fixture
from local_cas import StorageError, LocalCAS
from storage_dc03_bridge import submit_sql, migrate_owned, PackWriter, CacheWriter, recover_cache_offline
from derived_cache import CacheKey, HEADER
from storage_admission import ZipQuota, PackWriteAdmission
from pack_archive import ArchiveIdentity
from trusted_pack_session import TrustedPacks
from dc02_connection_factory import authorize
from storage_quota import Bytes, Quota

MIB=1024**2
CAPS=Bytes(**{n:64*MIB for n in vars(Bytes())})
POLICY=Quota(CAPS,128*MIB,4096)
GROWTH=Bytes(db=MIB,wal=MIB,journal=MIB)
LIMITS=dict(reserve_bytes=4096,wal_notice_bytes=1,max_queue_age=5,
            checkpoint_interval=1,reader_budget=5,max_jobs=4,max_bytes=65536,max_readers=1)


def disposable_fault_volume():
    """Only the dedicated, disposable CI tmpfs may host real saturation."""
    value=os.environ.get('VL_ST08_FAULT_VOLUME')
    if value is None:
        return None
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.name!='posix':
        raise RuntimeError('fault volume requires dedicated Linux CI')
    p=Path(value).resolve(strict=True)
    base=Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    if p.parent!=base or p.name!='vl-st08-fault' or not p.is_mount():
        raise RuntimeError('invalid dedicated fault mount')
    fs=subprocess.check_output(['findmnt','-n','-o','FSTYPE','--mountpoint',str(p)],text=True).strip()
    st=os.statvfs(p)
    if fs!='tmpfs' or not 0<st.f_blocks*st.f_frsize<=96*MIB or p.stat().st_uid!=os.getuid():
        raise RuntimeError('fault mount not private and bounded')
    return p


class StorageIntegration(unittest.TestCase):
    def make(self,journal):
        t=tempfile.TemporaryDirectory(dir=disposable_fault_volume())
        self.addCleanup(t.cleanup)
        root=Path(t.name).resolve()
        prepare_private_fixture(root)
        marker=root/MARKER
        marker.write_bytes(b'0')
        marker.chmod(0o600)
        path=root/'candidate.sqlite'
        with InstallationOwner(root):
            runner.migrate(path,'A',app_version='st08',target=1,journal_mode=journal)
            with closing(sqlite3.connect(path,autocommit=True)) as db:
                db.execute('CREATE TABLE quota_fixture(v TEXT)')
                db.execute("INSERT INTO quota_fixture VALUES ('committed')")
        return Installation(root,Path(path.name),runner.APPLICATION_ID['A'],1,journal)

    def exercise(self,journal):
        installation=self.make(journal)
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        tiny=Quota(CAPS,1,4096)
        def insert(db):
            return db.execute("INSERT INTO quota_fixture VALUES ('new')").rowcount
        try:
            with self.assertRaisesRegex(StorageError,'global quota'):
                submit_sql(pool,lambda db:self.fail('refused callback ran'),size=1,policy=tiny,growth=GROWTH).result(10)
            with patch('storage_dc03_bridge._preflight',side_effect=[None,StorageError('injected reserve loss')]):
                with self.assertRaisesRegex(StorageError,'reserve loss'):
                    submit_sql(pool,insert,size=1,policy=POLICY,growth=GROWTH).result(10)
            self.assertEqual(pool.read(lambda db:db.execute('SELECT v FROM quota_fixture').fetchall()),[('committed',)])
            self.assertEqual(submit_sql(pool,insert,size=1,policy=POLICY,growth=GROWTH).result(10),1)
            with self.assertRaises(Busy):
                migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
        finally:
            self.assertTrue(pool.close(10))
        with self.assertRaisesRegex(StorageError,'global quota'):
            migrate_owned(installation,runner,'A',policy=tiny,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
        self.assertFalse((installation.root/'backups').exists())
        result=migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
        self.assertEqual(result['from'],1)
        self.assertEqual(result['to'],runner.steps('A')[-1].version)
        self.assertTrue(Path(result['backup']).is_file())
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture ORDER BY rowid').fetchall(),[('committed',),('new',)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_wal(self): self.exercise('wal')
    def test_delete(self): self.exercise('delete')


class PackIntegration(unittest.TestCase):
    make=StorageIntegration.make
    # A fixture authority for composition only. Real signed TUF is covered
    # separately by the existing ST-06 suite; this is not a new trust adapter.
    def exercise_pack(self,journal):
        initial=self.make(journal)
        result=migrate_owned(initial,runner,'A',policy=POLICY,sql_growth=GROWTH,
                             backup_growth=8*MIB,app_version='st08')
        installation=Installation(initial.root,initial.relative_db,initial.application_id,result['to'],journal)
        root=installation.root
        data=b'pack-fixture'
        digest=hashlib.sha256(data).hexdigest()
        raw=json.dumps(dict(v=1,pack='st08-fixture',version='1',platform='win-x64',sequence=1,
            assets=[dict(sha256=digest,size=len(data),media_type='application/octet-stream',purpose='fixture')],
            dependencies=[]),separators=(',',':')).encode()
        archive=root/'candidate.zip'
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED) as z:
            for name,content in [('manifest.json',raw),('assets/'+digest,data)]:
                z.writestr(zipfile.ZipInfo(name,date_time=(2020,1,1,0,0,0)),content)
        identity=ArchiveIdentity(hashlib.sha256(archive.read_bytes()).hexdigest(),archive.stat().st_size)
        class FixtureTrust:
            cache=root/'trust'
            def authorize(self,metadata,raws,*,artifact=None):
                if metadata!={'fixture':b'approved'} or raws!=[raw]:
                    raise StorageError('fixture authorization refused')
                if artifact is not None and artifact!=dict(manifest=hashlib.sha256(raw).hexdigest(),
                    format='zip32',sha256=identity.sha256,size=identity.size):
                    raise StorageError('fixture artifact refused')
                return frozenset([hashlib.sha256(raw).hexdigest()])
        trust=FixtureTrust()
        with InstallationOwner(root):
            LocalCAS(root/'cas')
            trust.cache.mkdir()
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        quota=ZipQuota(POLICY,GROWTH)
        meta={'fixture':b'approved'}
        try:
            writer=PackWriter(pool,quota=quota,trust=trust,platform='win-x64')
            def count():
                return pool.read(lambda db:db.execute('SELECT count(*) FROM installed_packs').fetchone()[0])
            self.assertEqual(writer.put_asset(data,digest,size=len(data)).result(15).read_bytes(),data)
            with self.assertRaises(StorageError):
                writer.stage(raw,{},1,size=4096).result(15)
            self.assertEqual(count(),0)
            with patch.object(PackWriteAdmission,'before_commit',side_effect=StorageError('injected commit refusal')):
                with self.assertRaisesRegex(StorageError,'injected commit refusal'):
                    writer.stage(raw,meta,1,size=4096).result(15)
            self.assertEqual(count(),0)
            release=writer.stage(raw,meta,1,size=4096).result(15)
            self.assertEqual(count(),1)
            self.assertEqual(writer.import_bound_archive(archive,raw,meta,1,identity,size=4096).result(15),release)
            with patch.object(PackWriteAdmission,'before_commit',side_effect=StorageError('injected activation refusal')):
                with self.assertRaisesRegex(StorageError,'injected activation refusal'):
                    writer.activate(release,meta,2,size=4096).result(15)
            self.assertEqual(pool.read(lambda db:db.execute('SELECT state FROM installed_packs').fetchone()),('verified',))
            writer.activate(release,meta,2,size=4096).result(15)
            self.assertEqual(pool.read(lambda db:db.execute('SELECT state FROM installed_packs').fetchone()),('active',))
            def authorizer_probe(db):
                TrustedPacks(db,LocalCAS(root/'cas'),'win-x64',trust,storage_quota=quota,
                             admitted_db_file=installation.path(),base_authorizer=authorize)
                with self.assertRaises(sqlite3.DatabaseError):
                    db.execute('PRAGMA foreign_keys=OFF')
                with self.assertRaises(sqlite3.DatabaseError):
                    db.execute('DELETE FROM installed_packs')
                return db.execute('PRAGMA foreign_keys').fetchone()
            self.assertEqual(pool.submit(authorizer_probe,size=1).result(15),(1,))
            with self.assertRaises(Busy):
                migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st08')
            self.assertFalse(list((root/'cas'/'staging').iterdir()))
            volume=disposable_fault_volume()
            if volume is not None:
                # A competing allocation AFTER the real budget check simulates
                # loss of free capacity, without replacing the OS write error.
                payload=b'fault-recovery-fixture'*1024
                h=hashlib.sha256(payload).hexdigest()
                filler=volume/'bounded-filler'
                original=PackWriteAdmission.free
                calls=[]
                def consume_after_check(admission,n=0,*,sql=False):
                    original(admission,n,sql=sql)
                    calls.append(n)
                    if len(calls)==2:
                        st=os.statvfs(volume)
                        remaining=st.f_bavail*st.f_frsize
                        self.assertGreater(remaining,0)
                        self.assertLessEqual(remaining,96*MIB)
                        with filler.open('xb') as fd:
                            os.posix_fallocate(fd.fileno(),0,remaining)
                            fd.flush()
                            os.fsync(fd.fileno())
                        self.assertEqual(os.statvfs(volume).f_bavail,0)
                try:
                    with patch.object(PackWriteAdmission,'free',consume_after_check):
                        with self.assertRaises(OSError) as exc:
                            writer.put_asset(payload,h,size=len(payload)).result(15)
                        self.assertEqual(exc.exception.errno,errno.ENOSPC)
                        self.assertEqual(len(calls),2)
                finally:
                    filler.unlink(missing_ok=True)
                self.assertFalse(list((root/'cas'/'staging').iterdir()))
                self.assertFalse((root/'cas'/'objects'/h[:2]/h).exists())
                self.assertEqual(pool.read(lambda db:db.execute('SELECT state FROM installed_packs').fetchone()),('active',))
                self.assertEqual((root/'cas'/'objects'/digest[:2]/digest).read_bytes(),data)
                self.assertEqual(writer.put_asset(payload,h,size=len(payload)).result(15).read_bytes(),payload)
                print('VL_ST08_REAL_ENOSPC_PASS',journal,'errno=28','cleanup=ok','recovery=ok',flush=True)
        finally:
            self.assertTrue(pool.close(15))
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('SELECT state FROM installed_packs').fetchone(),('active',))
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_pack_wal(self): self.exercise_pack('wal')
    def test_pack_delete(self): self.exercise_pack('delete')


class CacheIntegration(unittest.TestCase):
    make=StorageIntegration.make

    def exercise(self,journal):
        installation=self.make(journal)
        root=installation.root
        with InstallationOwner(root):
            (root/'cache'/'derived-v1').mkdir(parents=True)
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        key=CacheKey(hashlib.sha256(b'source').hexdigest(),'thumbnail','1',
                     hashlib.sha256(b'parameters').hexdigest())
        try:
            writer=CacheWriter(pool,policy=POLICY)
            self.assertIsNone(writer.get(key,size=256).result(10))
            self.assertTrue(writer.put(key,b'pixels',size=256).result(10))
            self.assertEqual(writer.get(key,size=256).result(10),b'pixels')
            # The cache and business SQL share the same owner.
            with self.assertRaises(Busy):
                migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,backup_growth=8*MIB,app_version='st09')
            with self.assertRaises(StorageError):
                CacheWriter(pool,policy=Quota(CAPS,1,4096)).put(
                    CacheKey(key.source_digest,'thumbnail','2',key.parameters_digest),b'new',size=256).result(10)
            self.assertEqual(writer.trim(0,size=256).result(10),1)
            self.assertIsNone(writer.get(key,size=256).result(10))
            self.assertTrue(writer.put(key,b'pixels',size=256).result(10))
            self.assertTrue(writer.invalidate(key,size=256).result(10))
            self.assertEqual(pool.read(lambda db:db.execute('SELECT v FROM quota_fixture').fetchall()),[('committed',)])
        finally:
            self.assertTrue(pool.close(10))
        self.assertFalse(list((root/'cache'/'derived-v1').iterdir()))
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))

    def test_cache_wal(self): self.exercise('wal')
    def test_cache_delete(self): self.exercise('delete')


    def exercise_reconstruction(self,journal):
        installation=self.make(journal)
        root=installation.root
        with InstallationOwner(root):
            (root/'cache'/'derived-v1').mkdir(parents=True)
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        key=CacheKey(hashlib.sha256(b'verified fixture').hexdigest(),'thumbnail','1',
                     hashlib.sha256(b'params').hexdigest())
        building,finish_build,writing,finish_write=(Event() for _ in range(4))
        writer=CacheWriter(pool,policy=POLICY)
        def build():
            building.set()
            if not finish_build.wait(10): raise RuntimeError('fixture builder timeout')
            return b'derived'
        def interactive(db):
            writing.set()
            if not finish_write.wait(10): raise RuntimeError('fixture writer timeout')
            return db.execute("INSERT INTO quota_fixture VALUES ('interactive')").rowcount
        try:
            with self.assertRaisesRegex(StorageError,'background caller'):
                writer.resolve(key,lambda:b'derived',size=256)
            with ThreadPoolExecutor(max_workers=1) as background:
                try:
                    pending=background.submit(writer.resolve,key,build,size=256)
                    self.assertTrue(building.wait(10))
                    # The builder remains blocked; the SQL writer must still run.
                    start=perf_counter_ns()
                    receipt=submit_sql(pool,lambda db:db.execute(
                        "INSERT INTO quota_fixture VALUES ('during build')").rowcount,
                        size=256,policy=POLICY,growth=GROWTH)
                    self.assertEqual(receipt.result(10),1)
                    elapsed=perf_counter_ns()-start
                    self.assertFalse(pending.done())
                    work=submit_sql(pool,interactive,size=256,policy=POLICY,growth=GROWTH)
                    self.assertTrue(writing.wait(10))
                    rejected_at=perf_counter_ns()
                    for command in (lambda:writer.get(key,size=256),
                                    lambda:writer.put(key,b'derived',size=256),
                                    lambda:writer.trim(0,size=256),
                                    lambda:writer.invalidate(key,size=256)):
                        with self.assertRaisesRegex(Busy,'cache deferred'):
                            command()
                    refusal_ns=perf_counter_ns()-rejected_at
                    finish_build.set()
                    self.assertEqual(pending.result(10),(b'derived','uncached-writer-busy'))
                    self.assertFalse(work.done())
                    finish_write.set()
                    self.assertEqual(work.result(10),1)
                    self.assertIsNone(writer.get(key,size=256).result(10))
                    self.assertEqual(background.submit(writer.resolve,key,lambda:b'derived',size=256).result(10),
                                     (b'derived','rebuilt'))
                    def unexpected_build(): self.fail('cache hit invoked builder')
                    self.assertEqual(background.submit(writer.resolve,key,unexpected_build,size=256).result(10),
                                     (b'derived','hit'))
                    next_key=CacheKey(key.source_digest,key.transform,'2',key.parameters_digest)
                    tiny=CacheWriter(pool,policy=Quota(CAPS,1,4096))
                    self.assertEqual(background.submit(tiny.resolve,next_key,lambda:b'new',size=256).result(10),
                                     (b'new','uncached-admission-or-conflict'))
                    self.assertIsNone(writer.get(next_key,size=256).result(10))
                    self.assertEqual(background.submit(writer.resolve,next_key,lambda:b'12345',size=1).result(10),
                                     (b'12345','uncached-payload-budget'))
                    def broken(): raise RuntimeError('transform failed')
                    with self.assertRaisesRegex(RuntimeError,'transform failed'):
                        background.submit(writer.resolve,next_key,broken,size=256).result(10)
                    self.assertIsNone(writer.get(next_key,size=256).result(10))
                finally:
                    finish_build.set()
                    finish_write.set()
            self.assertEqual(pool.read(lambda db:db.execute(
                'SELECT v FROM quota_fixture ORDER BY rowid').fetchall()),
                [('committed',),('during build',),('interactive',)])
            print('VL_ST09_INTERACTIVE_PASS',journal,'commit_ns='+str(elapsed),
                  'four_refusals_ns='+str(refusal_ns),flush=True)
        finally:
            finish_build.set()
            finish_write.set()
            self.assertTrue(pool.close(15))
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_reconstruct_wal(self): self.exercise_reconstruction('wal')
    def test_reconstruct_delete(self): self.exercise_reconstruction('delete')


class CacheRecoveryAndLoad(unittest.TestCase):
    make=StorageIntegration.make

    def prepare(self,journal):
        installation=self.make(journal)
        with InstallationOwner(installation.root):
            (installation.root/'cache'/'derived-v1').mkdir(parents=True)
        return installation

    def key(self,version):
        return CacheKey(hashlib.sha256(b'source').hexdigest(),'thumbnail',str(version),
                        hashlib.sha256(b'params').hexdigest())

    def exercise_crash(self,journal):
        installation=self.prepare(journal)
        root=installation.root
        directory=root/'cache'/'derived-v1'
        old=self.key('old')
        missing=self.key('interrupted')
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        try:
            self.assertTrue(CacheWriter(pool,policy=POLICY).put(old,b'prior',size=256).result(10))
        finally:
            self.assertTrue(pool.close(10))
        unknown=directory/'unknown.keep'
        unknown.write_bytes(b'unknown')
        # Exact pre-publication boundary: child has flushed and closed the
        # temporary, but never executes replace. The owner is OS-released.
        child_code="""
import sys
from pathlib import Path
from unittest.mock import patch
from threading import Event
from dc03_owner import InstallationOwner
from derived_cache import DerivedCache, CacheKey
from storage_quota import Bytes, Quota
root=Path(sys.argv[1])
key=CacheKey(*sys.argv[2:])
caps=Bytes(**{n:16*1024**2 for n in vars(Bytes())})
policy=Quota(caps,64*1024**2,4096)
def boundary(*args):
    print('VL_CACHE_BEFORE_PUBLISH',flush=True)
    Event().wait(45)
    raise RuntimeError('parent did not interrupt fixture')
with InstallationOwner(root):
    cache=DerivedCache(root,'candidate.sqlite',policy)
    with patch('derived_cache.os.replace',side_effect=boundary):
        cache.put(key,b'interrupted bytes')
"""
        log=root/'cache-crash.log'
        with log.open('wb') as out:
            child=subprocess.Popen([sys.executable,'-c',child_code,str(root),missing.source_digest,
                       missing.transform,missing.version,missing.parameters_digest],
                       stdout=out,stderr=subprocess.STDOUT)
            try:
                deadline=monotonic()+15
                while monotonic()<deadline and child.poll() is None:
                    if b'VL_CACHE_BEFORE_PUBLISH' in log.read_bytes():
                        break
                    sleep(.02)
                self.assertIn(b'VL_CACHE_BEFORE_PUBLISH',log.read_bytes())
                with self.assertRaises(Busy):
                    with InstallationOwner(root): self.fail('child owner bypassed')
                self.assertEqual(len(list(directory.glob('.pending-*'))),1)
                child.kill()
                self.assertNotEqual(child.wait(timeout=10),0)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=10)
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        try:
            writer=CacheWriter(pool,policy=POLICY)
            self.assertIsNone(writer.get(missing,size=256).result(10))
            self.assertEqual(writer.get(old,size=256).result(10),b'prior')
            self.assertEqual(writer.recover_pending(size=256).result(10),dict(removed=1,remaining=0))
            self.assertEqual(writer.recover_pending(size=256).result(10),dict(removed=0,remaining=0))
            self.assertTrue(writer.put(missing,b'interrupted bytes',size=256).result(10))
            self.assertEqual(writer.get(missing,size=256).result(10),b'interrupted bytes')
            self.assertEqual(unknown.read_bytes(),b'unknown')
            self.assertEqual(pool.read(lambda db:db.execute('SELECT v FROM quota_fixture').fetchall()),[('committed',)])
        finally:
            self.assertTrue(pool.close(10))
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        print('VL_ST09_PROCESS_CRASH_PASS',journal,'pending=1','recovery=ok',flush=True)

    def exercise_load(self,journal):
        installation=self.prepare(journal)
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        writer=CacheWriter(pool,policy=POLICY)
        samples={'baseline':[],'mixed':[]}
        expected=['committed']
        payload=b'c'*16384
        try:
            for repeat in range(3):
                order=('baseline','mixed') if repeat%2==0 else ('mixed','baseline')
                for variant in order:
                    for n in range(12):
                        tag=f'{repeat}-{variant}-{n}'
                        start=perf_counter_ns()
                        pending=None
                        if variant=='mixed':
                            pending=writer.put(self.key(tag),payload,size=16640)
                        receipt=submit_sql(pool,lambda db,t=tag:db.execute(
                            'INSERT INTO quota_fixture VALUES (?)',(t,)).rowcount,
                            size=256,policy=POLICY,growth=GROWTH)
                        self.assertEqual(receipt.result(10),1)
                        samples[variant].append(perf_counter_ns()-start)
                        expected.append(tag)
                        if pending is not None:
                            self.assertTrue(pending.result(10))
                    if variant=='mixed':
                        steps=[writer.trim_step(0,size=256).result(10) for _ in range(2)]
                        self.assertEqual(sum(s['removed'] for s in steps),12)
                        self.assertTrue(steps[-1]['complete'])
            self.assertEqual(pool.read(lambda db:db.execute('SELECT v FROM quota_fixture ORDER BY rowid').fetchall()),
                             [(v,) for v in expected])
        finally:
            self.assertTrue(pool.close(15))
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        print('VL_ST09_MIXED_LOAD',json.dumps(dict(journal=journal,**samples)),flush=True)

    def exercise_pressure(self,journal):
        installation=self.prepare(journal)
        root=installation.root
        directory=root/'cache'/'derived-v1'
        old=self.key('old')
        missing=self.key('missing')
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        try:
            writer=CacheWriter(pool,policy=POLICY)
            self.assertTrue(writer.put(old,b'prior',size=256).result(10))
            (directory/'.pending-abcdefgh').write_bytes(b'temporary')
            unknown=directory/'unknown.keep'
            unknown.write_bytes(b'unknown')
            with patch.object(pool,'pressure',return_value=dict(free_bytes=0,wal_bytes=0,
                                                               low_disk=True,wal_notice=False)):
                with self.assertRaises(DiskPressure):
                    writer.put(missing,b'new',size=256).result(10)
                with self.assertRaises(DiskPressure):
                    submit_sql(pool,lambda db:self.fail('write bypassed reserve'),size=256,
                               policy=POLICY,growth=GROWTH).result(10)
                self.assertEqual(writer.recover_pending(size=256).result(10),dict(removed=1,remaining=0))
                self.assertEqual(writer.trim_step(len(b'unknown'),size=256).result(10)['removed'],1)
                with self.assertRaises(Busy):
                    recover_cache_offline(installation,policy=POLICY)
            self.assertIsNone(writer.get(old,size=256).result(10))
            self.assertIsNone(writer.get(missing,size=256).result(10))
            self.assertTrue(writer.put(missing,b'new',size=256).result(10))
        finally:
            self.assertTrue(pool.close(10))
        (directory/'.pending-ijklmnop').write_bytes(b'interrupted')
        # Offline recovery opens no SQLite lease and needs no free-space credit.
        with patch('sqlite3.connect',side_effect=AssertionError('unexpected SQLite open')):
            self.assertEqual(recover_cache_offline(installation,policy=POLICY),dict(removed=1,remaining=0))
            self.assertEqual(recover_cache_offline(installation,policy=POLICY,target_bytes=len(b'unknown'))['removed'],1)
        self.assertEqual(unknown.read_bytes(),b'unknown')
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture').fetchall(),[('committed',)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        print('VL_ST09_PRESSURE_RECOVERY_PASS',journal,'online=ok','offline=ok',flush=True)

    def test_pressure_wal(self): self.exercise_pressure('wal')
    def test_pressure_delete(self): self.exercise_pressure('delete')

    def test_crash_wal(self): self.exercise_crash('wal')
    def test_crash_delete(self): self.exercise_crash('delete')
    def test_mixed_wal(self): self.exercise_load('wal')
    def test_mixed_delete(self): self.exercise_load('delete')


class GCIntegration(unittest.TestCase):
    make=StorageIntegration.make

    def exercise(self,journal):
        from storage_gc_audit import audit_offline, Pin
        from pack_lifecycle import Packs
        import io
        initial=self.make(journal)
        result=migrate_owned(initial,runner,'A',policy=POLICY,sql_growth=GROWTH,
                             backup_growth=8*MIB,app_version='st10',target=8)
        installation=Installation(initial.root,initial.relative_db,initial.application_id,result['to'],journal)
        root=installation.root
        def h(data): return hashlib.sha256(data).hexdigest()
        def raw(pack,version,sequence,data,dependencies=()):
            return json.dumps(dict(v=1,pack=pack,version=version,platform='win-x64',sequence=sequence,
                assets=[dict(sha256=h(data),size=len(data),media_type='application/octet-stream',
                             purpose='fixture')],dependencies=list(dependencies)),separators=(',',':')).encode()
        with InstallationOwner(root):
            cas=LocalCAS(root/'cas')
            with closing(sqlite3.connect(installation.path(),autocommit=True)) as db:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA recursive_triggers=ON')
                packs=Packs(db,cas,'win-x64',lambda raw:True)
                dep=raw('dependency','1',1,b'dep')
                prev=raw('lesson','1',1,b'old',[h(dep)])
                active=raw('lesson','2',2,b'new',[h(dep)])
                verified=raw('other','1',1,b'verified')
                for data in (b'dep',b'old',b'new',b'verified',b'orphan',b'registered'):
                    cas.put(io.BytesIO(data),h(data),len(data))
                depid=packs.stage(dep,1)
                previd=packs.stage(prev,1)
                packs.activate(previd,2)
                activeid=packs.stage(active,3)
                packs.activate(activeid,4)
                verifiedid=packs.stage(verified,5)
                db.execute('INSERT INTO asset_objects VALUES(?,?,?)',(bytes.fromhex(h(b'registered')),10,1))
                # Current immutability guarantees must remain enabled.
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute('DELETE FROM asset_objects WHERE sha256=?',(bytes.fromhex(h(b'registered')),))
                db.execute('INSERT INTO content_references VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (b'R'*16,None,'missing','1',b'P'*32,'experiment','1','variant','rubric',b'M'*32))
                db.execute('INSERT INTO content_references VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (b'W'*16,previd,'lesson','1',bytes.fromhex(h(prev)),'experiment','1','variant','rubric',bytes.fromhex(h(prev))))
                payload=b'{}'
                db.execute('INSERT INTO run_execution_manifests VALUES(?,?,?,?,?,?,?)',
                    (b'E'*16,b'W'*16,b'D'*32,'fixture-runtime',1,hashlib.sha256(payload).digest(),payload))
        # Actual DB06 upgrade creates and verifies a backup of v8 with these
        # records. No synthetic backup pin injected into the audit.
        result=migrate_owned(installation,runner,'A',policy=POLICY,sql_growth=GROWTH,
                             backup_growth=8*MIB,app_version='st10')
        self.assertTrue(Path(result['backup']).is_file())
        installation=Installation(root,initial.relative_db,initial.application_id,result['to'],journal)
        report=audit_offline(installation,external_pins=(Pin('replay',depid),))
        self.assertEqual(report['roots']['active'],[activeid.hex()])
        self.assertEqual(report['roots']['previous'],[previd.hex()])
        self.assertEqual(set(report['roots']['backup']),{r.hex() for r in (depid,previd,activeid,verifiedid)})
        self.assertEqual(set(report['roots']['replay']),{depid.hex(),previd.hex()})
        self.assertEqual(report['roots']['work'],[previd.hex()])
        self.assertIn(('work','content_references',(b'W'*16).hex(),previd.hex()),report['durable_pin_sources'])
        self.assertIn(('replay','run_execution_manifests',(b'E'*16).hex(),previd.hex()),report['durable_pin_sources'])
        self.assertEqual(set(report['backup_protected_assets']),{h(v) for v in (b'dep',b'old',b'new',b'verified',b'registered')})
        self.assertEqual([x['version'] for x in report['backup_evidence']],[1,8])
        self.assertIn('backup-unresolved-content-reference',report['blockers'])
        self.assertEqual(set(report['reachable_releases']),{r.hex() for r in (depid,previd,activeid,verifiedid)})
        self.assertEqual(set(report['reachable_assets']),{h(v) for v in (b'dep',b'old',b'new',b'verified')})
        self.assertEqual(report['registered_not_reached'],[h(b'registered')])
        self.assertEqual(report['unregistered_observed'],[h(b'orphan')])
        self.assertIn('unresolved-content-reference',report['blockers'])
        self.assertFalse(report['complete'])
        self.assertFalse(report['delete_authorized'])
        self.assertFalse(report['quota_release_authorized'])
        self.assertEqual(report,audit_offline(installation,external_pins=(Pin('replay',depid),)))
        from storage_gc_journal import observe, resume
        with InstallationOwner(root):
            (root/'gc-audit').mkdir()
        pins=(Pin('replay',depid),)
        plan=observe(installation,policy=POLICY,external_pins=pins)
        pid=plan['plan_id']
        self.assertEqual(plan['observed'],report['observation_digest'])
        self.assertEqual(resume(installation,policy=POLICY,plan_id=pid,external_pins=pins)['state'],'unchanged')
        journal_path=root/'gc-audit'/'current.json'
        old_record=journal_path.read_bytes()
        with patch('storage_gc_journal.os.replace',side_effect=OSError('injected publication interruption')):
            with self.assertRaisesRegex(OSError,'injected publication interruption'):
                resume(installation,policy=POLICY,plan_id=pid,external_pins=pins)
        self.assertEqual(journal_path.read_bytes(),old_record)
        self.assertEqual(list((root/'gc-audit').iterdir()),[journal_path])
        with self.assertRaises(StorageError):
            resume(installation,policy=Quota(CAPS,1,4096),plan_id=pid,external_pins=pins)
        self.assertEqual(journal_path.read_bytes(),old_record)
        with self.assertRaises(StorageError):
            resume(installation,policy=POLICY,plan_id='wrong',external_pins=pins)
        with InstallationOwner(root):
            cas.path(h(b'orphan')).write_bytes(b'ORPHAN')
        stale=resume(installation,policy=POLICY,plan_id=pid,external_pins=pins)
        self.assertEqual(stale['state'],'stale')
        self.assertNotEqual(stale['current'],stale['observed'])
        self.assertFalse(stale['delete_authorized'])
        self.assertFalse(stale['quota_release_authorized'])
        self.assertIn(h(b'orphan'),audit_offline(installation)['content_digest_mismatch'])
        with InstallationOwner(root):
            cas.path(h(b'orphan')).write_bytes(b'orphan')
        self.assertEqual(resume(installation,policy=POLICY,plan_id=pid,external_pins=pins)['state'],'stale')
        fresh=observe(installation,policy=POLICY,external_pins=pins)
        self.assertNotEqual(fresh['plan_id'],pid)
        # A new durable reference invalidates a report even if the CAS bytes
        # and reachable release set are unchanged.
        with InstallationOwner(root):
            with closing(sqlite3.connect(installation.path(),autocommit=True)) as db:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('INSERT INTO content_references VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (b'Y'*16,activeid,'lesson','2',bytes.fromhex(h(active)),'other','1','variant','rubric',bytes.fromhex(h(active))))
        self.assertEqual(resume(installation,policy=POLICY,plan_id=fresh['plan_id'],external_pins=pins)['state'],'stale')
        journal_path.write_bytes(b'{"truncated":')
        with self.assertRaises(StorageError):
            observe(installation,policy=POLICY,external_pins=pins)
        self.assertEqual(journal_path.read_bytes(),b'{"truncated":')
        print('VL_ST10_JOURNAL_PASS',journal,'same_size=stale','new_pin=stale','interruption=preserved',flush=True)
        (root/'backups'/'unqualified.sqlite.gpg').write_bytes(b'unknown encrypted artifact')
        self.assertIn('backup-artifact-unqualified',audit_offline(installation)['blockers'])
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        try:
            with self.assertRaises(Busy):
                audit_offline(installation)
        finally:
            self.assertTrue(pool.close(10))
        with InstallationOwner(root):
            # Synthetic damage only: a missing file and a size discrepancy.
            cas.path(h(b'registered')).unlink()
            cas.path(h(b'orphan')).write_bytes(b'orphan unchanged identity')
            cas.path(h(b'new')).write_bytes(b'wrong size')
        damaged=audit_offline(installation)
        self.assertEqual(damaged['missing'],[h(b'registered')])
        self.assertEqual(damaged['size_mismatch'],[h(b'new')])
        self.assertIn('missing-backup-protected-object',damaged['blockers'])
        self.assertFalse(damaged['delete_authorized'])
        self.assertTrue(cas.path(h(b'orphan')).exists())
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        print('VL_ST10_DRY_RUN_PASS',journal,'delete_authorized=false','quota_release_authorized=false',flush=True)


    def exercise_journal_crash(self,journal):
        from storage_gc_journal import observe,reconcile,assess_purge
        import io
        initial=self.make(journal)
        result=migrate_owned(initial,runner,'A',policy=POLICY,sql_growth=GROWTH,
                             backup_growth=8*MIB,app_version='st10')
        installation=Installation(initial.root,initial.relative_db,initial.application_id,result['to'],journal)
        root=installation.root
        directory=root/'gc-audit'
        data=b'journal-crash-fixture'
        digest=hashlib.sha256(data).hexdigest()
        with InstallationOwner(root):
            directory.mkdir()
            cas=LocalCAS(root/'cas')
            cas.put(io.BytesIO(data),digest,len(data))
        published=observe(installation,policy=POLICY)
        current=directory/'current.json'
        previous=current.read_bytes()
        unknown=directory/'operator-note'
        unknown.write_bytes(b'preserve this evidence')
        child_code="""
import sys
from pathlib import Path
from unittest.mock import patch
from threading import Event
from dc02_connection_factory import Installation
from storage_gc_journal import resume
from storage_quota import Bytes,Quota
root=Path(sys.argv[1])
installation=Installation(root,Path('candidate.sqlite'),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4])
caps=Bytes(**{n:64*1024**2 for n in vars(Bytes())})
policy=Quota(caps,128*1024**2,4096)
def boundary(*args):
    print('VL_GC_JOURNAL_BEFORE_REPLACE',flush=True)
    Event().wait(45)
    raise RuntimeError('fixture parent did not interrupt')
with patch('storage_gc_journal.os.replace',side_effect=boundary):
    resume(installation,policy=policy,plan_id=sys.argv[5])
"""
        log=root/'gc-crash.log'
        with log.open('wb') as out:
            child=subprocess.Popen([sys.executable,'-c',child_code,str(root),str(installation.application_id),
                       str(installation.version),journal,published['plan_id']],
                       stdout=out,stderr=subprocess.STDOUT)
            try:
                deadline=monotonic()+15
                while monotonic()<deadline and child.poll() is None:
                    if b'VL_GC_JOURNAL_BEFORE_REPLACE' in log.read_bytes():
                        break
                    sleep(.02)
                self.assertIn(b'VL_GC_JOURNAL_BEFORE_REPLACE',log.read_bytes())
                with self.assertRaises(Busy):
                    with InstallationOwner(root): self.fail('child owner bypassed')
                self.assertEqual(len(list(directory.glob('.observation-*'))),1)
                child.kill()
                self.assertNotEqual(child.wait(timeout=10),0)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=10)
        self.assertEqual(current.read_bytes(),previous)
        residue=next(directory.glob('.observation-*'))
        residue_before=residue.read_bytes()
        # Change only a reference after the interrupted publication.
        with InstallationOwner(root):
            with closing(sqlite3.connect(installation.path(),autocommit=True)) as db:
                db.execute('INSERT INTO content_references VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (b'Z'*16,None,'unknown','1',b'P'*32,'experiment','1','variant','rubric',b'M'*32))
        result=reconcile(installation,policy=POLICY,plan_id=published['plan_id'])
        self.assertEqual(result['record']['state'],'stale')
        self.assertFalse(result['delete_authorized'])
        self.assertEqual(result['residues']['abandoned'],[dict(name=residue.name,bytes=len(residue_before),
                                  sha256=hashlib.sha256(residue_before).hexdigest())])
        self.assertEqual(result['residues']['unknown'],[unknown.name])
        self.assertEqual(residue.read_bytes(),residue_before)
        self.assertEqual(unknown.read_bytes(),b'preserve this evidence')
        self.assertEqual(reconcile(installation,policy=POLICY,plan_id=published['plan_id']),result)
        decision=assess_purge(installation,plan_id=published['plan_id'],digest=digest)
        self.assertFalse(decision['delete_authorized'])
        self.assertFalse(decision['quota_release_authorized'])
        self.assertTrue({'stale-observation','purge-not-authorized','reference-coverage-incomplete',
                         'unreconciled-journal-residues'}<=set(decision['blockers']))
        self.assertEqual(cas.path(digest).read_bytes(),data)
        # No promotion, even when the abandoned temporary is a valid record.
        current.unlink()  # disposable fixture only
        with self.assertRaises(StorageError):
            reconcile(installation,policy=POLICY,plan_id=published['plan_id'])
        self.assertFalse(current.exists())
        self.assertEqual(residue.read_bytes(),residue_before)
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture').fetchall(),[('committed',)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        print('VL_ST10_JOURNAL_CRASH_PASS',journal,'residue=preserved','stale=refused','purge=denied',flush=True)

    def test_journal_crash_wal(self): self.exercise_journal_crash('wal')
    def test_journal_crash_delete(self): self.exercise_journal_crash('delete')

    def test_gc_wal(self): self.exercise('wal')
    def test_gc_delete(self): self.exercise('delete')

    def test_other_profiles(self):
        from storage_gc_audit import audit_offline
        for profile in ('S','T'):
            for journal in ('wal','delete'):
                with self.subTest(profile=profile,journal=journal):
                    with tempfile.TemporaryDirectory() as folder:
                        root=Path(folder).resolve()
                        prepare_private_fixture(root)
                        marker=root/MARKER
                        marker.write_bytes(b'0')
                        marker.chmod(0o600)
                        path=root/'candidate.sqlite'
                        with InstallationOwner(root):
                            result=runner.migrate(path,profile,app_version='st10',journal_mode=journal)
                            LocalCAS(root/'cas')
                        installation=Installation(root,Path(path.name),runner.APPLICATION_ID[profile],result['to'],journal)
                        report=audit_offline(installation)
                        self.assertFalse(report['complete'])
                        self.assertFalse(report['delete_authorized'])
                        self.assertEqual(report['protected_assets'],[])
                        self.assertEqual('teacher-received-replay-provider-unqualified' in report['blockers'],profile=='T')


class BackupIntegration(unittest.TestCase):
    make=StorageIntegration.make

    def destination(self,*,volume=None):
        t=tempfile.TemporaryDirectory(dir=volume)
        self.addCleanup(t.cleanup)
        root=Path(t.name).resolve()
        prepare_private_fixture(root)
        marker=root/MARKER
        marker.write_bytes(b'0')
        marker.chmod(0o600)
        return root

    def exercise(self,journal):
        import io
        from pack_lifecycle import Packs
        from storage_consistent_backup import create_backup,verify_backup,restore_candidate,_bytes
        initial=self.make(journal)
        result=migrate_owned(initial,runner,'A',policy=POLICY,sql_growth=GROWTH,
                             backup_growth=8*MIB,app_version='st11')
        installation=Installation(initial.root,initial.relative_db,initial.application_id,result['to'],journal)
        data=b'authoritative asset'
        digest=hashlib.sha256(data).hexdigest()
        raw=json.dumps(dict(v=1,pack='lesson',version='1',platform='win-x64',sequence=1,
            assets=[dict(sha256=digest,size=len(data),media_type='application/octet-stream',
                         purpose='fixture')],dependencies=[]),separators=(',',':')).encode()
        with InstallationOwner(installation.root):
            cas=LocalCAS(installation.root/'cas')
            cas.put(io.BytesIO(data),digest,len(data))
            with closing(sqlite3.connect(installation.path(),autocommit=True)) as db:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA recursive_triggers=ON')
                packs=Packs(db,cas,'win-x64',lambda _:True)
                release=packs.stage(raw,1)
                packs.activate(release,2)
                # Explicit synthetic-only table; never a canonical migration.
                db.execute('CREATE TABLE st12_retention_fixture(subject INTEGER PRIMARY KEY, category TEXT NOT NULL, reconciled INTEGER NOT NULL) STRICT')
                db.executemany('INSERT INTO st12_retention_fixture VALUES(?,?,?)',
                               [(1,'confirmed_bundle',1),(2,'pending_submission',0),
                                (3,'official_school_record',0),(4,'confirmed_bundle',0)])
        dest=self.destination()
        separate=installation.root.stat().st_dev!=dest.stat().st_dev
        if not separate:
            with self.assertRaisesRegex(StorageError,'distinct backup volume'):
                create_backup(installation,dest)
            self.assertEqual({p.name for p in dest.iterdir()},{MARKER})
        pool=RuntimeConnections(ReferenceFactory(installation),**LIMITS)
        try:
            with self.assertRaises(Busy):
                create_backup(installation,dest,require_distinct_volume=separate)
        finally:
            self.assertTrue(pool.close(10))
        result=create_backup(installation,dest,require_distinct_volume=separate)
        checked=verify_backup(dest)
        self.assertEqual(checked['assets'],[[digest,len(data)]])
        self.assertEqual(checked['manifests'],[[release.hex(),hashlib.sha256(raw).hexdigest()]])
        self.assertEqual(checked['separate_volume'],separate)
        self.assertTrue(checked['trust_requalification_required'])
        self.assertEqual(result['database'],checked['database'])
        with closing(sqlite3.connect(dest/checked['database']['name'])) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture').fetchall(),[('committed',)])
            self.assertEqual(db.execute('SELECT state FROM installed_packs').fetchall(),[('active',)])
        with self.assertRaisesRegex(StorageError,'empty backup destination'):
            create_backup(installation,dest,require_distinct_volume=separate)
        broken=self.destination()
        with patch('storage_consistent_backup._copy',side_effect=OSError('injected copy failure')):
            with self.assertRaisesRegex(OSError,'injected copy failure'):
                create_backup(installation,broken,require_distinct_volume=False)
        self.assertFalse((broken/'completion.json').exists())
        with self.assertRaises(StorageError): verify_backup(broken)
        # Mutate the original after backup. Restoration must recover the
        # snapshot, not read the live source. No source installation swap.
        with InstallationOwner(installation.root):
            with closing(sqlite3.connect(installation.path(),autocommit=True)) as db:
                db.execute("INSERT INTO quota_fixture VALUES ('after backup')")
        receipt_hash=hashlib.sha256(_bytes(checked)).hexdigest()
        recovery=self.destination(volume=disposable_fault_volume())
        separate_restore=recovery.stat().st_dev!=dest.stat().st_dev
        with self.assertRaisesRegex(StorageError,'backup receipt mismatch'):
            restore_candidate(dest,recovery,expected_digest='0'*64,policy=POLICY,
                              require_distinct_volume=separate_restore)
        self.assertEqual({p.name for p in recovery.iterdir()},{MARKER})
        with self.assertRaises(StorageError):
            restore_candidate(dest,recovery,expected_digest=receipt_hash,policy=Quota(CAPS,1,4096),
                              require_distinct_volume=separate_restore)
        self.assertEqual({p.name for p in recovery.iterdir()},{MARKER})
        receipt=restore_candidate(dest,recovery,expected_digest=receipt_hash,policy=POLICY,
                                  require_distinct_volume=separate_restore)
        candidate=recovery/'candidate'
        self.assertFalse(receipt['activation_authorized'])
        self.assertFalse(receipt['delete_authorized'])
        self.assertFalse(receipt['quota_release_authorized'])
        self.assertTrue(receipt['trust_requalification_required'])
        self.assertEqual(json.loads((recovery/'restored.json').read_bytes()),receipt)
        self.assertFalse((candidate/MARKER).exists())
        with self.assertRaises(RuntimeError):
            with InstallationOwner(candidate): self.fail('candidate unexpectedly admitted')
        self.assertEqual((candidate/'cas'/'objects'/digest[:2]/digest).read_bytes(),data)
        with closing(sqlite3.connect(candidate/'candidate.sqlite')) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture').fetchall(),[('committed',)])
            self.assertEqual(db.execute('SELECT state FROM installed_packs').fetchall(),[('active',)])
            self.assertEqual(db.execute('SELECT exact_manifest FROM pack_manifests').fetchall(),[(raw,)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        with closing(sqlite3.connect(installation.path())) as db:
            self.assertEqual(db.execute('SELECT v FROM quota_fixture ORDER BY rowid').fetchall(),
                             [('committed',),('after backup',)])
        self.assertEqual(verify_backup(dest),checked)
        with self.assertRaisesRegex(StorageError,'empty restore destination'):
            restore_candidate(dest,recovery,expected_digest=receipt_hash,policy=POLICY,
                              require_distinct_volume=separate_restore)
        incomplete=self.destination()
        with patch('storage_gc_audit.audit_owned',side_effect=StorageError('injected reconciliation failure')):
            with self.assertRaisesRegex(StorageError,'injected reconciliation failure'):
                restore_candidate(dest,incomplete,expected_digest=receipt_hash,policy=POLICY,
                                  require_distinct_volume=False)
        self.assertFalse((incomplete/'restored.json').exists())
        self.assertFalse((incomplete/'candidate'/MARKER).exists())
        with self.assertRaisesRegex(StorageError,'empty restore destination'):
            restore_candidate(dest,incomplete,expected_digest=receipt_hash,policy=POLICY,
                              require_distinct_volume=False)
        if disposable_fault_volume() is not None:
            self.assertTrue(separate_restore)
        print('VL_ST11_RESTORE_PASS',journal,'distinct_volume='+str(separate_restore).lower(),
              'snapshot=ok','reconciliation=ok','activation=denied',flush=True)
        self.exercise_retention_replay(dest,recovery,receipt_hash,receipt)
        target=dest/'objects'/digest[:2]/digest
        target.write_bytes(b'X'*len(data))
        with self.assertRaisesRegex(StorageError,'backup object digest mismatch'):
            verify_backup(dest)
        self.assertEqual(cas.path(digest).read_bytes(),data)
        if disposable_fault_volume() is not None:
            self.assertTrue(separate)
        print('VL_ST11_BACKUP_PASS',journal,'distinct_volume='+str(separate).lower(),
              'integrity=ok','tamper=refused','partial=refused',flush=True)


    def exercise_retention_replay(self,backup,recovery,snapshot,receipt):
        from storage_retention_audit import (append_fixture_decision,reconcile_fixture_restore,
                                             GENESIS,_digest)
        ledger=self.destination()
        root=recovery/'candidate'
        dbfile=root/'candidate.sqlite'
        before=dbfile.read_bytes()
        restored_hash=_digest(receipt)
        expected=(0,GENESIS)
        def append(subject,action,anchor):
            return append_fixture_decision(ledger,snapshot=snapshot,expected_anchor=anchor,
                                           subject=subject,action=action,policy=POLICY)
        def reconcile(anchor,**overrides):
            args=dict(expected_anchor=anchor,expected_backup_digest=snapshot,
                      expected_restore_digest=restored_hash)
            return reconcile_fixture_restore(ledger,backup,recovery,**(args|overrides))
        # Journal is outside the earlier snapshot. Decisions come later.
        first=append(1,'request-review',expected)
        for subject in (2,3,4):
            expected=append(subject,'request-review',first if subject==2 else expected)
        plan=reconcile(expected)
        self.assertEqual(plan['simulated_suppression'],[1])
        self.assertEqual(plan['preserved'],[2,3,4])
        self.assertEqual(plan,reconcile(expected))
        for key in ('activation_authorized','delete_authorized','export_authorized','quota_release_authorized','complete'):
            self.assertIs(plan[key],False)
        with self.assertRaisesRegex(StorageError,'anchor mismatch'):
            reconcile(first)
        with self.assertRaisesRegex(StorageError,'anchor mismatch'):
            append(1,'request-review',first)
        with self.assertRaisesRegex(StorageError,'receipt mismatch'):
            reconcile(expected,expected_restore_digest='0'*64)
        with self.assertRaises(Busy):
            with InstallationOwner(recovery):
                reconcile(expected)
        # Cancel and later request, then hold. No hold release in prototype.
        expected=append(1,'cancel-review',expected)
        self.assertEqual(reconcile(expected)['simulated_suppression'],[])
        expected=append(1,'request-review',expected)
        self.assertEqual(reconcile(expected)['simulated_suppression'],[1])
        expected=append(1,'hold',expected)
        expected=append(1,'request-review',expected)
        final=reconcile(expected)
        self.assertEqual(final['simulated_suppression'],[])
        self.assertEqual(final['preserved'],[1,2,3,4])
        self.assertEqual(final,reconcile(expected))
        last=ledger/f'decision-{expected[0]:06}.json'
        raw=last.read_bytes()
        last.unlink()  # disposable fixture only: demonstrate truncation refusal
        with self.assertRaisesRegex(StorageError,'anchor mismatch'):
            reconcile(expected)
        from storage_consistent_backup import _open_private
        with _open_private(last) as fd: fd.write(raw)
        self.assertEqual(reconcile(expected),final)
        altered=raw.replace(b'request-review',b'cancel-review')
        self.assertNotEqual(altered,raw)
        last.write_bytes(altered)
        with self.assertRaisesRegex(StorageError,'chain mismatch'):
            reconcile(expected)
        last.write_bytes(raw)
        # Interrupted publication stays as evidence and blocks subsequent use.
        with patch('migration_durability.publish_backup',side_effect=OSError('injected ledger publication failure')):
            with self.assertRaisesRegex(OSError,'injected ledger publication failure'):
                append(1,'cancel-review',expected)
        self.assertTrue((ledger/'decision.partial').exists())
        with self.assertRaisesRegex(StorageError,'interrupted publication'):
            reconcile(expected)
        self.assertEqual(dbfile.read_bytes(),before)
        self.assertFalse((root/MARKER).exists())
        with closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro',uri=True)) as db:
            self.assertEqual(db.execute('SELECT subject FROM st12_retention_fixture ORDER BY subject').fetchall(),
                             [(1,),(2,),(3,),(4,)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        print('VL_ST12_REPLAY_FIXTURE_PASS','anchor=checked','pending-official=preserved',
              'hold=sticky','replay=idempotent','partial=refused','mutation=none',flush=True)

    def test_backup_wal(self): self.exercise('wal')
    def test_backup_delete(self): self.exercise('delete')


class SealedBackupIntegration(unittest.TestCase):
    make=StorageIntegration.make
    destination=BackupIntegration.destination

    def interrupt_publication(self,mode,source,destination,work,home,expected,extra):
        # Actual process termination at a controlled publication boundary.
        # All crypto / copy / reconciliation occurs before the child stops.
        child_code="""
import sys,os
from pathlib import Path
from threading import Event
from unittest.mock import patch
from storage_sealed_backup import seal_backup,restore_sealed
from storage_quota import Bytes,Quota
mode,source,dest,work,home,expected,extra=sys.argv[1:]
caps=Bytes(**{n:64*1024**2 for n in vars(Bytes())})
policy=Quota(caps,128*1024**2,4096)
def boundary(partial,target,*args,**kwargs):
    assert Path(target).name==('snapshot.gpg' if mode=='seal' else 'restored.json')
    with Path(partial).open('r+b') as f: f.flush();os.fsync(f.fileno())
    print('VL_ST11_BEFORE_PUBLICATION',flush=True)
    Event().wait(45)
    raise RuntimeError('fixture parent did not interrupt')
with patch('migration_durability.publish_backup',side_effect=boundary):
    if mode=='seal':
        seal_backup(source,dest,work,expected_digest=expected,recipient=extra,
                    gnupg_home=home,require_distinct_volume=False)
    else:
        restore_sealed(source,dest,work,expected_cipher_digest=extra,expected_backup_digest=expected,
                       gnupg_home=home,policy=policy,require_distinct_volume=False)
"""
        log=self.destination()/'child.log'
        with log.open('wb') as out:
            child=subprocess.Popen([sys.executable,'-c',child_code,mode,str(source),str(destination),
                         str(work),str(home),expected,extra],stdout=out,stderr=subprocess.STDOUT)
            try:
                deadline=monotonic()+25
                while monotonic()<deadline and child.poll() is None:
                    if b'VL_ST11_BEFORE_PUBLICATION' in log.read_bytes(): break
                    sleep(.02)
                self.assertIn(b'VL_ST11_BEFORE_PUBLICATION',log.read_bytes(),log.read_text(errors='replace'))
                for root in (destination,work):
                    with self.assertRaises(Busy):
                        with InstallationOwner(root): self.fail('publication owner bypassed')
                child.kill()
                self.assertNotEqual(child.wait(timeout=10),0)
            finally:
                if child.poll() is None:
                    child.kill();child.wait(timeout=10)

    def test_sealed_backup(self):
        import io
        import shutil
        from pack_lifecycle import Packs
        from storage_consistent_backup import create_backup,verify_backup,_bytes,inspect_interrupted
        from storage_sealed_backup import seal_backup,restore_sealed,_private
        if not shutil.which('gpg') or not shutil.which('gpgconf'):
            if os.name=='posix': self.fail('GnuPG required for Linux seal gate')
            self.skipTest('GnuPG unavailable on this Windows runner')
        priv=self.destination()
        pub=self.destination()
        for home in (priv,pub):
            self.addCleanup(subprocess.run,['gpgconf','--homedir','.','--kill','all'],
                            cwd=home,capture_output=True,timeout=30)
        # Reuse DB06 test_migrations keyring fixture and command shape.
        def gpg(home,*args,stdin=None):
            return subprocess.run(['gpg','--homedir','.','--batch','--pinentry-mode','loopback',
                        '--passphrase','',*args],cwd=home,stdin=stdin,stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,check=True,timeout=120).stdout
        gpg(priv,'--quick-generate-key','ST11 fixture <fixture@example.invalid>','rsa2048','encr','1d')
        fpr=next(line.split(':')[9] for line in gpg(priv,'--with-colons','--list-keys').decode().splitlines() if line.startswith('fpr:'))
        public_key=priv/'public.asc'
        public_key.write_bytes(gpg(priv,'--armor','--export',fpr))
        with public_key.open('rb') as key:
            gpg(pub,'--import',stdin=key)
        for journal in ('wal','delete'):
            with self.subTest(journal=journal):
                initial=self.make(journal)
                result=migrate_owned(initial,runner,'A',policy=POLICY,sql_growth=GROWTH,
                                     backup_growth=8*MIB,app_version='st11')
                install=Installation(initial.root,initial.relative_db,initial.application_id,result['to'],journal)
                data=b'ST11 confidential synthetic asset'
                digest=hashlib.sha256(data).hexdigest()
                raw=json.dumps(dict(v=1,pack='sealed',version='1',platform='win-x64',sequence=1,
                    assets=[dict(sha256=digest,size=len(data),media_type='application/octet-stream',
                                 purpose='fixture')],dependencies=[]),separators=(',',':')).encode()
                with InstallationOwner(install.root):
                    cas=LocalCAS(install.root/'cas')
                    cas.put(io.BytesIO(data),digest,len(data))
                    with closing(sqlite3.connect(install.path(),autocommit=True)) as db:
                        db.execute('PRAGMA foreign_keys=ON')
                        db.execute('PRAGMA recursive_triggers=ON')
                        packs=Packs(db,cas,'win-x64',lambda _:True)
                        packs.activate(packs.stage(raw,1),2)
                plain=self.destination()
                work=self.destination()
                sealed=self.destination()
                create_backup(install,plain,require_distinct_volume=False)
                checked=verify_backup(plain)
                expected=hashlib.sha256(_bytes(checked)).hexdigest()
                with self.assertRaisesRegex(runner.MigrationError,'public keys only'):
                    seal_backup(plain,sealed,work,expected_digest=expected,recipient=fpr,
                                gnupg_home=priv,require_distinct_volume=False)
                self.assertEqual({p.name for p in sealed.iterdir()},{MARKER})
                self.assertEqual({p.name for p in work.iterdir()},{MARKER})
                if os.name=='posix':
                    work.chmod(0o755)
                    try:
                        with self.assertRaises(RuntimeError):
                            seal_backup(plain,sealed,work,expected_digest=expected,recipient=fpr,
                                        gnupg_home=pub,require_distinct_volume=False)
                    finally: work.chmod(0o700)
                elif os.name=='nt':
                    subprocess.run(['icacls',str(work),'/grant','*S-1-1-0:(OI)(CI)R'],
                                   check=True,capture_output=True)
                    try:
                        with self.assertRaises(RuntimeError):
                            seal_backup(plain,sealed,work,expected_digest=expected,recipient=fpr,
                                        gnupg_home=pub,require_distinct_volume=False)
                    finally: prepare_private_fixture(work)
                # Kill a publisher after real encryption, before final rename.
                self.interrupt_publication('seal',plain,sealed,work,pub,expected,fpr)
                before_seal=inspect_interrupted(sealed)
                before_work=inspect_interrupted(work)
                self.assertFalse(before_seal['receipt_present'])
                self.assertTrue((sealed/'snapshot.partial').is_file())
                self.assertTrue(any(x['path'].endswith('/snapshot.zip') for x in before_work['entries']))
                self.assertFalse(before_work['delete_authorized'])
                self.assertEqual(inspect_interrupted(work),before_work)
                with self.assertRaises(StorageError):
                    seal_backup(plain,sealed,work,expected_digest=expected,recipient=fpr,
                                gnupg_home=pub,require_distinct_volume=False)
                # Retain residues, retry in independent fresh roots.
                old_sealed,old_work=sealed,work
                sealed,work=self.destination(),self.destination()
                retry_start=perf_counter_ns()
                receipt=seal_backup(plain,sealed,work,expected_digest=expected,recipient=fpr,
                                    gnupg_home=pub,require_distinct_volume=False)
                self.assertEqual({p.name for p in sealed.iterdir()},{MARKER,'snapshot.gpg'})
                self.assertEqual({p.name for p in work.iterdir()},{MARKER})
                cipher=sealed/'snapshot.gpg'
                _private(cipher)
                saved=cipher.read_bytes()
                self.assertNotIn(data,saved)
                self.assertNotIn(b'SQLite format 3',saved)
                self.assertEqual(receipt['cipher']['sha256'],hashlib.sha256(saved).hexdigest())
                seal_retry_ns=perf_counter_ns()-retry_start
                self.assertEqual(inspect_interrupted(old_sealed),before_seal)
                self.assertEqual(inspect_interrupted(old_work),before_work)
                self.assertEqual(verify_backup(plain),checked)
                recovery=self.destination()
                kwargs=dict(expected_cipher_digest=receipt['cipher']['sha256'],
                            expected_backup_digest=expected,policy=POLICY,require_distinct_volume=False)
                with self.assertRaises(runner.MigrationError):
                    restore_sealed(sealed,recovery,work,gnupg_home=pub,**kwargs)
                self.assertEqual({p.name for p in recovery.iterdir()},{MARKER})
                self.assertEqual({p.name for p in work.iterdir()},{MARKER})
                # One committed row after the snapshot: exercise snapshot
                # loss count, not a time-based operational RPO.
                with InstallationOwner(install.root):
                    with closing(sqlite3.connect(install.path(),autocommit=True)) as db:
                        db.execute("INSERT INTO quota_fixture VALUES ('after backup')")
                self.interrupt_publication('restore',sealed,recovery,work,priv,expected,receipt['cipher']['sha256'])
                before_restore=inspect_interrupted(recovery)
                before_decrypt=inspect_interrupted(work)
                self.assertFalse(before_restore['receipt_present'])
                self.assertTrue((recovery/'restore.partial').is_file())
                self.assertFalse((recovery/'candidate'/MARKER).exists())
                self.assertTrue(any(x['path'].endswith('/snapshot.zip') for x in before_decrypt['entries']))
                self.assertFalse(before_decrypt['quota_release_authorized'])
                with self.assertRaises(StorageError):
                    restore_sealed(sealed,recovery,work,gnupg_home=priv,**kwargs)
                old_recovery,old_decrypt=recovery,work
                recovery,work=self.destination(),self.destination()
                retry_start=perf_counter_ns()
                restored=restore_sealed(sealed,recovery,work,gnupg_home=priv,**kwargs)
                self.assertFalse(restored['activation_authorized'])
                self.assertEqual((recovery/'candidate'/'cas'/'objects'/digest[:2]/digest).read_bytes(),data)
                with closing(sqlite3.connect(recovery/'candidate'/'candidate.sqlite')) as db:
                    self.assertEqual(db.execute('SELECT exact_manifest FROM pack_manifests').fetchall(),[(raw,)])
                    self.assertEqual(db.execute('SELECT v FROM quota_fixture').fetchall(),[('committed',)])
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
                    self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
                self.assertFalse((recovery/'candidate'/MARKER).exists())
                self.assertEqual({p.name for p in work.iterdir()},{MARKER})
                restore_retry_ns=perf_counter_ns()-retry_start
                self.assertEqual(inspect_interrupted(old_recovery),before_restore)
                self.assertEqual(inspect_interrupted(old_decrypt),before_decrypt)
                self.assertTrue(inspect_interrupted(recovery)['receipt_present'])
                with closing(sqlite3.connect(install.path())) as db:
                    self.assertEqual(db.execute('SELECT v FROM quota_fixture ORDER BY rowid').fetchall(),
                                     [('committed',),('after backup',)])
                # Refuse a non-private descendant, not just a public root.
                dbfile=recovery/'candidate'/'candidate.sqlite'
                if os.name=='posix':
                    dbfile.chmod(0o644)
                    try:
                        with self.assertRaises(StorageError): inspect_interrupted(recovery)
                    finally: dbfile.chmod(0o600)
                else:
                    from dc03_windows_security import WindowsAclError
                    subprocess.run(['icacls',str(dbfile),'/grant','*S-1-1-0:R'],check=True,capture_output=True)
                    try:
                        with self.assertRaises(WindowsAclError): inspect_interrupted(recovery)
                    finally:
                        subprocess.run(['icacls',str(dbfile),'/remove:g','*S-1-1-0'],check=True,capture_output=True)
                print('VL_ST11_CRASH_RECOVERY_PASS',journal,'seal=interrupted','restore=interrupted',
                      'residues=retained','descendant_acl=refused','activation=denied',
                      'seal_retry_ns='+str(seal_retry_ns),'restore_retry_verify_ns='+str(restore_retry_ns),
                      'post_snapshot_rows=1',flush=True)
                damaged=bytearray(saved);damaged[-1]^=1;cipher.write_bytes(damaged)
                empty=self.destination()
                with self.assertRaisesRegex(StorageError,'ciphertext digest mismatch'):
                    restore_sealed(sealed,empty,work,gnupg_home=priv,**kwargs)
                self.assertEqual({p.name for p in empty.iterdir()},{MARKER})
                self.assertEqual({p.name for p in work.iterdir()},{MARKER})
                self.assertEqual(cas.path(digest).read_bytes(),data)
                print('VL_ST11_SEALED_PASS',journal,'roundtrip=ok','public_only=ok',
                      'acl_refusal=ok','tamper=refused','activation=denied',flush=True)


class RetentionIntegration(unittest.TestCase):

    def test_candidate_authority(self):
        from storage_retention_audit import authority_matrix,assess_authority,policy_record
        matrix=authority_matrix()
        self.assertEqual(matrix,authority_matrix())
        self.assertEqual(matrix['policy_digest'],policy_record()['digest'])
        self.assertEqual(matrix['status'],'PROPOSED')
        self.assertFalse(matrix['authority_provider_qualified'])
        scope=('assignment',b'I'*16,b'A'*16)
        base=dict(category='confirmed_bundle',request='purge-review',role='retention_officer',
                  actor_scope=scope,target_scope=scope,policy_digest=matrix['policy_digest'],
                  matrix_digest=matrix['digest'])
        def check(compatible,reason=None,**overrides):
            decision=assess_authority(**(base|overrides))
            self.assertEqual(decision['candidate_review_compatible'],compatible)
            self.assertEqual(decision['decision'],'DENY')
            self.assertEqual(decision['policy_status'],'PROPOSED')
            for key in ('authorized','delete_authorized','export_authorized','quota_release_authorized'):
                self.assertIs(decision[key],False)
            self.assertIn('policy-not-ratified',decision['blockers'])
            if reason:self.assertIn(reason,decision['reasons'])
            self.assertNotIn('actor_scope',decision)
            self.assertNotIn('target_scope',decision)
            return decision
        check(True)
        check(False,'protected-record',category='unsubmitted_work')
        check(False,'protected-record',category='pending_submission')
        check(False,'protected-record',protected=True)
        check(False,'hold-present',hold=True)
        check(False,'no-candidate-rule',role='student')
        check(False,'no-candidate-rule',role='teacher')
        check(False,'no-candidate-rule',role='admin')
        check(False,'no-candidate-rule',role='operator')
        check(False,'scope-mismatch',actor_scope=('assignment',b'J'*16,b'A'*16))
        check(False,'scope-mismatch',actor_scope=('assignment',b'I'*16,b'B'*16))
        check(False,'scope-mismatch',actor_scope=('session',b'I'*16,b'A'*16))
        check(False,'invalid-scope',actor_scope=('assignment',b'I'*16,bytes(16)))
        check(False,'invalid-scope',actor_scope=['assignment',b'I'*16,b'A'*16])
        check(False,'invalid-scope',actor_scope=None)
        check(False,'version-mismatch',policy_digest='0'*64)
        check(False,'version-mismatch',matrix_digest='0'*64)
        check(False,'ratification-claim-unverified',claimed_status='RATIFIED')
        check(False,'ratification-claim-unverified',claimed_status='APPROVED')
        check(False,'invalid-request',protected=1)
        check(False,'invalid-request',hold=None)
        check(False,'invalid-request',category=['confirmed_bundle'])
        check(False,'no-candidate-rule',category='unknown')
        check(False,'no-candidate-rule',request='purge')
        check(True,category='official_school_record',request='export-review',role='teacher')
        check(False,'no-candidate-rule',category='official_school_record',request='export-review',role='student')
        check(True,category='official_school_record',request='archive-review')
        check(True,category='unsubmitted_work',request='export-review',role='student',protected=True)
        check(True,category='pending_submission',request='export-review',role='teacher',protected=True)
        install=('installation',b'I'*16,b'I'*16)
        check(True,category='teacher_backup',request='restore-review',role='operator',
              actor_scope=install,target_scope=install)
        check(False,'no-candidate-rule',category='official_school_record',request='export-review',role='teacher',
              actor_scope=install,target_scope=install)
        check(False,'invalid-scope',actor_scope=('installation',b'I'*16,b'B'*16),
              target_scope=('installation',b'I'*16,b'B'*16))
        # Every declared rule is review-compatible only for its exact scope;
        # every rule's execution remains denied even with matching identities.
        for rule in matrix['rules']:
            s=(rule['scope'],b'I'*16,b'I'*16 if rule['scope']=='installation' else b'A'*16)
            args=dict(category=rule['category'],request=rule['request'],role=rule['role'],
                      actor_scope=s,target_scope=s)
            check(True,**args)
            check(False,'scope-mismatch',**(args|{'actor_scope':(s[0],b'J'*16,b'J'*16 if s[0]=='installation' else s[2])}))
        self.assertEqual(matrix,authority_matrix())
        print('VL_ST12_AUTHORITY_MATRIX_PASS',len(matrix['rules']),
              'default=deny','scope=exact','ratification=unverified',flush=True)


    def test_export_fixture(self):
        from storage_retention_audit import authority_matrix,export_fixture,_digest
        matrix=authority_matrix()
        scope=('assignment',b'F'*16,b'A'*16)
        base=dict(actor='fixture-owner',category='unsubmitted_work',
                  actor_scope=scope,target_scope=scope,fields=('state','evidence_count'),
                  request_id=1,policy_digest=matrix['policy_digest'],matrix_digest=matrix['digest'])
        def check(ok,reason=None,**overrides):
            result=export_fixture(**(base|overrides))
            receipt=result['receipt']
            self.assertEqual(receipt['receipt_digest'],_digest({k:v for k,v in receipt.items() if k!='receipt_digest'}))
            self.assertTrue(receipt['synthetic_only'])
            for k in ('export_authorized','delete_authorized','quota_release_authorized'):
                self.assertIs(receipt[k],False)
            self.assertEqual(receipt['policy_digest'],matrix['policy_digest'])
            self.assertEqual(receipt['matrix_digest'],matrix['digest'])
            if ok:
                self.assertEqual(receipt['outcome'],'FIXTURE_PROJECTED')
                self.assertEqual(receipt['payload_digest'],_digest(result['projection']))
                self.assertEqual(receipt['field_count'],len(result['projection']))
                self.assertEqual(set(result['projection']),set((base|overrides)['fields']))
                self.assertTrue(receipt['request_digest'])
            else:
                self.assertEqual(receipt['outcome'],'DENIED')
                self.assertIsNone(result['projection'])
                self.assertIsNone(receipt['payload_digest'])
                self.assertIsNone(receipt['request_digest'])
                self.assertEqual(receipt['field_count'],0)
                if reason:self.assertIn(reason,receipt['reasons'])
            encoded=json.dumps(result,sort_keys=True)
            self.assertNotIn('DO_NOT_EXPORT',encoded)
            self.assertNotIn('fixture-owner',encoded)
            self.assertNotIn('fixture-assignment-A',encoded)
            self.assertNotIn('student_name',encoded)
            self.assertNotIn('report_body',encoded)
            return result
        observed=check(True)
        self.assertEqual(observed['projection'],dict(state='draft',evidence_count=2))
        self.assertEqual(observed,check(True))
        self.assertEqual(observed,check(True,fields=('evidence_count','state')))
        other=check(True,request_id=2)
        self.assertNotEqual(other['receipt']['request_digest'],observed['receipt']['request_digest'])
        self.assertEqual(other['receipt']['payload_digest'],observed['receipt']['payload_digest'])
        narrower=check(True,fields=('state',))
        self.assertNotEqual(narrower['receipt']['payload_digest'],observed['receipt']['payload_digest'])
        self.assertNotEqual(narrower['receipt']['request_digest'],observed['receipt']['request_digest'])
        for category in ('unsubmitted_work','pending_submission','confirmed_bundle','scientific_evidence'):
            check(True,category=category)
            check(True,category=category,actor='fixture-teacher')
        check(True,category='official_school_record',actor='fixture-teacher',
              fields=('state','evaluation_count'))
        check(False,'no-candidate-rule',category='official_school_record',fields=('state',))
        check(False,'fixture-subject-mismatch',actor='fixture-peer')
        check(False,'unknown-fixture-request',actor='UNTRUSTED_ACTOR_VALUE')
        check(False,'unknown-fixture-request',category='unknown')
        check(False,'unknown-fixture-request',request_id=True)
        check(False,'unknown-fixture-request',request_id=1000001)
        check(False,'outside-fixture-scope',actor_scope=('assignment',b'F'*16,b'B'*16))
        check(False,'outside-fixture-scope',target_scope=('assignment',b'X'*16,b'A'*16))
        check(False,'invalid-scope',target_scope=None)
        check(False,'version-mismatch',policy_digest='0'*64)
        check(False,'version-mismatch',matrix_digest='0'*64)
        check(False,'ratification-claim-unverified',claimed_status='RATIFIED')
        for field in ('student_name','external_id','report_body','raw_evidence','score','secret','*'):
            check(False,'field-not-allowlisted',fields=(field,))
        check(False,'duplicate-field',fields=('state','state'))
        check(False,'invalid-field-selection',fields=())
        check(False,'invalid-field-selection',fields=['state'])
        check(False,'invalid-field-selection',fields=(None,))
        check(False,'field-not-allowlisted',fields=('state','evaluation_count'))
        print('VL_ST12_EXPORT_FIXTURE_PASS','closed-catalogue','subject-scope','minimized',
              'receipt-bound','operational-export-denied',flush=True)

    def test_retention_profiles(self):
        from storage_retention_audit import inspect_offline
        for profile in ('A','S','T'):
            for journal in ('wal','delete'):
                with self.subTest(profile=profile,journal=journal):
                    with tempfile.TemporaryDirectory() as folder:
                        root=Path(folder).resolve()
                        prepare_private_fixture(root)
                        marker=root/MARKER
                        marker.write_bytes(b'0');marker.chmod(0o600)
                        path=root/'candidate.sqlite'
                        with InstallationOwner(root):
                            result=runner.migrate(path,profile,app_version='st12',journal_mode=journal)
                        install=Installation(root,Path(path.name),runner.APPLICATION_ID[profile],result['to'],journal)
                        report=inspect_offline(install)
                        self.assertEqual(report,inspect_offline(install))
                        self.assertEqual(report['profile'],profile)
                        self.assertEqual(report['disposition'],'retain-all')
                        self.assertTrue(all(n==0 for n in report['counts'].values()))
                        self.assertFalse(report['delete_authorized'])
                        self.assertFalse(report['export_authorized'])
                        self.assertFalse(report['quota_release_authorized'])
                        with InstallationOwner(root):
                            with self.assertRaises(Busy):
                                inspect_offline(install)
                        with closing(sqlite3.connect(path)) as db:
                            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
                            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
                        print('VL_ST12_RETENTION_PROFILE_PASS',profile,journal,flush=True)


if __name__=='__main__': unittest.main()
