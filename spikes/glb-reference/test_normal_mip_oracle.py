import unittest
from normal_mip_oracle import compare_normals, mean_normal, tick_mip, srgb_linear


class NormalMipTests(unittest.TestCase):
    def test_exact(self):
        raw=bytes((128,128,255))*16
        self.assertTrue(compare_normals(raw,raw,limit_deg=0)['accepted'])

    def test_normal_direction_error(self):
        r=compare_normals(bytes((255,128,128)),bytes((128,128,255)),limit_deg=5)
        self.assertGreater(r['max_deg'],89)
        self.assertFalse(r['accepted'])

    def test_zero_like_normal_rejected(self):
        with self.assertRaises(ValueError): compare_normals(bytes((128,128,128)),bytes((128,128,255)),limit_deg=5)

    def test_normal_variance_not_mean_direction(self):
        m=mean_normal([(230,128,204),(25,128,204)])
        self.assertLess(m['resultant_length'],.61)
        self.assertGreater(m['direction'][2],.99)

    def test_ticks_mipmap(self):
        row=bytes(8 if x%8==0 else 200 for x in range(64))
        marks=list(range(0,64,8)); gaps=[x+4 for x in marks]
        results=[tick_mip(row,marks,gaps,s,min_contrast=.3) for s in (1,2,4,8)]
        self.assertEqual([r['retained'] for r in results],[8,8,0,0])

    def test_invalid_mip(self):
        for scale in (0,3,128):
            with self.assertRaises(ValueError): tick_mip(bytes(64),[0],[4],scale,min_contrast=.3)

    def test_srgb_filter_is_not_encoded_average(self):
        self.assertAlmostEqual((srgb_linear(0)+srgb_linear(255))/2,.5)
        self.assertLess(srgb_linear(128),.22)

if __name__=='__main__': unittest.main()
