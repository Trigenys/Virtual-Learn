"""Experimental bridge to existing Packs; one verified TUF snapshot per operation."""
import base64
import hashlib
import json
import subprocess
import os
import sqlite3
import threading
import stat
import time
from contextlib import contextmanager, ExitStack
from pathlib import Path
from local_cas import StorageError
from pack_lifecycle import Packs, manifest
from pack_archive import Limits, ArchiveIdentity
from content_format import PackFormat, stage_pack, supported_formats
from storage_admission import ZipQuota, ZipAdmission, PackWriteAdmission
from tholos_candidate import TholosLabBridge, stage_tholos_candidate
from glb_preflight import preflight as glb_preflight
import archive_quarantine

LIMIT = 262144
BUDGET = 8 * 1024 * 1024
# Candidate per-operation GLB validation ceilings, not global storage quotas.
GLB_MAX_CHECKS = 32
GLB_MAX_BYTES = 128 * 1024 * 1024
GLB_MAX_SECONDS = 60

def digest(raw): return hashlib.sha256(raw).hexdigest()

def require(ok, msg):
    if not ok: raise StorageError(msg)

class TrustSession:
    def __init__(self, node, script, module, cache, anchor, identity):
        self.cache=Path(cache).absolute()
        self.command = [str(Path(p).absolute()) for p in (node, script, module, cache, anchor)] + [identity]

    def recover_verifier(self, db_file, cas_root, incident, audit):
        # Privileged caller must disable admission and quiesce all unrelated writers.
        resources={Path(p).resolve() for p in (db_file,cas_root,self.cache)}
        with ExitStack() as stack:
            for resource in sorted(resources,key=lambda p:os.path.normcase(str(p))):
                stack.enter_context(kernel_guard(resource))
            script=Path(self.command[1]).with_name('recover_verifier.cjs')
            try:
                subprocess.run([self.command[0],str(script),str(self.cache),self.command[4],self.command[5],incident,str(Path(audit).absolute())],check=True,timeout=30,capture_output=True)
            except (OSError,subprocess.SubprocessError) as e:
                raise StorageError('verifier recovery refused') from e

    def authorize(self, metadata, raws, *, artifact=None):
        require(type(metadata) is dict and len(metadata) <= 64 and 1 <= len(raws) <= 257, 'batch bounds')
        values = list(metadata.values()) + list(raws)
        require(all(type(b) is bytes and 0 < len(b) <= LIMIT for b in values) and sum(map(len, values)) <= BUDGET, 'batch size')
        enc = lambda b: base64.b64encode(b).decode('ascii')
        request = dict(metadata={k:enc(v) for k,v in metadata.items()},manifests=[enc(b) for b in raws])
        if artifact is not None: request['artifact']=artifact
        request = json.dumps(request).encode()
        try:
            result = subprocess.run(self.command, input=request, capture_output=True, timeout=30, check=True)
            require(len(result.stdout) <= 20000, 'invalid verifier response')
            reply = json.loads(result.stdout)
            expected = sorted(digest(b) for b in raws)
            require(reply == {'verified': expected}, 'incomplete trust response')
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            raise StorageError('TUF verification failed') from e
        return frozenset(expected)

@contextmanager
def kernel_guard(resource):
    """Separate persistent SQLite lock file, never deleted; SQLite releases its lock on process exit."""
    p=Path(resource).resolve()
    guard=p.with_name(p.name+'.pack-guard.sqlite')
    if guard.exists() or guard.is_symlink():
        st=guard.lstat()
        require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and not (getattr(st,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)), 'unsafe guard file')
    db=sqlite3.connect(guard,timeout=0)
    try:
        try: db.execute('BEGIN IMMEDIATE')
        except sqlite3.Error as e: raise StorageError('active pack writer') from e
        yield
    finally: db.close()

@contextmanager
def operation_lock(resource):
    """Cooperative local writer lock. Orphans deliberately fail closed; no age/PID auto-break."""
    p=Path(resource).resolve()
    lock=p.with_name(p.name+'.pack-operation-lock')
    with kernel_guard(p):
        try: lock.mkdir(mode=0o700)
        except OSError as e: raise StorageError('pack operation lock unavailable') from e
        try: yield
        finally: lock.rmdir()

def recover_operation_lock(resource, cache, incident, audit):
    """Privileged maintenance primitive: caller must disable admission and quiesce all child verifiers.
    The kernel guard rejects live cooperative writers; no PID/age based cleanup.
    """
    require(type(incident) is str and 0<len(incident)<=128 and not any(c in incident for c in '\r\n'), 'incident required')
    p=Path(resource).resolve(); lock=p.with_name(p.name+'.pack-operation-lock')
    with kernel_guard(p):
        require(not os.path.lexists(Path(cache)/'.verify-lock'),'verifier state requires separate recovery')
        st=lock.lstat()
        require(stat.S_ISDIR(st.st_mode) and not (getattr(st,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)) and not any(lock.iterdir()), 'unsafe or nonempty orphan marker')
        # Audit intent before removal. Audit failure must not release the marker.
        with Path(audit).open('a',encoding='utf-8') as out:
            out.write(json.dumps({'incident':incident,'resource':str(p),'action':'authorized-orphan-removal-intent'})+'\n');out.flush();os.fsync(out.fileno())
        lock.rmdir()

class TrustedPacks:
    """Only this experimental entry point may stage/activate with a real trust session.

    Single trusted writer; no concurrent mutation of pack DB/CAS/cache. The
    underlying Packs remains available for legacy fixture tests only.
    """
    def __init__(self, db, cas, platform, trust, *, glb_validator=None, storage_quota=None,
                 admitted_db_file=None, base_authorizer=None):
        self.db,self.cas,self.platform,self.trust=db,cas,platform,trust
        self.glb_validator=glb_validator
        require(storage_quota is None or type(storage_quota) is ZipQuota,'explicit pack quota required')
        self._storage_quota=storage_quota
        require((admitted_db_file is None and base_authorizer is None) or
                (admitted_db_file is not None and callable(base_authorizer) and storage_quota is not None),
                'admitted lease requires base authorizer and quota')
        self._admitted_db_file=Path(admitted_db_file).absolute() if admitted_db_file is not None else None
        self._base_authorizer=base_authorizer
        self._owner=None
        self.cas.bind_mutation_guard(self._writing)
        self.db.set_authorizer(self._authorize_sql)

    def _writing(self): return self._owner==threading.get_ident()

    def _authorize_sql(self, action, table, column, database, source):
        if self._base_authorizer is not None:
            verdict=self._base_authorizer(action,table,column,database,source)
            if verdict != sqlite3.SQLITE_OK: return verdict
        if action in (sqlite3.SQLITE_INSERT,sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_DELETE) and table in {'content_releases','pack_manifests','installed_packs','asset_objects','pack_asset_references','pack_dependencies','installation_operations'} and not self._writing():
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    @contextmanager
    def _operation(self):
        require(self._owner is None,'nested or concurrent operation')
        # An admitted DC-02 writer lease already binds one existing database
        # and denies ATTACH/DETACH. Do not broaden its PRAGMA allowlist.
        db_file=self._admitted_db_file or self.db.execute('PRAGMA database_list').fetchone()[2]
        require(bool(db_file),'persistent pack database required')
        resources={Path(p).resolve() for p in (db_file,self.cas.root,self.trust.cache)}
        # Same lock ordering for overlapping configurations; no wait, release acquired locks on conflict.
        with ExitStack() as stack:
            for resource in sorted(resources,key=lambda p:os.path.normcase(str(p))):
                stack.enter_context(operation_lock(resource))
            self._owner=threading.get_ident()
            self._media_checks=0
            self._media_bytes=0
            self._media_deadline=time.monotonic()+GLB_MAX_SECONDS
            self._media_validated=set()
            self.db.set_authorizer(self._authorize_sql) # invalidate prepared authorizations on boundary
            try: yield
            finally:
                self._owner=None
                self._media_validated.clear()
                self.db.set_authorizer(self._authorize_sql)

    def _quota_db_file(self):
        require(self._writing() and not self.db.in_transaction,'quota requires owned operation without outer transaction')
        if self._admitted_db_file is not None: return self._admitted_db_file
        databases=self.db.execute('PRAGMA database_list').fetchall()
        require(all(row[1] in ('main','temp') for row in databases),'quota requires one pack database')
        path=next(row[2] for row in databases if row[1]=='main')
        require(bool(path),'persistent pack database required')
        return path

    def _write_admission(self):
        if self._storage_quota is None: return None
        return PackWriteAdmission(self._storage_quota,self._quota_db_file(),self.cas.root)

    def put_asset(self, source, digest, size):
        with self._operation():
            admission=self._write_admission()
            if admission is None: return self.cas.put(source,digest,size)
            admission.before_asset(size)
            return self.cas.put(source,digest,size,budget=admission.free)

    def _verified(self, raw, metadata, *, artifact=None):
        require(not self.db.in_transaction, 'outer transaction not allowed')
        pending = list(manifest(raw,self.platform)['dependencies'])
        found = {digest(raw):raw}; size=len(raw)
        while pending:
            h=pending.pop()
            if h in found: continue
            require(len(found)<257,'dependency bounds')
            row=self.db.execute('SELECT p.exact_manifest FROM pack_manifests p JOIN content_releases r USING(release_id) JOIN installed_packs i USING(release_id) WHERE r.manifest_digest=?',(bytes.fromhex(h),)).fetchone()
            require(row is not None and digest(row[0])==h,'missing or corrupt dependency')
            dep=manifest(row[0],self.platform);size+=len(row[0]);require(size<=BUDGET,'manifest closure size')
            found[h]=row[0];pending.extend(dep['dependencies'])
        if artifact is None:
            verified=self.trust.authorize(metadata,list(found.values()))
        else:
            verified=self.trust.authorize(metadata,list(found.values()),artifact=artifact)
        require(verified==frozenset(found),'incomplete closure authorization')
        # Existing lifecycle rechecks dependency conflicts and hashes, CAS, SQL and activation.
        # The snapshot authorization is scoped to this call; never persisted as a bypass.
        return Packs(self.db,self.cas,self.platform,lambda b:digest(b) in verified,
                     verify_asset=self._validate_media)

    def _before_commit(self,fail):
        fail()
        fresh=getattr(self.trust,'assert_fresh',None)
        if fresh is not None:
            try:fresh()
            except Exception as e:raise StorageError('authorization expired before commit') from e

    def _validate_media(self, descriptor, path):
        # The signed media type is a claim, not proof of actual bytes.
        # Reject GLB magic mislabeled as another media type. Other media
        # formats remain outside this laboratory validation.
        with path.open('rb') as asset:
            magic=asset.read(4)
            declared=descriptor['media_type']=='model/gltf-binary'
            require(declared or magic!=b'glTF','mislabeled GLB')
            if not declared:
                return
            require(callable(self.glb_validator),'GLB reference validator unavailable')
            require(time.monotonic()<=self._media_deadline,'GLB operation deadline')
            glb_preflight(asset)
            asset.seek(0)
            raw=asset.read(descriptor['size']+1)
            require(len(raw)==descriptor['size'] and digest(raw)==descriptor['sha256'],'GLB bytes changed')
            # Reuse only within this guarded operation, after exact-byte verification.
            # Count repeated reads against the budget even when reference parsing is reused.
            self._media_checks+=1
            self._media_bytes+=len(raw)
            require(self._media_checks<=GLB_MAX_CHECKS and self._media_bytes<=GLB_MAX_BYTES,'GLB operation budget')
            if descriptor['sha256'] in self._media_validated:
                return
            try:
                accepted=self.glb_validator(raw)
            except Exception as e:
                raise StorageError('GLB reference unavailable or failed') from e
            require(accepted is True,'GLB reference rejected')
            require(time.monotonic()<=self._media_deadline,'GLB operation deadline')
            self._media_validated.add(descriptor['sha256'])

    def stage(self, raw, metadata, now, fail=lambda:None):
        with self._operation():
            packs=self._verified(raw,metadata)
            admission=self._write_admission()
            if admission is not None: admission.before_sql()
            def finish():
                self._before_commit(fail)
                if admission is not None: admission.before_commit()
            return packs.stage(raw,now,fail=finish)

    def import_archive(self, source, raw, metadata, now, limits=Limits(), fail=lambda:None, *, archive_format=PackFormat.ZIP32):
        """Legacy lab ingestion without physical variant authorization."""
        require(self._storage_quota is None,'configured quota requires signed ZIP32')
        return self._import_archive(source,raw,metadata,now,limits,fail,archive_format,None)

    def import_bound_archive(self, source, raw, metadata, now, identity, limits=Limits(),
                             fail=lambda:None, *, archive_format=PackFormat.ZIP32, quota=None):
        """Strict candidate: no missing identity, legacy fallback or unsigned digest.

        Optional ZIP quota admission applies only to the pack DB/CAS volume.
        """
        require(type(identity) is ArchiveIdentity,'physical archive identity required')
        if self._storage_quota is not None:
            require(quota is None or quota == self._storage_quota,'configured quota cannot be overridden')
            quota=self._storage_quota
        require(quota is None or (type(quota) is ZipQuota and archive_format is PackFormat.ZIP32),
                'explicit ZIP quota required')
        return self._import_archive(source,raw,metadata,now,limits,fail,archive_format,identity,quota=quota)

    def import_tholos_lab(self, source, raw, metadata, now, identity, bridge,
                          limits=Limits(), fail=lambda:None):
        """Explicit laboratory path; does not enable Tholos in the ordinary port."""
        require(self._storage_quota is None,'configured quota requires signed ZIP32')
        require(type(identity) is ArchiveIdentity, 'physical archive identity required')
        require(type(bridge) is TholosLabBridge, 'explicit lab bridge required')
        return self._import_archive(source,raw,metadata,now,limits,fail,
                                    PackFormat.THOLOS_V1,identity,bridge=bridge)

    def _import_archive(self, source, raw, metadata, now, limits, fail, archive_format, identity, *, bridge=None, quota=None):
        with self._operation():
            # Refuse unqualified formats before trust-state changes or source reads.
            require(type(archive_format) is PackFormat, 'explicit pack format required')
            require(archive_format in supported_formats() or
                    (archive_format is PackFormat.THOLOS_V1 and
                     type(bridge) is TholosLabBridge and type(identity) is ArchiveIdentity),
                    'pack format not qualified')
            limits.validate()
            # Authenticate the exact manifest closure before reading/decompressing
            # the untrusted transport. TUF state may advance even if the archive
            # is subsequently rejected; this is intentional anti-rollback behavior.
            artifact=None
            if identity is not None:
                identity.validate(limits)
                # The caller's candidate identity becomes usable only if the
                # same TUF snapshot authorizes this exact variant and closure.
                manifest(raw,self.platform)
                artifact=dict(manifest=digest(raw),format=archive_format.value,
                              sha256=identity.sha256,size=identity.size)
            packs = self._verified(raw, metadata, artifact=artifact)
            admission = None
            if quota is not None:
                db_file = self._quota_db_file()
                admission = ZipAdmission(quota,db_file,self.cas.root,limits,identity,raw,manifest(raw,self.platform))
                limits = admission.limits
            if bridge is None:
                staging = stage_pack(source, raw, self.platform, self.cas.staging, limits,
                                     archive_format=archive_format, expected_archive=identity)
            else:
                staging = stage_tholos_candidate(source, raw, self.platform, self.cas.staging, limits,
                                                 expected_archive=identity, bridge=bridge)
            with staging as staged:
                parsed = manifest(raw, self.platform)
                # Resolve authorized dependency closure and verify dependency assets
                # before publishing any candidate objects.
                for _, dep in packs.closure(parsed).values():
                    packs.verify_files(dep)
                # Validate every staged descriptor before any CAS publication.
                # Packs also revalidates CAS bytes on stage/activation and closure.
                for descriptor in parsed['assets']:
                    self._validate_media(descriptor,staged[descriptor['sha256']])
                sizes = {asset['sha256']: asset['size'] for asset in parsed['assets']}
                if admission is not None:
                    admission.before_cas()
                for asset_digest, path in sorted(staged.items()):
                    self._before_commit(lambda: None)
                    with path.open('rb') as asset:
                        if admission is None:
                            self.cas.put(asset, asset_digest, sizes[asset_digest])
                        else:
                            self.cas.put(asset, asset_digest, sizes[asset_digest],budget=admission.cas_budget)
                # CAS files have already been checked; SQL only records verified state.
                if admission is not None:
                    admission.before_sql()
                def finish():
                    self._before_commit(fail)
                    if admission is not None:
                        admission.before_commit()
                return packs.stage(raw, now, fail=finish)

    def inspect_archive_residue(self, name):
        with self._operation():
            return archive_quarantine.inspect(self.cas.staging,name)

    def quarantine_archive_residue(self, name, expected, incident):
        # Authorized maintenance only, after existing lock recovery and quiescence.
        require(self._storage_quota is None,'quota-managed quarantine requires coordinated maintenance')
        with self._operation():
            return archive_quarantine.quarantine(self.cas.staging,name,expected,incident)

    def activate(self, release_id, metadata, now, fail=lambda:None):
        with self._operation():
            row=self.db.execute('SELECT exact_manifest FROM pack_manifests WHERE release_id=?',(release_id,)).fetchone()
            require(row is not None,'unknown release')
            packs=self._verified(row[0],metadata)
            admission=self._write_admission()
            if admission is not None: admission.before_sql()
            def finish():
                self._before_commit(fail)
                if admission is not None: admission.before_commit()
            return packs.activate(release_id,now,fail=finish)
