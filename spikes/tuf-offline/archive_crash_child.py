"""Test-only subprocess entrypoint for deterministic real process termination."""
import base64
import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'sqlite-core'))
from local_cas import LocalCAS
from pack_lifecycle import Packs
from trusted_pack_session import TrustSession, TrustedPacks

def checkpoint():
    print('IMPORT_CHECKPOINT', flush=True)
    # Parent must kill us here, never proceed on normal EOF.
    sys.stdin.readline()
    raise AssertionError('checkpoint released without process termination')

def main():
    fixture = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    phase, index = sys.argv[2], int(sys.argv[3])
    root = Path(fixture['dir'])
    raw = base64.b64decode(fixture['manifests'][index], validate=True)
    metadata = {k: base64.b64decode(v, validate=True) for k,v in fixture['m1'].items()}
    db = sqlite3.connect(root / 'packs.db', cached_statements=0)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    trust = TrustSession(fixture['node'], HERE / 'trust_session.cjs', os.environ['TUF_MODULE'],
                         fixture['cache'], fixture['anchorPath'], fixture['identity'])
    packs = TrustedPacks(db, LocalCAS(root / 'cas'), 'win-x64', trust)
    if phase == 'after-commit':
        # Hook the real SQL stage result in this disposable process only.
        original = Packs.stage
        def stage_then_pause(self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            assert not self.db.in_transaction
            checkpoint()
            return result
        Packs.stage = stage_then_pause
    elif phase != 'before-commit':
        raise ValueError('unknown phase')
    with (root / 'candidate.zip').open('rb') as source:
        packs.import_archive(source, raw, metadata, 1,
                             fail=checkpoint if phase == 'before-commit' else lambda: None)
    raise AssertionError('test did not reach checkpoint')

if __name__ == '__main__':
    main()
