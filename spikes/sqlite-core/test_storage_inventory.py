import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from local_cas import StorageError
from storage_inventory import inventory, InventoryLimits

class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()

    def put(self,name,size):
        p=self.root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(b'x'*size)
        return p

    def read(self,**kwargs):
        return inventory(self.root,db_name='packs.db',**kwargs)

    def test_exact_disjoint_categories_and_orphans(self):
        for name,n in [('packs.db',10),('packs.db-wal',20),('packs.db-shm',30),
                       ('packs.db-journal',40),('cas/objects/aa/object',50),
                       ('cas/staging/orphan',60),('cache/old',70),('backups/old',80),
                       ('trust/metadata',90),('cas/unknown',100),('nested/packs.db-wal',110)]:
            self.put(name,n)
        result=self.read()
        self.assertEqual((result.used.db,result.used.wal,result.used.journal,result.used.cas,
                          result.used.staging,result.used.cache,result.used.backups,result.used.other),
                         (10,20,70,50,60,70,80,300))
        self.assertEqual(result.used.total(),660)
        self.assertEqual(result.files,11)

    def test_real_sqlite_wal_and_shm(self):
        db=self.root/'packs.db'
        with sqlite3.connect(db) as conn:
            self.assertEqual(conn.execute('PRAGMA journal_mode=WAL').fetchone()[0],'wal')
            conn.execute('CREATE TABLE data(v BLOB)')
            conn.execute('INSERT INTO data VALUES (?)',(b'x'*16384,))
            conn.commit()
            result=self.read()
            self.assertEqual(result.used.db,db.stat().st_size)
            self.assertEqual(result.used.wal,(self.root/'packs.db-wal').stat().st_size)
            self.assertEqual(result.used.journal,(self.root/'packs.db-shm').stat().st_size)
            self.assertGreater(result.used.wal,0)
        conn.close()

    def test_hardlink_rejected(self):
        p=self.put('packs.db',3)
        os.link(p,self.root/'duplicate')
        with self.assertRaisesRegex(StorageError,'linked inventory file'):
            self.read()

    def test_entry_budget_rejects_not_partial(self):
        self.put('a',1)
        self.put('b',2)
        with self.assertRaisesRegex(StorageError,'entry limit'):
            self.read(limits=InventoryLimits(entries=1))

    def test_depth_budget(self):
        self.put('a/b',1)
        with self.assertRaisesRegex(StorageError,'depth limit'):
            self.read(limits=InventoryLimits(depth=1))

    def test_scan_failure_closed(self):
        with patch('storage_inventory.os.scandir',side_effect=PermissionError('denied')):
            with self.assertRaisesRegex(StorageError,'inventory incomplete'):
                self.read()

    def test_overlapping_layout_rejected(self):
        with self.assertRaisesRegex(StorageError,'overlapping inventory layout'):
            self.read(cache_name='cas')

    def test_symlink_or_reparse_rejected(self):
        # Windows symlink creation may require privileges. Use a mocked
        # lstat reparse flag for a portable refusal test, plus real links on POSIX.
        from types import SimpleNamespace
        import stat
        from storage_inventory import inspect_path
        fake=SimpleNamespace(st_mode=stat.S_IFREG,st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path,'lstat',return_value=fake):
            with self.assertRaisesRegex(StorageError,'linked or reparse'):
                inspect_path(self.root)
        if os.name!='nt':
            p=self.put('a',1)
            (self.root/'link').symlink_to(p)
            with self.assertRaisesRegex(StorageError,'linked or reparse'):
                self.read()

if __name__=='__main__': unittest.main()
