import unittest
from scientific_asset_oracle import Tolerance, compare, fixture, quantize, report


class OracleTests(unittest.TestCase):
    def setUp(self):
        self.p,self.f,self.e=fixture()
        self.t=Tolerance(5e-6,5e-6,.05)

    def check(self,p,f=None,mapping=None):
        return compare(self.p,self.f,p,self.f if f is None else f,range(len(p)) if mapping is None else mapping,self.e,self.t)

    def test_exact_and_reordered(self):
        self.assertTrue(self.check(self.p)['accepted'])
        order=(3,4,5,0,1,2)
        self.assertTrue(self.check(tuple(self.p[i] for i in order),((3,4,5),(0,1,2)),order)['accepted'])

    def test_rescale_refused(self):
        self.assertFalse(self.check(tuple(tuple(x*2 for x in p) for p in self.p))['accepted'])

    def test_winding_and_topology(self):
        self.assertFalse(self.check(self.p,((0,2,1),(3,4,5)))['accepted'])
        self.assertFalse(self.check(self.p,((0,1,2),(0,1,2)))['accepted'])

    def test_collapsed_feature(self):
        out=self.check(quantize(self.p,8))
        self.assertGreater(out['collapsed_triangles'],0)
        self.assertFalse(out['accepted'])

    def test_tolerance_is_explicit(self):
        with self.assertRaises(ValueError): Tolerance(float('nan'),0,0)
        with self.assertRaises(ValueError): self.check(self.p,mapping=[0]*6)

    def test_lossless_and_precision_sweep(self):
        result=report()
        self.assertTrue(result['deflate']['exact'])
        self.assertFalse(result['quantization'][0]['accepted'])
        self.assertTrue(result['quantization'][-1]['accepted'])

if __name__=='__main__': unittest.main()
