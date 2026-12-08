import unittest
from texture_oracle import Region, compare


class TextureTests(unittest.TestCase):
    def setUp(self):
        self.raw=bytes([128,128,128,255])*64*64
        self.regions=[Region('tick',1,1,1,1,0)]

    def check(self, data, **kw):
        return compare(64,64,self.raw,data,self.regions,**(dict(exact_alpha=True)|kw))

    def test_exact(self):
        self.assertTrue(self.check(self.raw)['accepted'])
        self.assertIsNone(self.check(self.raw)['rgb_psnr_db'])

    def test_small_critical_error_with_high_psnr(self):
        x=bytearray(self.raw); x[(64+1)*4]=192
        r=self.check(bytes(x))
        self.assertGreater(r['rgb_psnr_db'],50)
        self.assertFalse(r['accepted'])

    def test_alpha_separate(self):
        x=bytearray(self.raw); x[3]=0
        self.assertFalse(self.check(bytes(x))['accepted'])
        self.assertTrue(self.check(bytes(x),exact_alpha=False)['accepted'])

    def test_noncritical_change_is_descriptive(self):
        x=bytearray(self.raw); x[0]=0
        self.assertTrue(self.check(bytes(x))['accepted'])
        self.assertFalse(self.check(bytes(x))['rgb_exact'])

    def test_bad_shape(self):
        with self.assertRaises(ValueError): self.check(self.raw[:-4])

    def test_bad_regions(self):
        for regions in ([],[Region('x',64,0,1,1,0)],self.regions*2):
            with self.assertRaises(ValueError): compare(64,64,self.raw,self.raw,regions,exact_alpha=True)


if __name__=='__main__': unittest.main()
