import unittest
from storage_recovery import Policy, State, Offer, Verdict, decide


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.p = Policy(10, 10, 1000000, 10000000, 4, 100, 1, 20)
        self.offer = Offer(5, 20)

    def call(self, state, now, **kw):
        args = dict(generation='a', now_us=now, ready=True, queued_jobs=0, queued_bytes=0, offer=self.offer)
        return decide(self.p, state, **(args | kw))

    def test_cold_start_and_refill(self):
        s,v,_ = self.call(None,0)
        self.assertEqual(v,Verdict.DEFER)
        s,v,_ = self.call(s,1499999)
        self.assertEqual(v,Verdict.DEFER)
        s,v,_ = self.call(s,1500000)
        self.assertEqual((v,s.credits),(Verdict.ADMIT,0))

    def test_no_accumulation_under_pressure(self):
        s,_,_ = self.call(None,0)
        s,_,_ = self.call(s,9000000,ready=False)
        s,v,_ = self.call(s,90000000)
        self.assertEqual((v,s.credits),(Verdict.DEFER,0))
        s,v,_ = self.call(s,91500000)
        self.assertEqual(v,Verdict.ADMIT)

    def test_observation_gap_resets(self):
        s,_,_ = self.call(None,0)
        s,v,_ = self.call(s,11000000)
        self.assertEqual((v,s.credits,s.clear_since_us),(Verdict.DEFER,0,11000000))

    def test_generation_reset(self):
        s,_,_ = self.call(None,0)
        s,_,_ = self.call(s,9000000,offer=None)
        s,v,_ = self.call(s,9000001,generation='b')
        self.assertEqual((v,s.credits),(Verdict.DEFER,0))

    def test_queue_reserve(self):
        s,_,_ = self.call(None,0)
        s,v,reason = self.call(s,3000000,queued_jobs=3)
        self.assertEqual((v,reason),(Verdict.DEFER,'queue headroom'))
        s,v,reason = self.call(s,3000000,queued_bytes=61)
        self.assertEqual((v,reason),(Verdict.DEFER,'queue headroom'))
        s,v,_ = self.call(s,3000000,queued_jobs=2,queued_bytes=60)
        self.assertEqual(v,Verdict.ADMIT)

    def test_cap_and_charge(self):
        s,_,_ = self.call(None,0)
        s,_,_ = self.call(s,9000000,offer=None)
        self.assertEqual(s.credits,10)
        s,v,_ = self.call(s,9000000)
        self.assertEqual(v,Verdict.ADMIT)
        s,v,_ = self.call(s,9000000)
        self.assertEqual(v,Verdict.ADMIT)
        s,v,_ = self.call(s,9000000)
        self.assertEqual(v,Verdict.DEFER)

    def test_oversized(self):
        s,_,_ = self.call(None,0)
        for offer in (Offer(11,1),Offer(1,81)):
            s,v,_ = self.call(s,2000000,offer=offer)
            self.assertEqual(v,Verdict.TOO_LARGE)

    def test_clock_and_invalid(self):
        s,_,_ = self.call(None,10)
        with self.assertRaises(ValueError): self.call(s,9)
        with self.assertRaises(ValueError): self.call(s,11,queued_jobs=True)
        with self.assertRaises(ValueError): self.call(State('a',10,10,11),11)

    def test_pressure_resets_partial_credit(self):
        s,_,_ = self.call(None,0)
        s,_,_ = self.call(s,1250000)
        self.assertEqual((s.credits,s.remainder),(2,500000))
        s,_,_ = self.call(s,1250001,ready=False)
        self.assertEqual((s.credits,s.remainder),(0,0))

if __name__ == '__main__': unittest.main()
