import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from run_meshopt_lab import verify, git_blob, provision, run


class HandoffTests(unittest.TestCase):
    def test_exact_bytes(self):
        self.assertEqual(verify(b'abc', git_blob(b'abc'), 3), b'abc')

    def test_bad_hash_and_size(self):
        for raw in (b'abd', b'ab', b'abcd'):
            with self.assertRaises(ValueError):
                verify(raw, git_blob(b'abc'), 3)

    def test_offline_provision(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); source=base/'source'; (source/'js').mkdir(parents=True)
            (source/'js/fixture.js').write_bytes(b'abc')
            with patch('run_meshopt_lab.FILES', {'js/fixture.js': (git_blob(b'abc'),3)}):
                provision(base/'dest', source)
                self.assertEqual((base/'dest/js/fixture.js').read_bytes(), b'abc')
                (source/'js/fixture.js').write_bytes(b'abd')
                with self.assertRaises(ValueError): provision(base/'bad', source)
                self.assertFalse((base/'bad/js/fixture.js').exists())

    def test_selftest_and_no_overwrite(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'report.json'
            run(out,self_test=True)
            data=json.loads(out.read_text())
            self.assertEqual(data['codec_status'],'NOT_EXECUTED')
            self.assertEqual(len(data['self_test']['fixtures']),2)
            with self.assertRaises(FileExistsError): run(out,self_test=True)
            self.assertEqual(json.loads(out.read_text()),data)


if __name__=='__main__': unittest.main()
