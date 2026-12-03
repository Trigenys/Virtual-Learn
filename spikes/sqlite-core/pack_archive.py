"""ST-07 laboratory ZIP staging; no signature decision, CAS mutation or activation."""
import hashlib
import os
import shutil
import stat
import tempfile
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from local_cas import CHUNK, StorageError, plain_path
from pack_lifecycle import manifest, check

@dataclass(frozen=True)
class Limits:
    archive: int = 16 * 1024 * 1024
    total: int = 64 * 1024 * 1024
    object: int = 16 * 1024 * 1024
    entries: int = 257
    reserve: int = 64 * 1024 * 1024
    seconds: int = 30

    def validate(self):
        check(all(type(v) is int and v > 0 for v in vars(self).values()), 'invalid archive limits')
        check(self.archive <= 16 * 1024 * 1024 and self.total <= 64 * 1024 * 1024
              and self.object <= self.total and self.entries <= 257 and self.seconds <= 30,
              'laboratory ceiling')

@contextmanager
def staged_archive(source, raw_manifest, platform, staging_root, limits=Limits()):
    """Caller owns a private staging root and open regular source.

    Exact manifest bytes are supplied by caller, not trusted from ZIP. Only
    candidate bytes returned during context lifetime; caller must authorize
    separately before publishing to CAS. No filesystem names from the archive
    are ever used as paths. Deadline/free-space checks are cooperative, not
    hard process isolation or disk reservation.
    """
    limits.validate()
    parsed = manifest(raw_manifest, platform)
    expected = {}
    for asset in parsed['assets']:
        digest, size = asset['sha256'], asset['size']
        check(size <= limits.object, 'object limit')
        check(expected.setdefault(digest, size) == size, 'conflicting asset size')
    check(len(expected) + 1 <= limits.entries, 'entry limit')
    check(sum(expected.values()) + len(raw_manifest) <= limits.total, 'total limit')
    root = Path(staging_root).absolute()
    plain_path(root, directory=True)
    initial = os.fstat(source.fileno())
    check(stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1 and
          not (getattr(initial, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)),
          'source not private regular file')
    check(0 < initial.st_size <= limits.archive, 'compressed archive limit')
    deadline = time.monotonic() + limits.seconds

    def budget(n=0):
        check(time.monotonic() <= deadline, 'archive deadline')
        check(shutil.disk_usage(root).free >= limits.reserve + n, 'disk reserve')

    with tempfile.TemporaryDirectory(prefix='pack-import-', dir=root) as directory:
        work = Path(directory)
        # Bound and snapshot the source before parsing central directory.
        snapshot = work / 'archive.zip'
        copied = 0
        source.seek(0)
        try:
            with snapshot.open('xb') as out:
                while chunk := source.read(CHUNK):
                    check(type(chunk) is bytes and len(chunk) <= CHUNK, 'source chunk')
                    copied += len(chunk)
                    check(copied <= limits.archive and copied <= initial.st_size, 'compressed archive limit')
                    budget(len(chunk))
                    out.write(chunk)
                check(copied == initial.st_size, 'source size changed')
                out.flush()
                os.fsync(out.fileno())
            budget()
            allowed = {'manifest.json': len(raw_manifest)}
            allowed.update({'assets/' + h: n for h, n in expected.items()})
            with zipfile.ZipFile(snapshot, 'r') as archive:
                infos = archive.infolist()
                check(len(infos) == len(allowed) and len(infos) <= limits.entries, 'entry count')
                seen = set()
                for info in infos:
                    name = info.orig_filename
                    check(name == info.filename and name in allowed and name not in seen, 'unexpected or duplicate entry')
                    seen.add(name)
                    mode = (info.external_attr >> 16) & 0xffff
                    check(stat.S_IFMT(mode) in (0, stat.S_IFREG) and
                          not (info.external_attr & 0x410) and not info.is_dir(), 'nonregular entry')
                    check(not info.flag_bits & 1 and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                          'unsupported encryption or compression')
                    check(info.file_size == allowed[name] and info.compress_size <= limits.archive, 'declared size mismatch')
                check(seen == set(allowed), 'missing entry')
                total = 0
                staged = {}
                # Verify the exact manifest before handling any asset.
                by_name = {info.filename: info for info in infos}
                ordered = ['manifest.json'] + sorted(n for n in allowed if n != 'manifest.json')
                for name in ordered:
                    wanted = allowed[name]
                    h = hashlib.sha256()
                    count = 0
                    dst = work / ('manifest.bin' if name == 'manifest.json' else name[7:])
                    with archive.open(by_name[name], 'r') as entry, dst.open('xb') as out:
                        while chunk := entry.read(CHUNK):
                            count += len(chunk)
                            total += len(chunk)
                            check(count <= wanted and total <= limits.total, 'actual expanded size limit')
                            budget(len(chunk))
                            h.update(chunk)
                            out.write(chunk)
                        check(count == wanted, 'short entry')
                        out.flush()
                        os.fsync(out.fileno())
                    if name == 'manifest.json':
                        check(dst.read_bytes() == raw_manifest, 'manifest differs from exact candidate')
                    else:
                        check(h.hexdigest() == name[7:], 'asset digest mismatch')
                        staged[name[7:]] = dst
            budget()
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, OSError, EOFError) as e:
            raise StorageError('archive staging failed') from e
        yield staged
