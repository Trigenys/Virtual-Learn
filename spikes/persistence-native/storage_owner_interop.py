"""Exercise real Storage entry points on disposable DB06 fixtures only."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path
import migration_runner as runner
import dc03_runtime
import storage_dc03_bridge as bridge
import storage_gc_audit as gc
import storage_gc_journal as journal_api
import storage_consistent_backup as backup
import storage_retention_audit as retention
from dc03_connections import Busy
from dc03_owner import InstallationOwner, MARKER
from dc03_test_fixtures import prepare_private_fixture
from dc02_connection_factory import Installation, ReferenceFactory
from dc03_storage_integration_test import POLICY, GROWTH, LIMITS
from storage_admission import ZipQuota
from derived_cache import CacheKey
from local_cas import LocalCAS

composed=Path(os.environ["VL_STORAGE_COMPOSED"]).resolve()
for module in (runner,dc03_runtime,bridge,gc,journal_api,backup,retention):
    assert Path(module.__file__).resolve().parent==composed
phase,letter,mode=sys.argv[1:]
assert letter in ("A","S","T") and mode in ("wal","delete")
root=Path(os.environ["VL_STORAGE_FIXTURES"]).resolve()/f"{letter}-{mode}"
assert (root/"reference.sqlite").is_file() and (root/"candidate.sqlite").is_file()
dest=root.parent/f"{root.name}-backup"
installation=Installation(root,Path("candidate.sqlite"),runner.APPLICATION_ID[letter],9,mode)

def pool():
    return dc03_runtime.RuntimeConnections(ReferenceFactory(installation),**LIMITS)

def deny(name,operation):
    try:
        operation()
    except Busy:
        print("STORAGE_OWNER_DENIED",name,flush=True)
    else:
        raise AssertionError(f"owner unexpectedly admitted: {name}")

if phase=="prepare":
    with InstallationOwner(root):
        LocalCAS(root/"cas")
        (root/"cache"/"derived-v1").mkdir(parents=True)
        (root/"trust").mkdir()
        (root/"gc-audit").mkdir()  # required by the existing ST10 fixture contract
    dest.mkdir(mode=0o700)
    prepare_private_fixture(dest)
    (dest/MARKER).write_bytes(b"0")
    (dest/MARKER).chmod(0o600)
elif phase=="deny":
    def denied_pool():
        value=pool()
        value.close(10)
    deny("runtime-pack-cache",denied_pool)
    deny("migration",lambda:bridge.migrate_owned(installation,runner,letter,policy=POLICY,
         sql_growth=GROWTH,backup_growth=8*1024**2,app_version="storage-interop"))
    deny("cache-recovery",lambda:bridge.recover_cache_offline(installation,policy=POLICY))
    deny("gc-audit",lambda:gc.audit_offline(installation))
    deny("gc-journal",lambda:journal_api.observe(installation,policy=POLICY))
    deny("backup",lambda:backup.create_backup(installation,dest,require_distinct_volume=False))
    deny("retention",lambda:retention.inspect_offline(installation))
    assert {p.name for p in dest.iterdir()}=={MARKER}
    assert not list((root/"cas"/"objects").iterdir())
    assert not list((root/"cache"/"derived-v1").iterdir())
    assert not list((root/"gc-audit").iterdir())
elif phase=="positive":
    data=b"storage-owner-interop"
    digest=hashlib.sha256(data).hexdigest()
    raw=json.dumps(dict(v=1,pack="storage-interop",version="1",platform="win-x64",sequence=1,
        assets=[dict(sha256=digest,size=len(data),media_type="application/octet-stream",purpose="fixture")],
        dependencies=[]),separators=(",",":")).encode()
    class FixtureTrust:
        cache=root/"trust"
        def authorize(self,metadata,raws,*,artifact=None):
            assert metadata=={"fixture":b"approved"} and raws==[raw] and artifact is None
            return frozenset([hashlib.sha256(raw).hexdigest()])
    runtime=pool()
    try:
        assert bridge.submit_sql(runtime,lambda db:db.execute(
            "INSERT INTO policy_versions VALUES (?,?,?,?,?,?,?)",
            (b"q"*16,1,"fixture",b"s"*16,"{}",b"d"*32,1)).rowcount,
            size=256,policy=POLICY,growth=GROWTH).result(10)==1
        writer=bridge.PackWriter(runtime,quota=ZipQuota(POLICY,GROWTH),trust=FixtureTrust(),platform="win-x64")
        assert writer.put_asset(data,digest,size=len(data)).result(15).read_bytes()==data
        release=writer.stage(raw,{"fixture":b"approved"},1,size=4096).result(15)
        writer.activate(release,{"fixture":b"approved"},2,size=4096).result(15)
        cache=bridge.CacheWriter(runtime,policy=POLICY)
        key=CacheKey(hashlib.sha256(data).hexdigest(),"thumbnail","1",hashlib.sha256(b"params").hexdigest())
        assert cache.put(key,b"derived",size=256).result(10)
        assert cache.get(key,size=256).result(10)==b"derived"
        # Publish only a synchronization marker, while the actual Python runtime owns root.
        with (root/"storage.ready").open("xb") as f:
            f.write(b"1");f.flush();os.fsync(f.fileno())
        deadline=time.monotonic()+20
        while not (root/"storage.release").exists():
            if time.monotonic()>=deadline: raise TimeoutError("native exclusion boundary")
            time.sleep(.01)
    finally:
        assert runtime.close(10)
    report=gc.audit_offline(installation)
    assert digest in report["registered_protected"] and report["delete_authorized"] is False
    record=journal_api.observe(installation,policy=POLICY)
    assert record["delete_authorized"] is False and record["quota_release_authorized"] is False
    saved=backup.create_backup(installation,dest,require_distinct_volume=False)
    checked=backup.verify_backup(dest)
    # create_backup returns Python tuples; verify_backup decodes persisted JSON arrays.
    assert saved["assets"]==[(digest,len(data))]
    assert checked["assets"]==[[digest,len(data)]]
    assert saved["manifests"]==[(release.hex(),hashlib.sha256(raw).hexdigest())]
    assert checked["manifests"]==[[release.hex(),hashlib.sha256(raw).hexdigest()]]
    assert checked==json.loads(json.dumps(saved))
    assert checked["database"]==saved["database"]
    result=retention.inspect_offline(installation)
    assert result["profile"]==letter and result["delete_authorized"] is False and result["export_authorized"] is False
    bridge.recover_cache_offline(installation,policy=POLICY)
    print("STORAGE_OWNER_POSITIVE",letter,mode,flush=True)
else:
    raise AssertionError("unknown fixture phase")
