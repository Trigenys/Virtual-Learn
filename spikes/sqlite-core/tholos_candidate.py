"""Opt-in ST-07 lab adapter. The ordinary format port stays ZIP-only."""
import hashlib
import math
import os
import shutil
import subprocess
import struct
import tempfile
import threading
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
    batch: bool = True
    streaming: bool = False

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
    def stream(self, snapshot, args, deadline):
        """One trusted, direct child; stdout only, no unbounded communicate().
        The watchdog kills a stalled producer to release a blocking pipe read.
        The OS may still delay process creation/termination or filesystem I/O.
        """
        path = Path(self.executable)
        check(path.is_absolute() and path.is_file(), 'lab bridge unavailable')
        remaining = deadline - time.monotonic()
        check(remaining > 0 and math.isfinite(remaining), 'archive deadline')
        snapshot.seek(0)
        try:
            proc = subprocess.Popen([str(path), *args], stdin=snapshot,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    shell=False, close_fds=True)
        except OSError as e:
            raise StorageError('lab bridge unavailable') from e
        expired = threading.Event()

        def interrupt():
            expired.set()
            try:
                proc.kill()
            except ProcessLookupError:
                pass

        watchdog = threading.Timer(max(0, deadline - time.monotonic()), interrupt)
        watchdog.start()
        try:
            yield proc.stdout
            check(not expired.is_set() and time.monotonic() < deadline, 'archive deadline')
            try:
                code = proc.wait(timeout=max(0, deadline-time.monotonic()))
            except subprocess.TimeoutExpired as e:
                raise StorageError('archive deadline') from e
            check(code == 0 and not expired.is_set() and time.monotonic() < deadline,
                  'lab bridge rejected or deadline')
        finally:
            watchdog.cancel()
            watchdog.join()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stdout.close()


def _verify_object(dst, name, size, raw_manifest, budget):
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


def _consume_batch(response, work, allowed, raw_manifest, budget, expected):
    check(response.read(4) == b'VLB1', 'batch version mismatch')
    header = response.read(4)
    check(len(header) == 4 and struct.unpack('<I', header)[0] == len(expected), 'batch inventory size')
    check(response.read(len(expected)) == expected, 'archive inventory mismatch')
    staged = {}
    for name in ['manifest.json'] + sorted(n for n in allowed if n != 'manifest.json'):
        size = allowed[name]
        budget(size)
        dst = work / ('manifest.bin' if name == 'manifest.json' else name[7:])
        h = hashlib.sha256()
        with dst.open('xb') as sink:
            remaining = size
            while remaining:
                data = response.read(min(CHUNK, remaining))
                check(bool(data), 'short batch object')
                budget(len(data))
                check(sink.write(data) == len(data), 'short stage write')
                h.update(data)
                remaining -= len(data)
            sink.flush()
            os.fsync(sink.fileno())
        check(dst.stat().st_size == size, 'decoded size mismatch')
        if name == 'manifest.json':
            check(dst.read_bytes() == raw_manifest, 'manifest differs from exact candidate')
        else:
            check(h.hexdigest() == name[7:], 'asset digest mismatch')
            staged[name[7:]] = dst
    check(not response.read(1), 'trailing batch bytes')
    budget()
    return staged


def _stage_batch(bridge, snapshot, work, allowed, raw_manifest, budget, deadline):
    expected = ''.join(f'{name}\t{allowed[name]}\n' for name in sorted(allowed)).encode('ascii')
    check(len(expected) <= 24576, 'batch inventory budget')
    args = ['batch', expected.decode('ascii')]
    if bridge.streaming:
        # The pipe supplies backpressure. Only the bounded frame and final
        # staged objects exist; no second complete on-disk response.
        budget(sum(allowed.values()))
        with bridge.stream(snapshot, args, deadline) as response:
            staged = _consume_batch(response, work, allowed, raw_manifest, budget, expected)
        return staged
    # Explicit spool control; native output is bounded by the fixed profile.
    budget(8 + len(expected) + 2 * sum(allowed.values()))
    with tempfile.TemporaryFile(mode='w+b', dir=work) as response:
        bridge.run(snapshot, response, args, deadline)
        response.seek(0, os.SEEK_END)
        check(response.tell() == 8 + len(expected) + sum(allowed.values()), 'batch length mismatch')
        response.seek(0)
        return _consume_batch(response, work, allowed, raw_manifest, budget, expected)


@contextmanager
def stage_tholos_candidate(source, raw_manifest, platform, staging_root, limits=Limits(),
                           *, expected_archive, bridge):
    """Only for a caller that has authenticated the exact physical variant.
    No publication; the trusted native bridge has a fixed bounded profile.
    """
    limits.validate()
    check(type(expected_archive) is ArchiveIdentity, 'physical archive identity required')
    expected_archive.validate(limits)
    check(type(bridge) is TholosLabBridge and type(bridge.batch) is bool and
          type(bridge.streaming) is bool and (bridge.batch or not bridge.streaming),
          'explicit lab bridge required')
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
                if bridge.batch:
                    staged = _stage_batch(bridge, snapshot, work, allowed, raw_manifest, budget, deadline)
                else:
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
