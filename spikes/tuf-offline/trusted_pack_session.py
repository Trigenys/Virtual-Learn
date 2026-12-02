"""Experimental bridge to existing Packs; one verified TUF snapshot per operation."""
import base64
import hashlib
import json
import subprocess
import os
from contextlib import contextmanager, ExitStack
from pathlib import Path
from local_cas import StorageError
from pack_lifecycle import Packs, manifest

LIMIT = 262144
BUDGET = 8 * 1024 * 1024

def digest(raw): return hashlib.sha256(raw).hexdigest()

def require(ok, msg):
    if not ok: raise StorageError(msg)

class TrustSession:
    def __init__(self, node, script, module, cache):
        self.command = [str(Path(p).absolute()) for p in (node, script, module, cache)]

    def authorize(self, metadata, raws):
        require(type(metadata) is dict and len(metadata) <= 64 and 1 <= len(raws) <= 257, 'batch bounds')
        values = list(metadata.values()) + list(raws)
        require(all(type(b) is bytes and 0 < len(b) <= LIMIT for b in values) and sum(map(len, values)) <= BUDGET, 'batch size')
        enc = lambda b: base64.b64encode(b).decode('ascii')
        request = json.dumps(dict(metadata={k:enc(v) for k,v in metadata.items()},manifests=[enc(b) for b in raws])).encode()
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
def operation_lock(resource):
    """Cooperative local writer lock. Orphans deliberately fail closed; no age/PID auto-break."""
    p=Path(resource).resolve()
    lock=p.with_name(p.name+'.pack-operation-lock')
    try:
        lock.mkdir(mode=0o700)
    except OSError as e:
        raise StorageError('pack operation lock unavailable') from e
    try:
        yield
    finally:
        lock.rmdir()

class TrustedPacks:
    """Only this experimental entry point may stage/activate with a real trust session.

    Single trusted writer; no concurrent mutation of pack DB/CAS/cache. The
    underlying Packs remains available for legacy fixture tests only.
    """
    def __init__(self, db, cas, platform, trust):
        self.db,self.cas,self.platform,self.trust=db,cas,platform,trust

    @contextmanager
    def _operation(self):
        db_file=self.db.execute('PRAGMA database_list').fetchone()[2]
        require(bool(db_file),'persistent pack database required')
        resources={Path(p).resolve() for p in (db_file,self.cas.root,self.trust.command[-1])}
        # Same lock ordering for overlapping configurations; no wait, release acquired locks on conflict.
        with ExitStack() as stack:
            for resource in sorted(resources,key=lambda p:os.path.normcase(str(p))):
                stack.enter_context(operation_lock(resource))
            yield

    def _verified(self, raw, metadata):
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
        verified=self.trust.authorize(metadata,list(found.values()))
        require(verified==frozenset(found),'incomplete closure authorization')
        # Existing lifecycle rechecks dependency conflicts and hashes, CAS, SQL and activation.
        # The snapshot authorization is scoped to this call; never persisted as a bypass.
        return Packs(self.db,self.cas,self.platform,lambda b:digest(b) in verified)

    def stage(self, raw, metadata, now, fail=lambda:None):
        with self._operation():
            return self._verified(raw,metadata).stage(raw,now,fail=fail)

    def activate(self, release_id, metadata, now, fail=lambda:None):
        with self._operation():
            row=self.db.execute('SELECT exact_manifest FROM pack_manifests WHERE release_id=?',(release_id,)).fetchone()
            require(row is not None,'unknown release')
            return self._verified(row[0],metadata).activate(release_id,now,fail=fail)
