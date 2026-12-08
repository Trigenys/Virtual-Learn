"""ST-08 candidate bridge for the Python DC-03/DB-06 reference branches.

Requires their reviewed composition; never starts an owner or a queue for
ordinary writes. Trusted operations only. Logical preflight, not reservation.
"""
from pathlib import Path
from dataclasses import replace

from local_cas import StorageError
from storage_quota import Bytes, Quota, admit, amount
from storage_inventory import inventory
from dc03_runtime import RuntimeConnections, maintenance


def _check_sql_growth(growth):
    if (type(growth) is not Bytes or not all((growth.db,growth.wal,growth.journal))
            or growth != Bytes(db=growth.db,wal=growth.wal,journal=growth.journal)):
        raise StorageError('explicit positive SQL growth required')


def _preflight(installation, policy, growth):
    if type(policy) is not Quota or type(growth) is not Bytes:
        raise StorageError('explicit storage policy and growth required')
    root=Path(installation.root).absolute()
    path=Path(installation.path()).absolute()
    if path.parent != root:
        raise StorageError('quota requires DB directly in installation root')
    observed=inventory(root,db_name=path.name)
    return admit(policy,observed.used,Bytes(),growth,free_bytes=observed.free_bytes)


def submit_sql(runtime, operation, *, size, policy, growth):
    """One trusted SQL transaction on the existing DC-03 writer.

    size bounds retained queue payload; growth estimates disk independently.
    operation must not commit, rollback, open other connections, write files
    or have external side effects. No public/user-supplied SQL entry point.
    """
    if not isinstance(runtime,RuntimeConnections) or not callable(operation):
        raise StorageError('DC-03 runtime and trusted operation required')
    if type(policy) is not Quota or not amount(size):
        raise StorageError('explicit policy and positive queue size required')
    _check_sql_growth(growth)
    effective=replace(policy,reserve=max(policy.reserve,runtime.reserve_bytes))

    def guarded(db):
        if db.in_transaction:
            raise StorageError('outer transaction not allowed')
        _preflight(runtime.installation,effective,growth)
        db.execute('BEGIN IMMEDIATE')
        try:
            result=operation(db)
            if not db.in_transaction:
                raise StorageError('trusted callback violated transaction contract')
            # Full allowance retained until commit (conservative). This is
            # a fresh check, not an upper bound on SQLite commit allocation.
            _preflight(runtime.installation,effective,growth)
            db.execute('COMMIT')
            return result
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
    return runtime.submit(guarded,size=size)


def migrate_owned(installation, runner, profile, *, policy, sql_growth,
                  backup_growth, app_version, target=None):
    """Existing DB only; opt-in plain backup, no rotation or external keyring.

    Explicit estimated backup bytes include partial file and sidecars.
    The existing DB-06 runner performs backup, integrity and transaction.
    Admission precedes runner entry; this is not intra-migration enforcement.
    """
    _check_sql_growth(sql_growth)
    if type(policy) is not Quota or not amount(backup_growth):
        raise StorageError('explicit policy and positive backup growth required')
    with maintenance(installation) as path:
        path=Path(path).absolute()
        if path != Path(installation.path()).absolute() or not path.is_file():
            raise StorageError('existing installation database required')
        root=Path(installation.root).absolute()
        backup=root/'backups'
        _preflight(installation,policy,sql_growth.plus(Bytes(backups=backup_growth)))
        return runner.migrate(path,profile,app_version=app_version,
                              target=target,backup_dir=backup)


class PackWriter:
    """Opt-in trusted pack commands using the same DC-03 owner and queue.

    ReferenceFactory only, not a native runtime or arbitrary SQL interface.
    Caller supplies a trusted queue payload bound, including retained metadata.
    Trust resource locks and orphan recovery remain with TrustedPacks.
    """
    def __init__(self, runtime, *, quota, trust, platform, glb_validator=None):
        from dc02_connection_factory import ReferenceFactory
        from storage_admission import ZipQuota
        if not isinstance(runtime,RuntimeConnections) or type(runtime.factory) is not ReferenceFactory:
            raise StorageError('exact DC-02 reference factory required')
        if type(quota) is not ZipQuota:
            raise StorageError('explicit pack quota required')
        self.runtime=runtime
        self.quota=replace(quota,policy=replace(quota.policy,reserve=max(
            quota.policy.reserve,runtime.reserve_bytes)))
        self.trust,self.platform,self.glb_validator=trust,platform,glb_validator

    def _submit(self, command, args, size):
        from dc02_connection_factory import authorize
        from local_cas import LocalCAS, plain_path
        from trusted_pack_session import TrustedPacks
        if not amount(size):
            raise StorageError('positive retained payload size required')
        def run(db):
            installation=self.runtime.installation
            path=Path(installation.path()).absolute()
            root=Path(installation.root).absolute()
            if path.parent != root or db.in_transaction:
                raise StorageError('invalid pack writer lease')
            cas_root=root/'cas'
            # Provisioning belongs to installation setup, never a quota bypass.
            for p in (cas_root,cas_root/'objects',cas_root/'staging'):
                plain_path(p,directory=True)
            packs=TrustedPacks(db,LocalCAS(cas_root),self.platform,self.trust,
                glb_validator=self.glb_validator,storage_quota=self.quota,
                admitted_db_file=path,base_authorizer=authorize)
            if command=='put':
                import io
                data,digest=args
                return packs.put_asset(io.BytesIO(data),digest,len(data))
            if command=='stage':
                return packs.stage(*args)
            if command=='activate':
                return packs.activate(*args)
            if command=='import':
                archive,raw,metadata,now,identity=args
                with archive.open('rb') as source:
                    return packs.import_bound_archive(source,raw,metadata,now,identity)
            raise StorageError('unknown pack command')
        return self.runtime.submit(run,size=size)

    def put_asset(self,data,digest,*,size):
        if type(data) is not bytes or amount(size)<len(data):
            raise StorageError('invalid retained asset payload bound')
        return self._submit('put',(data,digest),size)

    def stage(self,raw,metadata,now,*,size):
        return self._submit('stage',(raw,metadata,now),size)

    def activate(self,release_id,metadata,now,*,size):
        return self._submit('activate',(release_id,metadata,now),size)

    def import_bound_archive(self,archive,raw,metadata,now,identity,*,size):
        return self._submit('import',(Path(archive),raw,metadata,now,identity),size)


class CacheWriter:
    """Reference asynchronous cache commands on the existing DC-03 queue.

    Futures must not be awaited synchronously on the interactive thread.
    Admit at most one cache operation, only when the existing queue is idle.
    No preemption of an operation already running; callbacks must be short.
    Same policy as PackWriter must be supplied by the trusted installation.
    """
    def __init__(self,runtime,*,policy):
        from dc02_connection_factory import ReferenceFactory
        if not isinstance(runtime,RuntimeConnections) or type(runtime.factory) is not ReferenceFactory:
            raise StorageError('exact DC-02 reference factory required')
        if type(policy) is not Quota:
            raise StorageError('explicit cache quota required')
        self.runtime=runtime
        self.policy=replace(policy,reserve=max(policy.reserve,runtime.reserve_bytes))

    def _submit(self,command,args,size):
        from derived_cache import DerivedCache
        if not amount(size):
            raise StorageError('positive retained payload size required')
        def run(db):
            installation=self.runtime.installation
            path=Path(installation.path()).absolute()
            root=Path(installation.root).absolute()
            if path.parent!=root or db.in_transaction:
                raise StorageError('invalid cache writer lease')
            cache=DerivedCache(root,path.name,self.policy)
            if command=='get': return cache.get(*args)
            if command=='put': return cache.put(*args)
            if command=='invalidate': return cache.invalidate(*args)
            if command=='trim': return cache.trim(*args)
            if command=='trim_step': return cache.trim_step(*args)
            if command=='recover_pending': return cache.recover_pending()
            raise StorageError('unknown cache command')
        from dc03_connections import Busy, Connections
        # Same condition as Connections.submit (reentrant default lock).
        # Atomic idle admission, no second queue and no waiting for capacity.
        with self.runtime.cv:
            if self.runtime.jobs:
                raise Busy('cache deferred for interactive writer')
            if command in ('trim','trim_step','recover_pending','invalidate'):
                # Like DC03 checkpoint maintenance: bounded release-only
                # capability, no arbitrary callback or SQL operation exposed.
                # Still uses existing owner, queue, payload cap and lease.
                return Connections.submit(self.runtime,run,size=size)
            return self.runtime.submit(run,size=size)

    def get(self,key,*,size):
        return self._submit('get',(key,),size)

    def put(self,key,data,*,size):
        if type(data) is not bytes or amount(size)<len(data):
            raise StorageError('invalid retained cache payload bound')
        return self._submit('put',(key,data),size)

    def invalidate(self,key,*,size):
        return self._submit('invalidate',(key,),size)

    def trim(self,target_bytes,*,size):
        return self._submit('trim',(target_bytes,),size)


    def trim_step(self,target_bytes,*,size):
        return self._submit('trim_step',(target_bytes,),size)

    def recover_pending(self,*,size):
        return self._submit('recover_pending',(),size)

    def resolve(self,key,build,*,size):
        """Background-only cache-aside reconstruction, never on the writer.

        build is a trusted deterministic transform of verified authoritative
        inputs for key, returning bytes. No internal executor, retry or
        single-flight. A refused cache publication does not discard the result.
        Caller owns background capacity and must recheck the requested key
        before displaying results. Never call from UI or a Future callback.
        """
        from threading import current_thread, main_thread
        from dc03_connections import Busy
        from derived_cache import CacheKey, MAX_ENTRY
        if current_thread() in (self.runtime.worker,main_thread()):
            raise StorageError('cache reconstruction requires background caller')
        if type(key) is not CacheKey or not callable(build) or not amount(size):
            raise StorageError('invalid cache reconstruction request')
        try:
            existing=self.get(key,size=size).result()
        except (Busy,OSError):
            existing=None
        if existing is not None:
            return existing,'hit'
        data=build()
        if type(data) is not bytes or len(data)>MAX_ENTRY:
            raise StorageError('invalid reconstructed cache bytes')
        if len(data)>size:
            return data,'uncached-payload-budget'
        try:
            self.put(key,data,size=size).result()
        except Busy:
            return data,'uncached-writer-busy'
        except StorageError:
            return data,'uncached-admission-or-conflict'
        except OSError:
            return data,'uncached-io'
        return data,'rebuilt'


def recover_cache_offline(installation, *, policy, target_bytes=None):
    """Release-only maintenance when no runtime can open a writer lease.

    Existing exclusive installation owner, no SQLite connection. One bounded
    step per explicit call; never removes authoritative files.
    """
    from derived_cache import DerivedCache
    with maintenance(installation) as path:
        root=Path(installation.root).absolute()
        path=Path(path).absolute()
        if path.parent!=root:
            raise StorageError('invalid cache installation layout')
        cache=DerivedCache(root,path.name,policy)
        if target_bytes is None:
            return cache.recover_pending()
        return cache.trim_step(target_bytes)
