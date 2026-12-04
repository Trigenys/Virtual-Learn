import unittest
from storage_priority_replay import Job, POLICIES, replay, workload, report

class ReplayTests(unittest.TestCase):
    def test_exact_completion_and_non_overlap(self):
        jobs=workload(1000,12000,18000)
        for policy in POLICIES:
            rows=replay(jobs,policy,pressure=((20000,80000),))
            self.assertEqual(len(rows),len(jobs))
            self.assertEqual({r['id'] for r in rows},{j.id for j in jobs})
            self.assertTrue(all(r['start']>=r['arrival'] for r in rows))
            self.assertTrue(all(a['end']<=b['start'] for a,b in zip(rows,rows[1:])))

    def test_burst_bounds_consecutive_saves(self):
        jobs=[Job('p','pack',0,2)]+[Job(f's{i}','save',0,1) for i in range(20)]
        rows=replay(jobs,'bounded',burst=4,age=100)
        self.assertEqual(rows[4]['id'],'p')
        self.assertEqual(replay(jobs,'strict')[-1]['id'],'p')

    def test_age_promotes_old_pack(self):
        jobs=[Job('p','pack',0,2)]+[Job(f's{i}','save',0,1) for i in range(20)]
        self.assertEqual(replay(jobs,'bounded',burst=100,age=3)[3]['id'],'p')

    def test_pressure_not_overridden_by_age(self):
        jobs=[Job('p','pack',0,2),Job('s','save',2,1)]
        rows=replay(jobs,'bounded-pressure',age=1,pressure=((0,10),(8,12)))
        self.assertEqual([(r['id'],r['start']) for r in rows],[('s',2),('p',12)])

    def test_inflight_not_preempted(self):
        rows=replay([Job('p','pack',0,10),Job('s','save',1,1)],'bounded-pressure',pressure=((2,20),))
        self.assertEqual([r['start'] for r in rows],[0,10])

    def test_invalid_inputs(self):
        for jobs in ([Job('p','pack',0,0)],[Job('x','save',0,1)]*2):
            with self.assertRaises(ValueError): replay(jobs,'fifo')

    def test_reproducibility(self):
        self.assertEqual(report(),report())

if __name__=='__main__': unittest.main()
