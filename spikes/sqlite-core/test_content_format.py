import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from content_format import PackFormat, stage_pack, supported_formats
from local_cas import StorageError

class ContentFormatTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.stage=root/'stage'
        self.stage.mkdir()
        self.path=root/'candidate.vlpack'
        self.asset=b'format independent fixture'
        self.sha=hashlib.sha256(self.asset).hexdigest()
        self.raw=json.dumps(dict(v=1,pack='test',version='1',platform='win-x64',
            sequence=1,dependencies=[],assets=[dict(sha256=self.sha,size=len(self.asset),
            media_type='application/octet-stream',purpose='fixture')])).encode()
        with zipfile.ZipFile(self.path,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('manifest.json',self.raw)
            z.writestr('assets/'+self.sha,self.asset)

    def test_explicit_zip_uses_existing_staging(self):
        self.assertEqual(supported_formats(),(PackFormat.ZIP32,))
        with self.path.open('rb') as f:
            with stage_pack(f,self.raw,'win-x64',self.stage,archive_format=PackFormat.ZIP32) as staged:
                self.assertEqual(staged[self.sha].read_bytes(),self.asset)
        self.assertEqual(list(self.stage.iterdir()),[])

    def test_unqualified_tholos_never_falls_back_to_zip(self):
        with patch('content_format.staged_archive',side_effect=AssertionError('fallback')):
            with self.path.open('rb') as f,self.assertRaisesRegex(StorageError,'not qualified'):
                with stage_pack(f,self.raw,'win-x64',self.stage,archive_format=PackFormat.THOLOS_V1):
                    self.fail('unexpected admission')
                self.fail('unexpected admission')
        self.assertEqual(list(self.stage.iterdir()),[])

    def test_untyped_format_refused_before_parsing(self):
        for value in ('zip32','tholos-v1',None,True):
            with self.subTest(value=value),self.path.open('rb') as f,self.assertRaisesRegex(StorageError,'explicit pack format'):
                with stage_pack(f,self.raw,'win-x64',self.stage,archive_format=value):
                    self.fail('unexpected admission')
        self.assertEqual(list(self.stage.iterdir()),[])

    def test_format_mismatch_not_resolved_by_extension(self):
        self.path.write_bytes(b'THOLOSVT'+b'\0'*512)
        with self.path.open('rb') as f,self.assertRaises(StorageError):
            with stage_pack(f,self.raw,'win-x64',self.stage):
                self.fail('unexpected admission')
        self.assertEqual(list(self.stage.iterdir()),[])
