"""Narrow integration test: actual pack registry, CAS and TUF trust bridge."""
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parent / 'sqlite-core'
sys.path.insert(0, str(CORE))
from local_cas import LocalCAS, StorageError
from trusted_pack_session import TrustSession, TrustedPacks

fixture = json.load(sys.stdin)
root = Path(fixture['dir'])
db = sqlite3.connect(root / 'packs.db')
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
cas.put(io.BytesIO(b'asset'),h,5)
trust = TrustSession(fixture['node'],HERE / 'trust_session.cjs',os.environ['TUF_MODULE'],fixture['cache'])
packs = TrustedPacks(db,cas,'win-x64',trust)
base,mid,top = map(base64.b64decode,fixture['manifests'])
metadata = lambda key: {k:base64.b64decode(v) for k,v in fixture[key].items()}
m1,m2=metadata('m1'),metadata('m2')
for raw in (base,mid): packs.stage(raw,m1,1)
release = packs.stage(top,m1,2)
assert packs.stage(top,m1,3)==release
assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(3,)
assert db.execute('SELECT count(*) FROM asset_objects').fetchone()==(1,)
assert db.execute('SELECT count(*) FROM pack_dependencies').fetchone()==(2,)

def rejected(fn):
    try: fn()
    except StorageError: return
    raise AssertionError('expected fail-closed rejection')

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
