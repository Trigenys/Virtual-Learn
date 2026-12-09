import hashlib
import tempfile
import unittest
from pathlib import Path
import load_bench as lb

# received_id/receipt ids are minted server-side with uuid4 by the real receive path, so the
# fingerprint covers the sender-determined content only.
QUERIES = ('SELECT exact_payload FROM received_bundles', 'SELECT submission_id,grant_id,admission_status FROM received_submissions',
           'SELECT group_member_id,score_scaled FROM individual_results', 'SELECT evidence_id,displayed_text FROM received_evidence')


def fingerprint(db):
    h = hashlib.sha256()
    for q in QUERIES:
        for row in sorted(db.execute(q).fetchall()):
            h.update(repr(row).encode())
    return h.hexdigest()


class LoadBenchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def teacher(self, name, seed, seats=0):
        t = lb.Teacher(Path(self.tmp.name) / name, seed, clients=3, evidence=4, body_bytes=256, seats=seats)
        self.addCleanup(t.db.close)
        t.new_year(0)
        return t

    def history(self, name, seed):
        t = self.teacher(name, seed)
        for k in range(2):
            works = t.seance((k + 1) * 10_000, 3)
            for wk in works:
                t.receive(t.db, wk, t.bundle(wk), (k + 1) * 10_000 + 100)
            t.db.execute('BEGIN IMMEDIATE')
            for wk in works:
                t.grade(wk, (k + 1) * 10_000 + 200)
            t.db.commit()
        return t

    def test_same_seed_same_dataset_different_seed_differs(self):
        a, b, c = self.history('a.db', 1), self.history('b.db', 1), self.history('c.db', 2)
        self.assertEqual(fingerprint(a.db), fingerprint(b.db))
        self.assertNotEqual(fingerprint(a.db), fingerprint(c.db))
        self.assertEqual(a.db.execute('SELECT count(*) FROM received_evidence').fetchone()[0], 6 * 4)
        self.assertEqual(a.db.execute('SELECT count(*) FROM result_decisions').fetchone()[0],
                         a.db.execute('SELECT count(*) FROM individual_results').fetchone()[0])

    def test_burst_acknowledges_every_submission_once(self):
        t = self.teacher('burst.db', 3, seats=8)
        r = lb.burst(t, 8)
        self.assertEqual((r['failed'], r['lost'], r['stored'], r['ack']['n']), (0, 0, 8, 8))
        self.assertEqual(t.db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_backpressure_without_retry_never_stores_unacknowledged(self):
        t = self.teacher('stress.db', 4, seats=8)
        r = lb.burst(t, 8, busy_ms=1, retry=False)
        self.assertEqual(r['ack']['n'] + r['failed'], 8)
        self.assertEqual(r['stored'], r['ack']['n'])

    def test_held_writer_lock_fails_every_post_and_stores_nothing(self):
        t = self.teacher('held.db', 5, seats=4)
        blocker, bundle = lb.connect(str(t.path), 1), t.bundle

        def bundle_then_lock(wk):       # lock taken after the seance rows are committed, before the posts start
            if not blocker.in_transaction:
                blocker.execute('BEGIN IMMEDIATE')
            return bundle(wk)

        t.bundle = bundle_then_lock
        try:
            r = lb.burst(t, 4, busy_ms=1, retry=False)
        finally:
            blocker.rollback(); blocker.close()
        self.assertEqual((r['failed'], r['stored'], r['ack']['n'], r['lost']), (4, 0, 0, 0))
        self.assertEqual(r['failures'], ['busy'])

    def test_percentile_is_nearest_rank(self):
        self.assertEqual(lb.pct(list(range(1, 101)), 95), 95)
        self.assertEqual(lb.pct([5.0], 99), 5.0)
        self.assertIsNone(lb.pct([], 50))


if __name__ == '__main__':
    unittest.main()
