import contextlib
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import migration_durability as d


class DurabilityTests(unittest.TestCase):
    def test_journal_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.closing(sqlite3.connect(Path(tmp)/'db.sqlite', isolation_level=None)) as db:
                for mode, expected in [('delete',3),('wal',2),('delete',3)]:
                    db.execute('PRAGMA journal_mode='+mode)
                    db.execute('PRAGMA synchronous=OFF')
                    self.assertEqual(d.require_synchronous(db),expected)
                    self.assertEqual(db.execute('PRAGMA synchronous').fetchone()[0],expected)
                    db.execute('BEGIN IMMEDIATE')
                    with self.assertRaises(RuntimeError):
                        d.require_synchronous(db)
                    db.execute('ROLLBACK')
                db.execute('PRAGMA journal_mode=memory')
                with self.assertRaisesRegex(RuntimeError,'unsupported'):
                    d.require_synchronous(db)

    def test_publish_and_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp)/'new'/'backup'
            d.prepare_directory(parent)
            partial, dest=parent/'x.partial',parent/'x.sqlite'
            partial.write_bytes(b'original')
            d.publish_backup(partial,dest)
            self.assertFalse(partial.exists())
            self.assertEqual(dest.read_bytes(),b'original')
            partial.write_bytes(b'replacement')
            with self.assertRaises(OSError):
                d.publish_backup(partial,dest)
            self.assertEqual(dest.read_bytes(),b'original')
            self.assertEqual(partial.read_bytes(),b'replacement')

    def test_publication_durability_failure_propagates(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x.partial'; p.write_bytes(b'data')
            dest=Path(tmp)/'x.sqlite'
            if os.name=='posix':
                with patch.object(d,'sync_directory',side_effect=OSError('injected sync failure')):
                    with self.assertRaisesRegex(OSError,'injected'):
                        d.publish_backup(p,dest)
                # Outcome uncertain after link: retain published bytes, never acknowledge success.
                self.assertEqual(dest.read_bytes(),b'data')
                self.assertFalse(p.exists())
            elif os.name=='nt':
                import ctypes
                # Exercise the actual Windows branch, inject failure at the native
                # publication boundary, and assert no fallback or success.
                with patch.object(ctypes,'WinDLL') as dll, patch.object(ctypes,'get_last_error',return_value=5):
                    move=dll.return_value.MoveFileExW
                    move.return_value=0
                    with self.assertRaises(OSError) as exc:
                        d.publish_backup(p,dest)
                    self.assertEqual(exc.exception.winerror,5)
                    dll.assert_called_once_with('kernel32',use_last_error=True)
                    move.assert_called_once_with(str(p.absolute()),str(dest.absolute()),0x8)
                self.assertFalse(dest.exists())
                self.assertEqual(p.read_bytes(),b'data')
            else:
                self.fail('publication durability platform not qualified')

    def test_file_sync_failure_stops_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x.partial'; p.write_bytes(b'data')
            with patch.object(d.os,'fsync',side_effect=OSError('injected file sync failure')):
                with self.assertRaisesRegex(OSError,'injected'):
                    d.publish_backup(p,Path(tmp)/'x.sqlite')
            self.assertFalse((Path(tmp)/'x.sqlite').exists())
            self.assertTrue(p.exists())

    def test_cross_directory_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x.partial'; p.write_bytes(b'data')
            (Path(tmp)/'other').mkdir()
            with self.assertRaises(ValueError):
                d.publish_backup(p,Path(tmp)/'other'/'x.sqlite')


if __name__ == '__main__':
    unittest.main()
