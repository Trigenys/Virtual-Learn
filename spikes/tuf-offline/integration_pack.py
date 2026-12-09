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
import queue
import threading
import zipfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CORE = HERE.parent / 'sqlite-core'
sys.path.insert(0, str(CORE))
from local_cas import LocalCAS, StorageError
from content_format import PackFormat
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

# Authorization must precede parser invocation, not merely publication.
# Use the actual signed TUF fixture; an assertion from the sentinel is fatal.
with patch('trusted_pack_session.stage_pack', side_effect=AssertionError('parser reached before authorization')) as parser:
    must_reject(lambda:packs.import_archive(None,base+b' ',m1,1))
    parser.assert_not_called()
assert no_registration() and not list(cas.staging.iterdir()) and not list(cas.objects.rglob(h))
# A recognized but disabled format must not touch the trust cache or parser.
with patch.object(trust,'authorize',side_effect=AssertionError('unsupported format reached trust')) as authorizer, \
     patch('trusted_pack_session.stage_pack',side_effect=AssertionError('unsupported format reached parser')) as parser:
    for fmt in (PackFormat.THOLOS_V1,'zip32',None):
        must_reject(lambda:packs.import_archive(None,base,m1,1,archive_format=fmt))
    authorizer.assert_not_called()
    parser.assert_not_called()
assert no_registration() and not list(cas.staging.iterdir()) and not list(cas.objects.rglob(h))
print('PASS authorization before archive parser and unsupported format refusal',flush=True)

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
# Systematic bounded process-death experiments using the existing signed fixture,
# real SQL/CAS and the same kernel guards. The active base must survive both.
packs.activate(base_release,m1,1)
fixture_file = root / 'archive-crash-fixture.json'
fixture_file.write_text(json.dumps(fixture),encoding='utf-8')
resources = sorted({(root/'packs.db').resolve(),cas.root.resolve(),
                    Path(fixture['cache']).resolve()},key=lambda p:os.path.normcase(str(p)))

def registry_snapshot():
    return (db.execute('SELECT manifest_digest,state FROM content_releases JOIN installed_packs USING(release_id) ORDER BY manifest_digest').fetchall(),
            db.execute('SELECT count(*) FROM installation_operations').fetchone(),
            db.execute('SELECT count(*) FROM asset_objects').fetchone(),
            db.execute('SELECT count(*) FROM pack_dependencies').fetchone())

def staged_inventory():
    # Read-only inventory in our isolated, quiescent test root. No GC or unlink.
    result = set()
    for path in cas.staging.iterdir():
        if path.name.startswith('pack-import-'):
            from local_cas import plain_path
            plain_path(path,directory=True)
            result.add(path.name)
    return result

def kill_import(raw,index,phase):
    write_archive(raw)
    before = staged_inventory()
    snapshot = registry_snapshot()
    with (root/('crash-'+phase+'.log')).open('w+b') as log:
        proc = subprocess.Popen([sys.executable,'-u',str(HERE/'archive_crash_child.py'),
                                str(fixture_file),phase,str(index)],stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE,stderr=log,text=True)
        result = queue.Queue()
        reader = threading.Thread(target=lambda:result.put(proc.stdout.readline()),daemon=True)
        reader.start()
        try:
            assert result.get(timeout=15).strip()=='IMPORT_CHECKPOINT',phase
            # Live writer blocks maintenance, independently of wall clock/PID.
            must_reject(lambda:recover_operation_lock(root/'packs.db',fixture['cache'],
                        'live-import',root/'archive-recovery.log'))
            proc.kill()
            assert proc.wait(timeout=10)!=0
        finally:
            if proc.poll() is None:
                proc.kill();proc.wait(timeout=10)
            proc.stdin.close();reader.join(timeout=5);proc.stdout.close()
        log.seek(0)
        assert not log.read(),phase
    # Crash leaves all operation markers and private staging; admission fails closed.
    must_reject(lambda:import_candidate(raw))
    for resource in resources:
        assert resource.with_name(resource.name+'.pack-operation-lock').is_dir()
    assert len(staged_inventory()-before)==1
    assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert db.execute("SELECT state FROM installed_packs WHERE release_id=?",(base_release,)).fetchone()==('active',)
    row=db.execute('SELECT release_id,state FROM content_releases JOIN installed_packs USING(release_id) WHERE manifest_digest=?',(hashlib.sha256(raw).digest(),)).fetchone()
    if phase=='before-commit':
        assert row is None and registry_snapshot()==snapshot
    else:
        assert row is not None and row[1]=='verified'
        assert db.execute('SELECT count(*) FROM installation_operations').fetchone()[0]==snapshot[1][0]+1
    # Only this disposable fixture is authorized and all child writers are dead.
    # Existing maintenance path, no new recovery bypass and no orphan deletion.
    for resource in resources:
        recover_operation_lock(resource,fixture['cache'],'archive-test-'+phase,root/'archive-recovery.log')
    assert all(not resource.with_name(resource.name+'.pack-operation-lock').exists() for resource in resources)
    release_id=import_candidate(raw)
    if row is not None:
        assert release_id==row[0]
    after=registry_snapshot()
    assert import_candidate(raw)==release_id and registry_snapshot()==after
    assert cas.verify(h,5).read_bytes()==b'asset'
    assert len(staged_inventory()-before)==1
    assert db.execute("SELECT state FROM installed_packs WHERE release_id=?",(release_id,)).fetchone()==('verified',)
    print('PASS archive process death '+phase,flush=True)
    return release_id

kill_import(mid,1,'before-commit')
release=kill_import(top,2,'after-commit')
assert len(staged_inventory())==2
# Quarantine only selected real crash residues, retaining all evidence.
from unittest.mock import patch
residues=sorted(staged_inventory())
before_quarantine=registry_snapshot()
first,second=residues
snap=packs.inspect_archive_residue(first)
must_reject(lambda:packs.quarantine_archive_residue(first,'0'*64,'wrong-digest'))
must_reject(lambda:packs.inspect_archive_residue('../packs.db'))
assert first in staged_inventory()
record=packs.quarantine_archive_residue(first,snap['sha256'],'archive-crash-first')
assert record['inventory']==snap
assert not (cas.staging/first).exists()
assert (cas.staging/record['destination']).is_dir()
assert json.loads((cas.staging/(record['destination']+'.json')).read_text())==record
must_reject(lambda:packs.quarantine_archive_residue(first,snap['sha256'],'repeat'))
snap2=packs.inspect_archive_residue(second)
# An actual failure before rename must retain the source and durable intent.
with patch('archive_quarantine.os.rename',side_effect=OSError('injected rename failure')):
    must_reject(lambda:packs.quarantine_archive_residue(second,snap2['sha256'],'archive-crash-second'))
assert second in staged_inventory()
assert (cas.staging/('quarantine-'+second+'.json')).is_file()
assert not (cas.staging/('quarantine-'+second)).exists()
must_reject(lambda:packs.quarantine_archive_residue(second,snap2['sha256'],'blind-retry'))
assert registry_snapshot()==before_quarantine
assert cas.verify(h,5).read_bytes()==b'asset'
assert db.execute("SELECT state FROM installed_packs WHERE release_id=?",(base_release,)).fetchone()==('active',)
print('PASS archive residue quarantine, intent and failed rename',flush=True)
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
