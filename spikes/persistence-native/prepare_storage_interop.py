"""Compose only the exact existing Storage reference sources needed by the lab."""
import os
import subprocess
import shutil
from pathlib import Path

target=Path(os.environ["VL_STORAGE_COMPOSED"])
assert target.is_absolute() and not target.exists()
target.mkdir()
inputs=[
    (Path(os.environ["VL_STORAGE_REFERENCE"]), "715db940de2cbf9ce01c34b221bfe8fff6fab1ce", [
        "local_cas.py","storage_quota.py","storage_inventory.py","storage_dc03_bridge.py",
        "dc03_storage_integration_test.py","storage_admission.py","derived_cache.py",
        "storage_gc_audit.py","storage_retention_audit.py","storage_consistent_backup.py",
        "storage_sealed_backup.py","storage_gc_journal.py","storage_gc_authors.py",
        "portable_bundle.py","exchange_spike.py","pack_lifecycle.py","pack_archive.py",
        "content_format.py","glb_preflight.py","tholos_candidate.py","trusted_pack_session.py","archive_quarantine.py"]),
    (Path(os.environ["VL_DC03_REFERENCE"]), "cfe395cf4a34ae787b4439972fa1ac114666b326", [
        "dc02_connection_factory.py","dc03_connections.py","dc03_owner.py","dc03_runtime.py",
        "dc03_wal.py","dc03_windows_security.py","dc03_test_fixtures.py","dc02_profile_admission.py"]),
    (Path(os.environ["VL_DB06_REFERENCE"]), "eaa99520162519eb92bcafe7c7f468c4934ce5e7", [
        "migration_runner.py","migration_durability.py","profile_schema.py"]),
]
def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
for root,revision,names in inputs:
    assert git(root,"rev-parse","HEAD")==revision
    if root==inputs[-1][0]:
        names=names+sorted(p.name for p in (root/"spikes/sqlite-core").glob("*.sql"))
    for name in names:
        folder="tuf-offline" if name in ("trusted_pack_session.py","archive_quarantine.py") else "sqlite-core"
        relative=f"spikes/{folder}/{name}"
        dest=target/name
        assert not dest.exists()
        shutil.copyfile(root/relative,dest)
        assert git(root,"rev-parse",f"HEAD:{relative}")==git(root,"hash-object",f"--path={relative}",str(dest))
        print("SOURCE",name,git(root,"rev-parse",f"HEAD:{relative}"),flush=True)
