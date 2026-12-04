"""Opt-in ST-07 lab adapter. The ordinary format port stays ZIP-only."""
import hashlib
import math
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from local_cas import CHUNK, StorageError, plain_path
from pack_archive import ArchiveIdentity, Limits, archive_snapshot
from pack_lifecycle import check, manifest

@dataclass(frozen=True)
class TholosLabBridge:
    """Trusted, separately provisioned executable; never supplied by a pack."""
    executable: Path

    def run(self, snapshot, output, args, deadline):
        path = Path(self.executable)
        check(path.is_absolute() and path.is_file(), 'lab bridge unavailable')
        remaining = deadline - time.monotonic()
        check(remaining > 0 and math.isfinite(remaining), 'archive deadline')
        snapshot.seek(0)
        try:
            subprocess.run([str(path), *args], stdin=snapshot, stdout=output,
                           stderr=subprocess.DEVNULL, shell=False, close_fds=True,
                           timeout=remaining, check=True)
        except (OSError, subprocess.SubprocessError) as e:
            raise StorageError('lab bridge rejected') from e

@contextmanager
def stage_tholos_candidate(source, raw_manifest, platform, staging_root, limits=Limits(),
                           *, expected_archive, bridge):
    """Only for a caller that has authenticated the exact physical variant.
    No publication; the trusted native bridge has a fixed bounded profile.
    """
    limits.validate()
    check(type(expected_archive) is ArchiveIdentity, 'physical archive identity required')
    expected_archive.validate(limits)
    check(type(bridge) is TholosLabBridge, 'explicit lab bridge required')
    parsed = manifest(raw_manifest, platform)
    assets = {}
    for asset in parsed['assets']:
        h, n = asset['sha256'], asset['size']
        check(n <= limits.object and assets.setdefault(h, n) == n, 'asset size')
    allowed = {'manifest.json': len(raw_manifest)}
    allowed.update({'assets/' + h: n for h, n in assets.items()})
    check(len(allowed) <= limits.entries and sum(allowed.values()) <= limits.total, 'pack budget')
    root = Path(staging_root).absolute()
    plain_path(root, directory=True)
    deadline = time.monotonic() + limits.seconds

    def budget(n=0):
        check(time.monotonic() <= deadline, 'archive deadline')
        check(shutil.disk_usage(root).free >= limits.reserve + n, 'disk reserve')

    with tempfile.TemporaryDirectory(prefix='pack-import-', dir=root) as directory:
        work = Path(directory)
        try:
            with archive_snapshot(source, work, limits, budget,
                                  expected_archive=expected_archive) as snapshot:
                # The bridge emits only canonical names and lengths from its
                # already validated tables. No archive path is used as a path.
                expected = ''.join(f'{name}\t{allowed[name]}\n' for name in sorted(allowed)).encode('ascii')
                budget(len(expected))
                with tempfile.TemporaryFile(mode='w+b', dir=work) as inventory:
                    bridge.run(snapshot, inventory, ['inventory'], deadline)
                    inventory.seek(0)
                    check(inventory.read(len(expected)+1) == expected, 'archive inventory mismatch')
                staged = {}
                for name in ['manifest.json'] + sorted(n for n in allowed if n != 'manifest.json'):
                    size = allowed[name]
                    budget(size)
                    dst = work / ('manifest.bin' if name == 'manifest.json' else name[7:])
                    with dst.open('xb') as sink:
                        bridge.run(snapshot, sink, ['read', name, str(size)], deadline)
                        sink.flush()
                        os.fsync(sink.fileno())
                    check(dst.stat().st_size == size, 'decoded size mismatch')
                    h = hashlib.sha256()
                    with dst.open('rb') as decoded:
                        while chunk := decoded.read(CHUNK):
                            budget()
                            h.update(chunk)
                    if name == 'manifest.json':
                        check(dst.read_bytes() == raw_manifest, 'manifest differs from exact candidate')
                    else:
                        check(h.hexdigest() == name[7:], 'asset digest mismatch')
                        staged[name[7:]] = dst
                budget()
        except OSError as e:
            raise StorageError('Tholos candidate staging failed') from e
        yield staged
