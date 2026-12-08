import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from storage_wal_pressure import Decision, Policy, Sample, assess


class PressureTests(unittest.TestCase):
    def setUp(self):
        self.policy = Policy(2, 8, 100)
        self.kw = dict(generation='owner-1', now_ns=100, free_bytes=1000000,
                       reserve_bytes=10000, growth_bytes=10000, wal_bytes=100000,
                       wal_cap_bytes=200000, wal_growth_bytes=1000)

    def decide(self, sample, **changes):
        return assess(self.policy, sample, **(self.kw | changes))[0]

    def sample(self, log=10, copied=10, busy=0, **changes):
        return Sample(**(dict(generation='owner-1',observed_ns=100,journal='wal',
                              busy=busy,log_frames=log,copied_frames=copied) | changes))

    def test_retained_fully_checkpointed_wal_not_debt(self):
        self.assertEqual(self.decide(self.sample(),wal_bytes=190000),Decision.READY)

    def test_capacity_independent_of_checkpoint(self):
        self.assertEqual(self.decide(self.sample(),free_bytes=19999),Decision.DEFER)
        self.assertEqual(self.decide(self.sample(),wal_bytes=200000),Decision.DEFER)
        self.assertEqual(self.decide(None,free_bytes=0),Decision.DEFER)

    def test_partial_checkpoint_even_with_busy_zero(self):
        self.assertEqual(self.decide(self.sample(copied=2)),Decision.DEFER)
        self.assertEqual(self.decide(self.sample(copied=8)),Decision.MAINTENANCE)
        self.assertEqual(self.decide(self.sample(copied=9)),Decision.READY)
        self.assertEqual(self.decide(self.sample(busy=1)),Decision.DEFER)

    def test_stale_future_and_other_generation(self):
        for sample in (None,self.sample(observed_ns=201),self.sample(generation='old')):
            self.assertEqual(self.decide(sample),Decision.UNKNOWN)
        self.assertEqual(self.decide(self.sample(observed_ns=0),now_ns=101),Decision.UNKNOWN)

    def test_rollback_journal(self):
        self.assertEqual(self.decide(Sample('owner-1',100,'delete',None,None,None)),Decision.READY)

    def test_invalid_inputs(self):
        for bad in (-1,True,1.5):
            with self.assertRaises(ValueError): self.sample(log=bad)
        with self.assertRaises(ValueError): self.sample(log=1,copied=2)
        with self.assertRaises(ValueError): Policy(8,2,100)
        with self.assertRaises(ValueError): self.decide(self.sample(),wal_growth_bytes=10001)

    def test_real_checkpoint_and_reader_release(self):
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'test.db'
            with closing(sqlite3.connect(path,isolation_level=None)) as writer, closing(sqlite3.connect(path,isolation_level=None)) as reader:
                self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0],'wal')
                writer.execute('PRAGMA wal_autocheckpoint=0')
                writer.execute('CREATE TABLE t(v INTEGER)')
                writer.execute('INSERT INTO t VALUES(0)')
                writer.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                reader.execute('BEGIN')
                self.assertEqual(reader.execute('SELECT v FROM t').fetchone(),(0,))
                for i in range(1,17): writer.execute('UPDATE t SET v=?',(i,))
                busy,log,copied=writer.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone()
                wal=path.with_name(path.name+'-wal')
                before=wal.stat().st_size
                self.assertEqual(self.decide(self.sample(log,copied,busy),wal_bytes=before),Decision.DEFER)
                self.assertEqual(reader.execute('SELECT v FROM t').fetchone(),(0,))
                reader.rollback()
                busy,log,copied=writer.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone()
                self.assertEqual(log,copied)
                self.assertEqual(wal.stat().st_size,before)
                self.assertEqual(self.decide(self.sample(log,copied,busy),wal_bytes=before),Decision.READY)
                self.assertEqual(writer.execute('SELECT v FROM t').fetchone(),(16,))
                self.assertEqual(writer.execute('PRAGMA integrity_check').fetchone(),('ok',))
                print(f'REAL WAL: retained={before}, completed={copied}/{log}')


if __name__ == '__main__': unittest.main()
