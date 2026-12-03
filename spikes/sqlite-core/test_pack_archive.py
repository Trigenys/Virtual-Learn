"""ST-07 isolated archive rejection/cleanup, no trust or activation claims."""
import hashlib
import json
import stat
import struct
import tempfile
import unittest
import warnings
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from local_cas import StorageError
from pack_archive import Limits, staged_archive

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.stage = root / 'staging'
        self.stage.mkdir()
        self.archive = root / 'candidate.zip'
        self.data = b'asset' * 20
        self.h = hashlib.sha256(self.data).hexdigest()
        self.name = 'assets/' + self.h
        self.raw = json.dumps(dict(v=1, pack='test', version='1', platform='win-x64',
            sequence=1, dependencies=[], assets=[dict(sha256=self.h, size=len(self.data),
            media_type='application/octet-stream', purpose='model')])).encode()
        self.good = [('manifest.json', self.raw), (self.name, self.data)]

    def make(self, entries):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(self.archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                for name, data in entries:
                    z.writestr(name, data)

    def reject(self, entries, limits=Limits()):
        self.make(entries)
        with self.archive.open('rb') as f, self.assertRaises(StorageError):
            with staged_archive(f, self.raw, 'win-x64', self.stage, limits):
                self.fail('unexpected staging')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_valid_and_cleanup(self):
        self.make(self.good)
        with self.archive.open('rb') as f:
            with staged_archive(f, self.raw, 'win-x64', self.stage) as result:
                self.assertEqual(set(result), {self.h})
                self.assertEqual(result[self.h].read_bytes(), self.data)
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_cleanup_after_consumer_failure(self):
        self.make(self.good)
        with self.archive.open('rb') as f, self.assertRaisesRegex(RuntimeError, 'injected'):
            with staged_archive(f, self.raw, 'win-x64', self.stage):
                raise RuntimeError('injected')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_hostile_paths(self):
        for name in ('../escape', '/escape', 'C:/escape', 'assets\\escape', 'CON', 'assets/'+self.h.upper(), 'assets/'+self.h+':stream'):
            with self.subTest(name=name):
                self.reject([self.good[0], (name, self.data)])
        self.assertFalse((self.stage.parent/'escape').exists())

    def test_duplicate(self):
        self.reject([self.good[0], self.good[0]])

    def test_extra(self):
        self.reject(self.good + [('extra', b'x')])

    def test_missing(self):
        self.reject(self.good[:1])

    def test_link(self):
        entry = zipfile.ZipInfo(self.name)
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.reject([self.good[0], (entry, self.data)])

    def test_reparse(self):
        entry = zipfile.ZipInfo(self.name)
        entry.create_system = 0
        entry.external_attr = 0x400
        self.reject([self.good[0], (entry, self.data)])

    def test_same_size_corruption(self):
        self.reject([self.good[0], (self.name, b'x' * len(self.data))])

    def test_manifest_differs(self):
        self.reject([('manifest.json', b'x' * len(self.raw)), self.good[1]])

    def test_expansion_limit(self):
        self.reject([self.good[0], (self.name, b'x' * (1024 * 1024))])

    def test_budget_limits(self):
        for limits in (replace(Limits(), archive=1), replace(Limits(), entries=1),
                       replace(Limits(), object=1), replace(Limits(), total=1, object=1)):
            with self.subTest(limits=limits):
                self.reject(self.good, limits)

    def test_disk_reserve(self):
        with patch('pack_archive.shutil.disk_usage', return_value=shutil_usage(1)):
            self.reject(self.good)

    def test_deadline(self):
        with patch('pack_archive.time.monotonic', side_effect=[0, 31]):
            self.reject(self.good)

    def reject_mutated(self, mutate):
        self.make(self.good)
        raw = bytearray(self.archive.read_bytes())
        self.archive.write_bytes(mutate(raw))
        with self.archive.open('rb') as f, self.assertRaises(StorageError):
            with staged_archive(f, self.raw, 'win-x64', self.stage):
                self.fail('unexpected staging')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_prefix_and_suffix_rejected(self):
        for mutate in (lambda raw: b'prefix'+raw, lambda raw: raw+b'suffix'):
            with self.subTest(mutate=mutate):
                self.reject_mutated(mutate)

    def test_local_size_disagreement(self):
        def mutate(raw):
            struct.pack_into('<I', raw, 22, 1)
            return raw
        self.reject_mutated(mutate)

    def test_local_name_disagreement(self):
        def mutate(raw):
            raw[30] = ord('X')
            return raw
        self.reject_mutated(mutate)

    def test_central_count_disagreement(self):
        def mutate(raw):
            struct.pack_into('<H', raw, len(raw)-12, 1)
            return raw
        self.reject_mutated(mutate)

    def test_archive_comment_rejected(self):
        self.make(self.good)
        with zipfile.ZipFile(self.archive, 'a') as z:
            z.comment = b'comment'
        with self.archive.open('rb') as f, self.assertRaises(StorageError):
            with staged_archive(f, self.raw, 'win-x64', self.stage):
                self.fail('unexpected staging')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_truncated_archive(self):
        self.make(self.good)
        self.archive.write_bytes(self.archive.read_bytes()[:-10])
        with self.archive.open('rb') as f, self.assertRaises(StorageError):
            with staged_archive(f, self.raw, 'win-x64', self.stage):
                self.fail('unexpected staging')
        self.assertEqual(list(self.stage.iterdir()), [])

def shutil_usage(free):
    from collections import namedtuple
    return namedtuple('Usage', 'total used free')(free, 0, free)
