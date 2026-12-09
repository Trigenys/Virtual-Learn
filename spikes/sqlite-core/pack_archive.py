"""ST-07 laboratory ZIP staging; no signature decision, CAS mutation or activation."""
import hashlib
import os
import shutil
import stat
import struct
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

@dataclass(frozen=True)
class ArchiveIdentity:
    """Expected physical bytes, not a proof of signature or authorization."""
    sha256: str
    size: int

    def validate(self, limits):
        check(type(self.sha256) is str and len(self.sha256) == 64
              and all(c in '0123456789abcdef' for c in self.sha256),
              'invalid archive digest')
        check(type(self.size) is int and 0 < self.size <= limits.archive,
              'invalid archive size')


def _canonical_layout(snapshot, allowed):
    """Small ZIP32 candidate profile, not a general-purpose ZIP validator.

    Bound central directory before allocating ZipInfo objects. Validate local
    and central fields and contiguous coverage, then use stdlib for decoding.
    """
    size = os.fstat(snapshot.fileno()).st_size
    check(size >= 22, 'short ZIP')
    src = snapshot
    src.seek(size - 22)
    end = struct.unpack('<4s4H2IH', src.read(22))
    sig, disk, cd_disk, on_disk, count, cd_size, cd_offset, comment = end
    check(sig == b'PK\x05\x06' and disk == cd_disk == comment == 0
          and on_disk == count == len(allowed), 'ZIP end record')
    check(cd_offset + cd_size == size - 22
          and cd_size == sum(46 + len(n) for n in allowed), 'central directory bounds')
    src.seek(cd_offset)
    records = []
    seen = set()
    for _ in range(count):
        central = src.read(46)
        check(len(central) == 46, 'central header truncated')
        (sig, made, version, flags, method, mtime, mdate, crc, csize,
         usize, nlen, xlen, clen, volume, internal, external, offset) = struct.unpack(
            '<4s6H3I5H2I', central)
        check(sig == b'PK\x01\x02' and 10 <= version <= 20
              and flags in (0, 0x800) and method in (0, 8)
              and xlen == clen == volume == 0 and 1 <= nlen <= 71,
              'unsupported central header')
        raw_name = src.read(nlen)
        name = raw_name.decode('ascii', errors='replace')
        check(name in allowed and name not in seen and usize == allowed[name]
              and 0 < csize <= cd_offset and (method != 0 or csize == usize),
              'central record mismatch')
        seen.add(name)
        records.append((offset, raw_name, version, flags, method, mtime, mdate, crc, csize, usize))
    check(src.tell() == size - 22 and seen == set(allowed), 'central coverage')
    next_offset = 0
    for offset, name, version, flags, method, mtime, mdate, crc, csize, usize in sorted(records):
        check(offset == next_offset and offset + 30 + len(name) + csize <= cd_offset,
              'noncontiguous or overlapping local record')
        src.seek(offset)
        header = src.read(30)
        check(len(header) == 30, 'local header truncated')
        check(struct.unpack('<4s5H3I2H', header) ==
              (b'PK\x03\x04', version, flags, method, mtime, mdate,
               crc, csize, usize, len(name), 0), 'local/central mismatch')
        check(src.read(len(name)) == name, 'local filename mismatch')
        next_offset = src.tell() + csize
    check(next_offset == cd_offset, 'unreferenced local bytes')

@contextmanager
def archive_snapshot(source, work, limits, budget, *, expected_archive=None):
    """Private, seekable snapshot of exact bytes; identity alone is not trust.

    The caller owns a private work directory and the cooperative budget.
    Keep the same open descriptor throughout validation and reading. No
    publication, no reopening by pathname, no privilege separation claim.
    """
    limits.validate()
    if expected_archive is not None:
        check(type(expected_archive) is ArchiveIdentity, 'invalid archive identity')
        expected_archive.validate(limits)
    initial = os.fstat(source.fileno())
    check(stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1 and
          not (getattr(initial, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)),
          'source not private regular file')
    check(0 < initial.st_size <= limits.archive, 'compressed archive limit')
    if expected_archive is not None:
        check(initial.st_size == expected_archive.size, 'archive size mismatch')
    copied = 0
    archive_hash = hashlib.sha256() if expected_archive is not None else None
    source.seek(0)
    with tempfile.TemporaryFile(mode='w+b', dir=work) as out:
        while chunk := source.read(CHUNK):
            check(type(chunk) is bytes and len(chunk) <= CHUNK, 'source chunk')
            copied += len(chunk)
            check(copied <= limits.archive and copied <= initial.st_size, 'compressed archive limit')
            budget(len(chunk))
            check(out.write(chunk) == len(chunk), 'short snapshot write')
            if archive_hash is not None:
                archive_hash.update(chunk)
        check(copied == initial.st_size, 'source size changed')
        if archive_hash is not None:
            check(copied == expected_archive.size and
                  archive_hash.hexdigest() == expected_archive.sha256,
                  'archive digest mismatch')
        out.flush()
        os.fsync(out.fileno())
        budget()
        out.seek(0)
        yield out

@contextmanager
def staged_archive(source, raw_manifest, platform, staging_root, limits=Limits(), *, expected_archive=None):
    """Caller owns a private staging root and open regular source.

    Exact manifest bytes are supplied by caller, not trusted from ZIP. Only
    candidate bytes returned during context lifetime; caller must authorize
    separately before publishing to CAS. No filesystem names from the archive
    are ever used as paths. Deadline/free-space checks are cooperative, not
    hard process isolation or disk reservation.
    """
    limits.validate()
    if expected_archive is not None:
        check(type(expected_archive) is ArchiveIdentity, 'invalid archive identity')
        expected_archive.validate(limits)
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
    deadline = time.monotonic() + limits.seconds

    def budget(n=0):
        check(time.monotonic() <= deadline, 'archive deadline')
        check(shutil.disk_usage(root).free >= limits.reserve + n, 'disk reserve')

    with tempfile.TemporaryDirectory(prefix='pack-import-', dir=root) as directory:
        work = Path(directory)
        try:
            with archive_snapshot(source, work, limits, budget,
                                  expected_archive=expected_archive) as snapshot:
                allowed = {'manifest.json': len(raw_manifest)}
                allowed.update({'assets/' + h: n for h, n in expected.items()})
                _canonical_layout(snapshot, allowed)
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
