"""Deterministic non-preemptive replay; no runtime scheduler or SQLite I/O.

Times are synthetic integer microseconds. Pressure windows are exogenous,
not WAL measurements. All finite jobs remain pending until served.
"""
from dataclasses import dataclass
import json
from math import ceil
from statistics import median

POLICIES = ('fifo', 'strict', 'bounded', 'bounded-pressure')

@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    arrival: int
    cost: int


def replay(jobs, policy, *, burst=4, age=20000, pressure=()):
    if policy not in POLICIES or type(burst) is not int or burst < 1 or type(age) is not int or age < 1:
        raise ValueError('invalid policy')
    jobs = tuple(jobs)
    if any(type(j) is not Job or not j.id or j.kind not in ('save','pack') or
           type(j.arrival) is not int or j.arrival < 0 or type(j.cost) is not int or j.cost < 1 for j in jobs):
        raise ValueError('invalid job')
    if len({j.id for j in jobs}) != len(jobs):
        raise ValueError('duplicate job')
    if any(type(a) is not int or type(b) is not int or not 0 <= a < b for a,b in pressure):
        raise ValueError('invalid pressure interval')
    pending = sorted(jobs, key=lambda j:(j.arrival,j.id))
    ready = []
    now = streak = 0
    rows = []
    while pending or ready:
        while pending and pending[0].arrival <= now:
            ready.append(pending.pop(0))
        blocked_until = max((b for a,b in pressure if a <= now < b),default=now) if policy == 'bounded-pressure' else now
        eligible = [j for j in ready if j.kind == 'save' or blocked_until == now]
        if not eligible:
            times = ([pending[0].arrival] if pending else []) + ([blocked_until] if ready and blocked_until > now else [])
            now = min(times)
            continue
        saves = [j for j in eligible if j.kind == 'save']
        packs = [j for j in eligible if j.kind == 'pack']
        if policy == 'fifo':
            job = eligible[0]
        elif policy == 'strict':
            job = (saves or packs)[0]
        elif packs and (not saves or streak >= burst or now-packs[0].arrival >= age):
            job = packs[0]
        else:
            job = saves[0]
        ready.remove(job)
        rows.append(dict(id=job.id,kind=job.kind,arrival=job.arrival,start=now,end=now+job.cost))
        # Count only saves dispatched while an eligible pack is waiting.
        streak = streak+1 if job.kind=='save' and packs else 0
        now += job.cost
    return rows


def workload(save_interval, pack_interval, pack_cost):
    return [Job(f's{i:03}', 'save', i*save_interval, 1000) for i in range(120)] + [
        Job(f'p{i:03}', 'pack', i*pack_interval+500, pack_cost) for i in range(12)]


def metrics(rows, kind):
    selected = [r for r in rows if r['kind']==kind]
    lat = sorted(r['end']-r['arrival'] for r in selected)
    return dict(n=len(lat),median_us=median(lat),p95_us=lat[ceil(.95*len(lat))-1],
                max_wait_us=max(r['start']-r['arrival'] for r in selected))


def report():
    cases = []
    for name,args in [('nominal',(4000,20000,7000)),('burst',(2000,12000,7000)),('overload',(1000,12000,18000))]:
        jobs=workload(*args)
        for policy in POLICIES:
            rows=replay(jobs,policy,pressure=((20000,80000),))
            assert {r['id'] for r in rows} == {j.id for j in jobs}
            assert len(rows)==len(jobs)
            cases.append(dict(case=name,policy=policy,save=metrics(rows,'save'),pack=metrics(rows,'pack'),
                              finish_us=rows[-1]['end']))
    return dict(schema='vl-st08-priority-replay/1',scope='synthetic deterministic non-preemptive replay',
                pressure_us=[[20000,80000]],burst=4,age_us=20000,cases=cases)

if __name__ == '__main__':
    print(json.dumps(report(),indent=2,sort_keys=True))
