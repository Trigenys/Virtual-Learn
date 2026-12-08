import unittest
from local_cas import StorageError
from storage_quota import Bytes, Quota, admit, zip_import_growth, MAX

class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.policy = Quota(Bytes(db=100,wal=100,journal=100,cas=100,
            staging=100,cache=100,backups=100,other=100),300,50)

    def test_exact_reserve_and_category_boundary(self):
        self.assertEqual(admit(self.policy,Bytes(cas=60),Bytes(),Bytes(cas=40),free_bytes=90),Bytes(cas=100))

    def test_category_limit(self):
        with self.assertRaisesRegex(StorageError,'category quota: wal'):
            admit(self.policy,Bytes(wal=90),Bytes(),Bytes(wal=11),free_bytes=1000)

    def test_global_limit(self):
        with self.assertRaisesRegex(StorageError,'global quota'):
            admit(self.policy,Bytes(db=100,wal=100,cas=100),Bytes(),Bytes(cache=1),free_bytes=1000)

    def test_pending_consumes_headroom_and_reserve(self):
        with self.assertRaisesRegex(StorageError,'volume reserve'):
            admit(self.policy,Bytes(),Bytes(staging=40),Bytes(cas=20),free_bytes=109)
        self.assertEqual(admit(self.policy,Bytes(),Bytes(staging=40),Bytes(cas=20),free_bytes=110),
                         Bytes(staging=40,cas=20))

    def test_invalid_or_overflow_counts(self):
        for bad in (-1,True,1.2,MAX+1):
            with self.subTest(bad=bad), self.assertRaises(StorageError):
                Bytes(cas=bad)
        with self.assertRaises(StorageError):
            Bytes(cas=MAX,db=1)

    def test_zip_growth_counts_unique_objects_and_scratch(self):
        a,b='a'*64,'b'*64
        result=zip_import_growth(10,5,[(a,20),(b,30),(a,20)],db_growth=3,wal_growth=4)
        self.assertEqual(result,Bytes(db=3,wal=4,cas=50,staging=95))

    def test_zip_conflicting_sizes_refused(self):
        with self.assertRaisesRegex(StorageError,'conflicting asset size'):
            zip_import_growth(10,5,[('a'*64,2),('a'*64,3)],db_growth=1,wal_growth=1)

if __name__=='__main__': unittest.main()
