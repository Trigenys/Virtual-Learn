"""Validate complete native DB06 open-loop batch traces, no dependencies."""
import math

N, PRODUCERS = 96, 4
PATTERNS = ('paced', 'burst', 'overload', 'mixed')


def offset_us(i, pattern):
    if pattern == 'paced':
        return i * 50000
    if pattern == 'burst':
        return i // 24 * 1000000 + i % 24 * 2000
    if pattern == 'overload':
        return i * 500
    if pattern == 'mixed':
        return (0, 1000000, 3000000)[i // 32] + i % 32 * (50000 if i // 32 == 1 else 2000)
    raise ValueError('unknown pattern')


def summarize(rows, size, pattern):
    if size not in (1, 4, 8) or len(rows) != N:
        raise ValueError('wrong size or row count')
    parsed = {}
    for row in rows:
        if len(row) != 7:
            raise ValueError('bad row width')
        i, due, ready, dispatch, commit, decision = map(int, row[:6])
        status = row[6]
        if i not in range(1, N + 1) or i in parsed:
            raise ValueError('missing or duplicate member')
        p, k = (i - 1) % PRODUCERS, (i - 1) // PRODUCERS
        last = p + PRODUCERS * (k // size * size + size - 1)
        if due != offset_us(i - 1, pattern) or ready != offset_us(last, pattern):
            raise ValueError('wrong schedule')
        if not 0 <= due <= ready <= dispatch <= decision:
            raise ValueError('impossible timing')
        if status == 'ok':
            if not dispatch <= commit <= decision:
                raise ValueError('impossible commit timing')
        elif status != 'busy' or commit != 0:
            raise ValueError('unexpected outcome')
        parsed[i] = (due, ready, dispatch, commit, decision, status)
    groups = []
    for p in range(PRODUCERS):
        for k in range(0, N // PRODUCERS, size):
            members = [parsed[1 + p + PRODUCERS * j] for j in range(k, k + size)]
            if len({m[1:] for m in members}) != 1:
                raise ValueError('split group outcome or timing')
            groups.append(members[0])
    success = [v for v in parsed.values() if v[-1] == 'ok']
    lat = [v[4] - v[0] for v in success]
    ready_lat = [v[4] - v[1] for v in success]
    def p95(values):
        return sorted(values)[math.ceil(len(values) * .95) - 1] if values else None
    return dict(offered=N, confirmed=len(success), refused=N-len(success),
                groups=len(groups), committed_groups=sum(g[-1]=='ok' for g in groups),
                useful_100ms=sum(x <= 100000 for x in lat), p95_member_us=p95(lat),
                p95_group_ready_us=p95(ready_lat), max_member_us=max(lat, default=None),
                rows=[list(parsed[i]) for i in range(1, N+1)])


if __name__ == '__main__':
    import unittest
    class EvidenceTests(unittest.TestCase):
        def fixture(self, size=4, pattern='mixed'):
            rows = []
            for i in range(1, N+1):
                p, k = (i-1)%PRODUCERS, (i-1)//PRODUCERS
                last = p+PRODUCERS*(k//size*size+size-1)
                due, ready = offset_us(i-1, pattern), offset_us(last, pattern)
                rows.append([i,due,ready,ready+10,ready+20,ready+30,'ok'])
            return rows
        def test_matrix(self):
            for pattern in PATTERNS:
                for size in (1,4,8):
                    result = summarize(self.fixture(size,pattern),size,pattern)
                    self.assertEqual(result['confirmed'], N)
                    self.assertEqual(result['committed_groups'], N//size)
        def test_all_refused(self):
            rows = self.fixture()
            for row in rows:
                row[4],row[6] = 0,'busy'
            result = summarize(rows,4,'mixed')
            self.assertEqual(result['refused'],N)
            self.assertIsNone(result['p95_member_us'])
        def test_bad_rows(self):
            mutations = [lambda r:r.pop(), lambda r:r.__setitem__(1,r[0]),
                         lambda r:r[0].__setitem__(1,99), lambda r:r[0].__setitem__(3,0),
                         lambda r:r[0].__setitem__(4,r[0][3]-1),
                         lambda r:r[0].__setitem__(6,'unknown'),
                         lambda r:r[0].__setitem__(5,r[0][5]+1)]
            for mutate in mutations:
                rows = self.fixture(); mutate(rows)
                with self.assertRaises(ValueError):
                    summarize(rows,4,'mixed')
    unittest.main()
