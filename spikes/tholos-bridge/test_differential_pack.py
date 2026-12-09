import unittest
import importlib.util
import subprocess
import sys
import time
import hashlib
import tempfile
import struct
from pathlib import Path
from unittest.mock import patch
from differential_pack import corpus, sha, summarize
from local_cas import StorageError
from tholos_candidate import TholosLabBridge, _stage_batch


class ProtocolTests(unittest.TestCase):
    def test_corpus_is_reproducible_and_distinct(self):
        a = [(name, list(map(sha, values))) for name, values in corpus()]
        b = [(name, list(map(sha, values))) for name, values in corpus()]
        self.assertEqual(a, b)
        self.assertEqual(len(a), 5)
        for _, digests in a:
            self.assertEqual(len(set(digests)), len(digests))

    @unittest.skipUnless(importlib.util.find_spec('psutil'), 'lab sampler not installed')
    def test_sampler_observes_live_child(self):
        from tree_sampler import TreeSampler
        with subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2)']) as child:
            with TreeSampler() as sampler:
                time.sleep(.15)
            child.terminate()
        result = sampler.result()
        self.assertGreater(result['sampled_tree_rss_peak_bytes'], 0)
        self.assertGreaterEqual(result['rss_peak_process_count'], 2)
        self.assertGreaterEqual(result['rss_sample_count'], 2)

    def test_batch_exact_inventory_manifest_first_and_cleanup(self):
        raw = b'manifest'
        data = b'fixture'
        digest = hashlib.sha256(data).hexdigest()
        allowed = {'manifest.json':len(raw), 'assets/'+digest:len(data)}
        inventory = ''.join(f'{name}\t{allowed[name]}\n' for name in sorted(allowed)).encode('ascii')
        prefix = b'VLB1' + struct.pack('<I', len(inventory)) + inventory
        for payload, good in ((prefix+raw+data,True),
                              (prefix+b'x'*len(raw)+data,False),
                              (prefix+raw+b'x'*len(data),False),
                              (prefix+raw+data+b'!',False)):
            with self.subTest(good=good), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                def respond(snapshot, output, args, deadline):
                    self.assertEqual(args, ['batch', inventory.decode('ascii')])
                    output.write(payload)
                with patch.object(TholosLabBridge,'run',side_effect=respond):
                    if good:
                        staged = _stage_batch(TholosLabBridge(root),None,root,allowed,raw,lambda n=0:None,1)
                        self.assertEqual(staged[digest].read_bytes(),data)
                    else:
                        with self.assertRaises(StorageError):
                            _stage_batch(TholosLabBridge(root),None,root,allowed,raw,lambda n=0:None,1)

    def test_stream_drains_and_reaps_real_child(self):
        bridge = TholosLabBridge(Path(sys.executable).resolve(), streaming=True)
        with tempfile.TemporaryFile(mode='w+b') as source:
            with bridge.stream(source, ['-c', 'import sys; sys.stdout.buffer.write(b"abc")'],
                               time.monotonic()+5) as response:
                self.assertEqual(response.read(3), b'abc')
                self.assertEqual(response.read(1), b'')
            with self.assertRaises(StorageError):
                with bridge.stream(source, ['-c', 'import sys; sys.exit(2)'],
                                   time.monotonic()+5) as response:
                    self.assertEqual(response.read(1), b'')
            started = time.monotonic()
            with self.assertRaises(StorageError):
                with bridge.stream(source, ['-c', 'import time; time.sleep(20)'],
                                   started+.5) as response:
                    response.read(1)
            self.assertLess(time.monotonic()-started, 10)

    def test_stream_consumes_same_batch_contract(self):
        import io
        from contextlib import contextmanager
        raw, data = b'manifest', b'fixture'
        digest = hashlib.sha256(data).hexdigest()
        allowed = {'manifest.json':len(raw), 'assets/'+digest:len(data)}
        inventory = ''.join(f'{name}\t{allowed[name]}\n' for name in sorted(allowed)).encode('ascii')
        prefix = b'VLB1' + struct.pack('<I',len(inventory)) + inventory
        for payload, good in ((prefix+raw+data,True),
                              (prefix+raw+data[:-1],False),
                              (prefix+raw+data+b'!',False),
                              (prefix+raw+b'x'*len(data),False)):
            with self.subTest(good=good), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                @contextmanager
                def respond(snapshot,args,deadline):
                    self.assertEqual(args,['batch',inventory.decode('ascii')])
                    yield io.BytesIO(payload)
                with patch.object(TholosLabBridge,'stream',side_effect=respond):
                    if good:
                        staged = _stage_batch(TholosLabBridge(root,streaming=True),None,root,allowed,raw,lambda n=0:None,1)
                        self.assertEqual(staged[digest].read_bytes(),data)
                    else:
                        with self.assertRaises(StorageError):
                            _stage_batch(TholosLabBridge(root,streaming=True),None,root,allowed,raw,lambda n=0:None,1)

    def test_summary_does_not_invent_tail_precision(self):
        self.assertIsNone(summarize([{'wall_ns': i} for i in range(5)])['p99_ns'])
        result = summarize([{'wall_ns': i} for i in range(1, 101)])
        self.assertEqual(result['p95_ns'], 95)
        self.assertEqual(result['p99_ns'], 99)
        self.assertEqual(result['median_ns'], 50.5)


if __name__ == '__main__':
    unittest.main()
