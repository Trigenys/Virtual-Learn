"""Real processes with persistent synthetic anchor. Kill writer at exact transaction boundaries."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from trust_continuity import Journal,ZERO,sha,canonical,ROLES

class FileAnchor:
    def __init__(self,path):self.path=Path(path)
    def read(self):return self.path.read_bytes()
    def extend(self,digest):
        temp=self.path.with_suffix('.tmp')
        with temp.open('wb') as out:
            out.write(sha(self.read()+digest));out.flush();os.fsync(out.fileno())
        os.replace(temp,self.path)

def bundle(v):return {r:canonical({'signed':{'_type':r,'version':v}}) for r in ROLES}
def journal(root):return Journal(root/'journal.sqlite',FileAnchor(root/'anchor.bin'),'device','repo','epoch')
def child(root,phase):
    def hook(p):
        if p==phase:
            print('locked',flush=True);sys.stdin.readline()
    journal(root).authorize_transition(lambda active:(bundle(2),True),2,hook)

class Tests(unittest.TestCase):
    def exercise(self,phase):
        with tempfile.TemporaryDirectory(prefix='vl-concurrent-') as tmp:
            root=Path(tmp);(root/'anchor.bin').write_bytes(ZERO);j=journal(root)
            j.bootstrap(bundle(1),1);first=j.observe()
            p=subprocess.Popen([sys.executable,__file__,'child',str(root),phase],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                self.assertEqual(p.stdout.readline().strip(),'locked')
                with self.assertRaises(sqlite3.OperationalError):j.authorize_transition(lambda _: (bundle(3),True),3)
                with self.assertRaises(sqlite3.OperationalError):j.recover()
                p.kill();p.wait(timeout=5)
                if phase=='before_extend':
                    self.assertEqual(j.observe(),first)
                    self.assertEqual(j.recover(),'PREPARED')
                    self.assertTrue(j.authorize_transition(lambda _:(bundle(2),True),3))
                else:
                    after=j.observe();self.assertNotEqual(after,first)
                    self.assertEqual(j.recover(),'COMMITTED')
                    self.assertTrue(j.authorize_transition(lambda _:(bundle(2),True),3))
                    self.assertEqual(j.observe(),after)
                self.assertEqual(j.accepted(),bundle(2))
                self.assertEqual(len(j.export_chain(1,first)),1)
            finally:
                if p.poll() is None:p.kill();p.wait(timeout=5)
                p.stdin.close();p.stdout.close();p.stderr.close()
    def test_kill_before_extend(self):self.exercise('before_extend')
    def test_kill_after_extend(self):self.exercise('after_extend')
    def test_kill_before_publish(self):self.exercise('before_publish')
    def test_history_reopen_and_tamper(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'anchor.bin').write_bytes(ZERO);j=journal(root)
            j.bootstrap(bundle(1),1);first=j.observe()
            for v in (2,3):j.authorize_transition(lambda _,v=v:(bundle(v),True),v)
            j=journal(root);self.assertEqual(len(j.export_chain(1,first)),2)
            with closing(sqlite3.connect(j.file)) as db,db:db.execute("DELETE FROM history WHERE generation='2'")
            with self.assertRaises(ValueError):j.export_chain(1,first)
            with closing(sqlite3.connect(j.file)) as db,db:db.execute("DELETE FROM history WHERE generation='3'")
            with self.assertRaises(ValueError):j.accepted()
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':child(Path(sys.argv[2]),sys.argv[3])
    else:unittest.main()
