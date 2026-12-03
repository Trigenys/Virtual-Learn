"""Narrow integration test: actual pack registry, CAS and TUF trust bridge."""
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parent / 'sqlite-core'
sys.path.insert(0, str(CORE))
from local_cas import LocalCAS, StorageError
from trusted_pack_session import TrustSession, TrustedPacks, recover_operation_lock

fixture = json.load(sys.stdin)
root = Path(fixture['dir'])
db = sqlite3.connect(root / 'packs.db',cached_statements=0)
db.execute('PRAGMA foreign_keys=ON')
db.execute('PRAGMA recursive_triggers=ON')
# Use the real content_releases DDL, not a separate schema definition.
ddl = (CORE / '001_autonomous_core.sql').read_text()
match = re.search(r'CREATE TABLE content_releases \([\s\S]*?\) STRICT;', ddl)
assert match
for script in (match.group(), *( (CORE / n).read_text() for n in ('013_asset_registry.sql','014_pack_lifecycle.sql'))):
    db.executescript(script)
cas = LocalCAS(root / 'cas')
h = hashlib.sha256(b'asset').hexdigest()
trust = TrustSession(fixture['node'],HERE / 'trust_session.cjs',os.environ['TUF_MODULE'],fixture['cache'],fixture['anchorPath'],fixture['identity'])
packs = TrustedPacks(db,cas,'win-x64',trust)
base,mid,top = map(base64.b64decode,fixture['manifests'])
metadata = lambda key: {k:base64.b64decode(v) for k,v in fixture[key].items()}
m1,m2=metadata('m1'),metadata('m2')
# Real signed metadata + archive ingestion, not a fixture authorization callback.
def write_archive(raw, data=b'asset'):
    path = root / 'candidate.zip'
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json', raw)
        z.writestr('assets/'+h, data)
    return path

def import_candidate(raw, data=b'asset', fail=lambda:None):
    path = write_archive(raw, data)
    with path.open('rb') as source:
        return packs.import_archive(source, raw, m1, 1, fail=fail)

def no_registration():
    return db.execute('SELECT count(*) FROM installed_packs').fetchone()==(0,)

def must_reject(fn):
    try: fn()
    except StorageError: return
    raise AssertionError('expected rejection')

# Neither malformed bytes nor a different exact manifest may reach CAS/SQL.
must_reject(lambda:import_candidate(base,b'wrong'))
assert no_registration() and not list(cas.objects.rglob(h))
must_reject(lambda:import_candidate(base+b' '))
assert no_registration() and not list(cas.objects.rglob(h))
# Force an actual SQL rollback after CAS publication: verified bytes may remain
# orphaned, but no release is registered and the same archive can be retried.
def interrupt_import(): raise RuntimeError('import interrupted')
try: import_candidate(base,fail=interrupt_import)
except RuntimeError as e: assert str(e)=='import interrupted'
else: raise AssertionError('expected import interruption')
assert no_registration() and db.execute('SELECT count(*) FROM asset_objects').fetchone()==(0,)
assert cas.verify(h,5).read_bytes()==b'asset'
assert not list(cas.staging.iterdir())
base_release=import_candidate(base)
assert import_candidate(base)==base_release
assert db.execute('SELECT state FROM installed_packs WHERE release_id=?',(base_release,)).fetchone()==('verified',)
assert not list(cas.staging.iterdir())
packs.stage(mid,m1,1)
release = import_candidate(top)
assert import_candidate(top)==release
assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(3,)
assert db.execute('SELECT count(*) FROM asset_objects').fetchone()==(1,)
assert db.execute('SELECT count(*) FROM pack_dependencies').fetchone()==(2,)

def rejected(fn):
    try: fn()
    except StorageError: return
    raise AssertionError('expected fail-closed rejection')

# Independent process holding the same DB lock: no timing-based sleep, explicit handshake.
child_code = """
import sys
sys.path[:0]=[sys.argv[1],sys.argv[2]]
from trusted_pack_session import operation_lock
with operation_lock(sys.argv[3]):
    print('locked',flush=True)
    sys.stdin.readline()
"""
with subprocess.Popen([sys.executable,'-c',child_code,str(HERE),str(CORE),str(root/'packs.db')],
                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
    try:
        assert child.stdout.readline().strip()=='locked'
        rejected(lambda:packs.activate(release,m1,4))
        rejected(lambda:recover_operation_lock(root/'packs.db',fixture['cache'],'live-writer',root/'recovery.log'))
        assert db.execute('SELECT state FROM installed_packs WHERE release_id=?',(release,)).fetchone()==('verified',)
    finally:
        child.stdin.close()
        assert child.wait(timeout=5)==0
# Real abrupt process death leaves an orphan. Never break based on age or PID alone.
child = subprocess.Popen([sys.executable,'-c',child_code,str(HERE),str(CORE),str(root/'packs.db')],
                         stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
    assert child.stdout.readline().strip()=='locked'
    child.kill()
    child.wait(timeout=5)
    rejected(lambda:packs.activate(release,m1,4))
finally:
    if child.poll() is None:
        child.kill();child.wait(timeout=5)
    child.stdin.close();child.stdout.close()
# Test fixture is exclusively owned by this test and all child processes are confirmed dead.
# Production recovery is an authorized maintenance procedure, never automatic lock breaking.
recover_operation_lock(root/'packs.db',fixture['cache'],'test-killed-child',root/'recovery.log')
assert 'test-killed-child' in (root/'recovery.log').read_text()
rejected(lambda:cas.put(io.BytesIO(b'asset'),h,5))
try: db.execute("UPDATE installed_packs SET state='active' WHERE release_id=?",(release,))
except sqlite3.DatabaseError: pass
else: raise AssertionError('unmediated SQL write allowed')
# Inject failure inside activation; subsequent operation proves cooperative locks released.
def interrupted(): raise RuntimeError('injected rollback')

try: packs.activate(release,m1,4,fail=interrupted)
except RuntimeError: pass
else: raise AssertionError('expected interruption')
assert db.execute('SELECT state FROM installed_packs WHERE release_id=?',(release,)).fetchone()==('verified',)
cas.path(h).write_bytes(b'wrong')
rejected(lambda:packs.activate(release,m1,5))
assert db.execute('SELECT state FROM installed_packs WHERE release_id=?',(release,)).fetchone()==('verified',)
cas.path(h).write_bytes(b'asset') # test-only controlled repair
packs.activate(release,m1,6)
assert db.execute('SELECT version FROM vw_active_packs WHERE pack_code=?',('pct',)).fetchone()==('1',)
# A previously authorized leaf is absent from the new signed repository snapshot.
rejected(lambda:packs.activate(release,m2,7))
assert db.execute('SELECT state FROM installed_packs WHERE release_id=?',(release,)).fetchone()==('active',)
rejected(lambda:packs.activate(release,m1,8)) # metadata rollback, even for already active release
assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
db.close()
print('verified stage/activate, dedup, rollback, corrupt CAS, revoked leaf and stale metadata')
