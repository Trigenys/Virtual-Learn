"""DT-05 load and stress bench for the experimental SQLite spike (stdlib only, synthetic data).

Builds a deterministic teacher-post (profile T) history sized from P-03 (postes x 2 seances/week x
43 weeks per year), receives every v2 bundle through the real portable_bundle.receive path, then
measures a burst of concurrent submissions, dashboard reads, student autosave and index write cost.
Numbers are local-machine evidence for a PROTO, not production qualification.

  python load_bench.py --clients 55 --years 1 --out result.json --db C:/path/teacher.db
"""
from pathlib import Path
import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import random
import shutil
import sqlite3
import statistics
import sys
import threading
import time
import exchange_spike as x
import portable_bundle as b
import index_audit

YEAR = 10_000_000          # synthetic time units per academic year
WEEKS, SEANCES_PER_WEEK = 43, 2
GIB = 1 << 30
RESERVE = 2 * GIB          # free disk that must remain after the run
KEY = b'synthetic-bench-key-not-production'


def sign(raw):
    import hmac
    return hmac.digest(KEY, raw, 'sha256') + raw


def connect(path, busy_ms=5000):
    db = sqlite3.connect(path, timeout=busy_ms / 1000, check_same_thread=False)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    db.execute('PRAGMA synchronous=FULL')
    db.execute(f'PRAGMA busy_timeout={int(busy_ms)}')
    return db


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, max(0, math.ceil(p / 100 * len(s)) - 1))]   # nearest rank


def summary(ms):
    return {'n': len(ms), 'p50_ms': pct(ms, 50), 'p95_ms': pct(ms, 95), 'p99_ms': pct(ms, 99),
            'max_ms': max(ms) if ms else None, 'mean_ms': statistics.fmean(ms) if ms else None}


# ---- process resources (Windows ctypes, POSIX resource) -------------------------------------------
class _Mem(ctypes.Structure):
    _fields_ = [('cb', ctypes.c_ulong), ('PageFaultCount', ctypes.c_ulong), ('PeakWorkingSetSize', ctypes.c_size_t),
                ('WorkingSetSize', ctypes.c_size_t), ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPagedPoolUsage', ctypes.c_size_t), ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                ('QuotaNonPagedPoolUsage', ctypes.c_size_t), ('PagefileUsage', ctypes.c_size_t),
                ('PeakPagefileUsage', ctypes.c_size_t)]


class _Io(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                                                  'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]


def resources():
    out = {'cpu_s': time.process_time()}
    if os.name == 'nt':
        k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        h = ctypes.c_void_p(k32.GetCurrentProcess())
        m = _Mem(); m.cb = ctypes.sizeof(m)
        if psapi.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
            out.update(rss_mib=m.WorkingSetSize / 2**20, peak_rss_mib=m.PeakWorkingSetSize / 2**20)
        io = _Io()
        if k32.GetProcessIoCounters(h, ctypes.byref(io)):
            out.update(read_mib=io.ReadTransferCount / 2**20, write_mib=io.WriteTransferCount / 2**20)
    else:
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF)
        out['peak_rss_mib'] = r.ru_maxrss / (1024 if sys.platform != 'darwin' else 2**20)
        try:
            io = dict(line.split(': ') for line in Path('/proc/self/io').read_text().splitlines())
            out.update(read_mib=int(io['read_bytes']) / 2**20, write_mib=int(io['write_bytes']) / 2**20)
        except OSError:
            pass
    return out


def delta(a, b_):
    return {k: b_[k] - a[k] for k in a if k in b_ and k != 'rss_mib' and k != 'peak_rss_mib'} | \
        {k: b_[k] for k in ('rss_mib', 'peak_rss_mib') if k in b_}


def files_mib(path):
    return {s or 'db': (Path(str(path) + s).stat().st_size / 2**20 if Path(str(path) + s).exists() else 0.0)
            for s in ('', '-wal')}


# ---- deterministic synthetic teacher post ------------------------------------------------------------
class Teacher:
    def __init__(self, path, seed, clients, evidence=95, body_bytes=16384, seats=0):
        self.path, self.rng, self.clients = Path(path), random.Random(seed), clients
        self.seats = max(clients, seats)   # postes per seance at most (bursts may exceed the history cadence)
        self.evidence, self.body_bytes = evidence, body_bytes
        self.db = connect(str(self.path))
        self.db.execute('PRAGMA journal_mode=WAL')
        index_audit.profile_schema.install(self.db, 'T')
        for name in index_audit.EXTRA + (index_audit.HYGIENE,):
            self.db.executescript((index_audit.ROOT / name).read_text())
        self.seq = {}
        self.stream = {}
        self.year = None
        self.works = 0
        r = self.uid
        self.org, self.school, self.campus, self.user, self.teacher = r(), r(), r(), r(), r()
        self.put('organizations', org_id=self.org, name='synthetic')
        self.put('schools', school_id=self.school, org_id=self.org, name='synthetic')
        self.put('campuses', campus_id=self.campus, school_id=self.school, label='synthetic')
        self.put('users', user_id=self.user, status='active')
        self.put('teacher_memberships', teacher_membership_id=self.teacher, user_id=self.user, school_id=self.school,
                 starts_at=0, ends_at=None, role='teacher', status='active')
        self.workstations = [r() for _ in range(self.seats)]
        for w in self.workstations:
            self.put('workstations', workstation_id=w, installation_id=r(), status='active')
            self.stream[w], self.seq[w] = r(), 0
        self.db.commit()

    def uid(self):
        v = bytearray(self.rng.randbytes(16))
        v[6] = (v[6] & 0x0F) | 0x40
        v[8] = (v[8] & 0x3F) | 0x80
        return bytes(v)

    def put(self, table, **f):
        self.db.execute(f'INSERT INTO {table} ({",".join(f)}) VALUES ({",".join("?" for _ in f)})', tuple(f.values()))

    def new_year(self, y):
        r, t0 = self.uid, y * YEAR
        self.year, self.room = r(), r()
        self.t0, self.extra_t = t0, t0 + YEAR // 2
        self.put('academic_years', year_id=self.year, school_id=self.school, label=f'Y{y}', starts_at=t0, ends_at=t0 + YEAR, status='active')
        self.put('classrooms', classroom_id=self.room, year_id=self.year, school_id=self.school, campus_id=self.campus, grade_code='test', name=f'C{y}')
        self.put('classroom_teachers', classroom_teacher_id=r(), classroom_id=self.room, school_id=self.school, year_id=self.year,
                 teacher_membership_id=self.teacher, starts_at=t0, ends_at=None)
        self.students = []
        for _ in range(self.seats * 3):
            st, en = r(), r()
            self.put('students', student_id=st, org_id=self.org, display_name='synthetic', status='active')
            self.put('enrollments', enrollment_id=en, student_id=st, org_id=self.org, classroom_id=self.room, school_id=self.school,
                     year_id=self.year, starts_at=t0, ends_at=None, status='active')
            self.students.append((st, en))
        self.ref = r()
        self.put('content_references', reference_id=self.ref, pack_code='synthetic', pack_version='1', pack_digest=hashlib.sha256(self.ref).digest(),
                 experiment_code='E5', experiment_version='1', variant_code='bench', rubric_ref='bench', manifest_ref=hashlib.sha256(self.year).digest())
        self.content = b.record(b.CONTENT, self.db.execute('SELECT ' + b.cols(b.CONTENT) + ' FROM content_references WHERE reference_id=?', (self.ref,)).fetchone())
        self.db.commit()

    def seance(self, t, postes):
        """Create one seance with `postes` frozen groups; returns per-poste work descriptors."""
        r = self.uid
        session, policy, rec = r(), r(), r()
        self.put('policy_versions', policy_id=policy, version=1, kind='session', scope_id=session, settings='{}', digest=hashlib.sha256(policy).digest(), created_at=t)
        self.put('lab_sessions', session_id=session, school_id=self.school, classroom_id=self.room, year_id=self.year, teacher_membership_id=self.teacher,
                 mode='classroom', status='active', policy_id=policy, policy_version=1, started_at=t)
        self.put('recipient_scopes', recipient_scope_id=rec, session_id=session, kind='coordinator', status='active')
        pool = self.students[:]
        self.rng.shuffle(pool)
        works = []
        for i in range(postes):
            group, assignment, attr = r(), r(), r()
            self.put('session_groups', group_id=group, session_id=session, label=f'P{i}')
            size = 2 + (self.rng.random() < 0.5)
            members = []
            for o in range(size):
                st, en = pool.pop()
                mid = r()
                self.put('session_group_members', member_id=mid, group_id=group, participant_snapshot='{"alias":"synthetic"}', role='learner',
                         ordinal=o, student_id=st, enrollment_id=en)
                members.append((mid, o))
            self.db.execute('UPDATE session_groups SET frozen_at=? WHERE group_id=?', (t, group))
            self.put('session_assignments', assignment_id=assignment, group_id=group, content_reference_id=self.ref, policy_id=policy, policy_version=1, status='active')
            self.put('policy_versions', policy_id=attr, version=1, kind='attribution', scope_id=assignment, settings='{}', digest=hashlib.sha256(attr).digest(), created_at=t)
            w, attempt, ag, sg = self.workstations[i], r(), r(), r()
            self.put('attempt_grants', grant_id=ag, assignment_id=assignment, attempt_id=attempt, authorized_owner=w, policy_id=policy, policy_version=1, status='issued', issued_at=t)
            self.put('submission_grants', grant_id=sg, assignment_id=assignment, authorized_attempt_id=attempt, recipient_scope_id=rec, policy_id=policy, policy_version=1, status='issued', issued_at=t)
            works.append(dict(workstation=w, recipient=rec, assignment=assignment, attempt=attempt, grant=sg, attr=attr, members=members, t=t))
        self.db.commit()
        return works

    def bundle(self, wk):
        """Synthesize a v2 bundle with the real field specs; validity is checked by the real parse on receive."""
        r, t, a = self.uid, wk['t'], wk['attempt']
        run, manifest, epoch, revision, sub = r(), r(), r(), r(), r()
        payload = self.rng.randbytes(256)
        proofs, links = [], []
        for k in range(self.evidence):
            ev = r()
            v = round(self.rng.uniform(0, 12), 3)
            proofs.append(b.record(b.PROOF, (ev, a, run, epoch, k, 'meter', 'voltage', 'reading', k, r(), 'voltage', 'V', v, v, f'{v:.2f}',
                                             'VALID', 1, '{}', float(k), t + k)))
            links.append(b.record(b.LINK, (ev, 'measurement', k)))
        obj = {'v': 2, 'submission': x.wire(sub), 'grant': x.wire(wk['grant']), 'assignment': x.wire(wk['assignment']), 'attempt': x.wire(a),
               'recipient': x.wire(wk['recipient']), 'sender': x.wire(wk['workstation']), 'revision': x.wire(revision),
               'supersedes_submission_id': None, 'body': json.dumps({'text': 'x' * max(1, self.body_bytes - 12)}),
               'report': b.record(b.REPORT, (1, 1)), 'content': self.content,
               'members': [b.record(b.MEMBER, m) for m in wk['members']], 'links': links, 'observations': [], 'evidence': proofs,
               'runs': [b.record(b.RUN, (run, a, manifest, hashlib.sha256(b'deps').digest(), 'bench', 1, hashlib.sha256(payload).digest(), payload))],
               'epochs': [b.record(b.EPOCH, (epoch, run, None, None, None))]}
        raw = x.encode(obj)
        w = wk['workstation']
        e = x.Envelope(w, wk['recipient'], r(), self.stream[w], self.seq[w], raw, x.digest(raw))
        self.seq[w] += 1
        return e

    def receive(self, db, wk, e, now):
        return b.receive(db, e, authenticated_sender=wk['workstation'], local_recipient=wk['recipient'], now=now, sign_receipt=sign)

    def grade(self, wk, t):
        """Admission, selection, evaluation and officialization, as a teacher would do after the seance."""
        rid = self.db.execute('SELECT received_id FROM received_submissions WHERE grant_id=?', (wk['grant'],)).fetchone()[0]
        r, p = self.uid, self.put
        p('admission_decisions', received_id=rid, actor_id=self.user, decision='admitted', at=t + 1, reason='bench')
        sel = r(); p('selection_history', selection_id=sel, assignment_id=wk['assignment'], received_id=rid, supersedes_id=None, decision='select', at=t + 2, actor_id=self.user)
        ev = r(); p('evaluations', evaluation_id=ev, received_id=rid, rubric_ref='bench')
        rev = r(); p('evaluation_revisions', evaluation_revision_id=rev, evaluation_id=ev, revision_no=1, status='draft', author_id=self.user, created_at=t + 3, supersedes_revision_id=None)
        p('evaluation_items', evaluation_revision_id=rev, criterion_code='bench', score_scaled=self.rng.randint(0, 20), scale=1, max_score_scaled=20)
        results = []
        for mid, _ in wk['members']:
            res = r(); results.append(res)
            p('individual_results', result_id=res, evaluation_revision_id=rev, group_member_id=mid, score_scaled=self.rng.randint(0, 20), scale=1,
              max_score_scaled=20, attribution_policy_id=wk['attr'], attribution_policy_version=1)
        self.db.execute("UPDATE evaluation_revisions SET status='finalized',finalized_at=?,lock_version=lock_version+1 WHERE evaluation_revision_id=?", (t + 4, rev))
        for res in results:
            p('result_decisions', decision_id=r(), result_id=res, actor_id=self.user, decision='authorized', at=t + 5, selection_id=sel, supersedes_id=None)
        return rid

    def history(self, years, grade=True, guard=None, progress=None):
        """Full P-03 seance cadence: clients postes x 2 seances/week x 43 weeks per year."""
        per_work = None
        for y in range(years):
            self.new_year(y)
            for k in range(WEEKS * SEANCES_PER_WEEK):
                t = y * YEAR + (k + 1) * 10_000
                works = self.seance(t, self.clients)
                for wk in works:
                    self.receive(self.db, wk, self.bundle(wk), t + 100)
                    self.works += 1
                if grade:
                    self.db.execute('BEGIN IMMEDIATE')
                    for wk in works:
                        self.grade(wk, t + 200)
                    self.db.commit()
                if guard and per_work is None and self.works >= self.clients:
                    self.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                    per_work = self.path.stat().st_size / self.works
                    guard(per_work)
                if progress:
                    progress(y, k, self.works)
        self.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        return per_work


# ---- measurements ----------------------------------------------------------------------------------
def burst(teacher, clients, busy_ms=5000, retry=True):
    """`clients` postes submit at once, each on its own connection; one writer at a time (SQLite WAL)."""
    teacher.extra_t += 10_000          # after the regular seances, inside the current academic year
    t = teacher.extra_t
    works = teacher.seance(t, clients)
    envs = [teacher.bundle(wk) for wk in works]
    lat, busy, failed = [None] * clients, [0] * clients, [None] * clients
    gate = threading.Barrier(clients + 1)

    def post(i):
        db = connect(str(teacher.path), busy_ms)
        gate.wait()
        start = time.perf_counter()
        while True:
            try:
                teacher.receive(db, works[i], envs[i], t + 1)
                lat[i] = (time.perf_counter() - start) * 1000
                break
            except sqlite3.OperationalError as e:
                if 'locked' not in str(e) and 'busy' not in str(e):
                    failed[i] = repr(e); break
                busy[i] += 1
                if not retry:
                    failed[i] = 'busy'; break
                time.sleep(0.005 * min(busy[i], 20))
            except Exception as e:  # noqa: BLE001 - recorded, never swallowed silently
                failed[i] = repr(e); break
        db.close()

    threads = [threading.Thread(target=post, args=(i,)) for i in range(clients)]
    for th in threads:
        th.start()
    r0 = resources()
    gate.wait()
    t0 = time.perf_counter()
    for th in threads:
        th.join()
    wall = (time.perf_counter() - t0) * 1000
    ok = [v for v in lat if v is not None]
    stored = teacher.db.execute('SELECT count(*) FROM received_submissions WHERE grant_id IN (%s)' % ','.join('?' * clients),
                                [wk['grant'] for wk in works]).fetchone()[0]
    return {'clients': clients, 'busy_timeout_ms': busy_ms, 'retry': retry, 'ack': summary(ok), 'last_ack_ms': max(ok) if ok else None,
            'wall_ms': wall, 'busy_events': sum(busy), 'failed': len([f for f in failed if f]), 'failures': sorted({f for f in failed if f})[:3],
            'stored': stored, 'lost': len(ok) - stored, 'resources': delta(r0, resources()),
            'bundle_kib': statistics.fmean(len(e.raw) for e in envs) / 1024}


def reads(teacher, n=200, warmup=5):
    db = connect(str(teacher.path))
    one = lambda sql, args=(): db.execute(sql, args).fetchone()  # noqa: E731
    pick = lambda sql: [r[0] for r in db.execute(sql)]  # noqa: E731
    scopes = pick('SELECT recipient_scope_id FROM recipient_scopes')
    assigns = pick('SELECT assignment_id FROM session_assignments')
    rids = pick('SELECT received_id FROM received_submissions')
    studs = pick('SELECT student_id FROM students')
    rng = random.Random(7)
    cases = {
        'pending_review_page': ('SELECT received_id FROM vw_received_pending_review WHERE recipient_scope_id=? ORDER BY received_at,received_id LIMIT 50', scopes),
        'class_results_by_assignment': ('SELECT * FROM vw_official_student_results WHERE assignment_id=?', assigns),
        'selection_head_by_assignment': ('SELECT * FROM vw_selection_head WHERE assignment_id=?', assigns),
        'received_evidence_page': ('SELECT displayed_text,unit_code FROM vw_received_evidence WHERE received_id=? ORDER BY ordinal LIMIT 100', rids),
        'class_roster': ('SELECT student_id FROM vw_current_student_enrollments WHERE classroom_id=?', [teacher.room]),
        'bundle_bytes': ('SELECT exact_payload FROM received_bundles WHERE received_id=?', rids),
        'unindexed:selection_head_by_received': (index_audit.UNINDEXED_BY_DESIGN['selection_head_by_received'], rids),
        'student_results_by_student': (index_audit.LOOKUPS['T']['lookup:student_results_by_student'], studs),
    }
    out = {}
    for name, (sql, keys) in cases.items():
        for _ in range(warmup):         # page cache and statement cache, not measured
            db.execute(sql, (rng.choice(keys),)).fetchall()
        ms = []
        for _ in range(n if not name.startswith('unindexed') else max(50, n // 4)):
            k = rng.choice(keys)
            s = time.perf_counter(); db.execute(sql, (k,)).fetchall(); ms.append((time.perf_counter() - s) * 1000)
        out[name] = summary(ms)
    out['_rows'] = {t: one(f'SELECT count(*) FROM {t}')[0] for t in ('received_submissions', 'received_evidence', 'received_participants',
                                                                       'inbox_messages', 'selection_history', 'individual_results', 'result_decisions')}
    db.close()
    return out


def student_autosave(path, n=300, payload_kib=64, seed=3):
    """Student post (profile A): checkpoint autosave and evidence capture, one transaction each, synchronous=FULL."""
    rng = random.Random(seed)

    def u():
        v = bytearray(rng.randbytes(16)); v[6] = (v[6] & 0x0F) | 0x40; v[8] = (v[8] & 0x3F) | 0x80; return bytes(v)
    db = connect(str(path)); db.execute('PRAGMA journal_mode=WAL')
    index_audit.profile_schema.install(db, 'A')
    for name in index_audit.EXTRA + (index_audit.HYGIENE,):
        db.executescript((index_audit.ROOT / name).read_text())
    H = hashlib.sha256(b'{}').digest()
    put = lambda t, **f: db.execute(f'INSERT INTO {t} ({",".join(f)}) VALUES ({",".join("?" for _ in f)})', tuple(f.values()))  # noqa: E731
    pol, sess, grp, w, ref, asg, at, ag, man, run, ep = [u() for _ in range(11)]
    put('policy_versions', policy_id=pol, version=1, kind='session', scope_id=sess, settings='{}', digest=H, created_at=0)
    put('lab_sessions', session_id=sess, mode='autonomous', status='active', policy_id=pol, policy_version=1, started_at=10)
    put('session_groups', group_id=grp, session_id=sess, label='pair')
    for o in (0, 1):
        put('session_group_members', member_id=u(), group_id=grp, participant_snapshot='{"alias":"synthetic"}', role='learner', ordinal=o)
    db.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?', (grp,))
    put('workstations', workstation_id=w, installation_id=u(), status='active')
    put('content_references', reference_id=ref, pack_code='synthetic', pack_version='1', pack_digest=H, experiment_code='E5', experiment_version='1', variant_code='bench', rubric_ref='bench', manifest_ref=H)
    put('session_assignments', assignment_id=asg, group_id=grp, content_reference_id=ref, policy_id=pol, policy_version=1, status='active')
    put('attempt_grants', grant_id=ag, assignment_id=asg, attempt_id=at, authorized_owner=w, policy_id=pol, policy_version=1, status='issued', issued_at=10)
    put('experiment_attempts', attempt_id=at, assignment_id=asg, grant_id=ag, status='in_progress', created_at=10)
    put('run_execution_manifests', manifest_id=man, content_reference_id=ref, resolved_dependency_digest=H, runtime_version='bench', schema_version=1, payload_digest=H, immutable_payload=b'{}')
    put('simulation_runs', run_id=run, attempt_id=at, execution_manifest_id=man, status='running', created_at=10)
    put('execution_epochs', epoch_id=ep, run_id=run, status='active', created_at=10)
    db.commit()
    blob = rng.randbytes(payload_kib * 1024)
    save, cap = [], []
    for k in range(n):
        s = time.perf_counter()
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT INTO state_checkpoints VALUES(?,?,?,?,?,?,?,?,?,?)', (run, ep, k, 1, 'bench', float(k), blob, hashlib.sha256(blob).digest(), len(blob), 10 + k))
        db.commit()
        save.append((time.perf_counter() - s) * 1000)
        s = time.perf_counter()
        db.execute('BEGIN IMMEDIATE')
        put('measurement_evidence', evidence_id=u(), attempt_id=at, run_id=run, epoch_id=ep, revision_number=k, instrument_entity_id='meter', component_slot='voltage',
            measurement_channel_id='reading', reading_sequence=k, capture_command_id=u(), quantity_code='voltage', unit_code='V', model_value=1.0, displayed_value=1.0,
            displayed_text='1.0', reading_status='VALID', context_schema_version=1, instrument_context='{}', simulation_time=float(k), captured_at=10 + k)
        db.commit()
        cap.append((time.perf_counter() - s) * 1000)
    db.close()
    return {'checkpoint_kib': payload_kib, 'autosave': summary(save), 'evidence_capture': summary(cap)}


def index_write_cost(n=2000, seed=5):
    """Insert cost of simulation_runs/execution_epochs with and without the two redundant indexes (in memory)."""
    out = {}
    for hygiene in (False, True):
        db = index_audit.build('A', hygiene=hygiene)
        rng = random.Random(seed)
        u = lambda: bytes([*rng.randbytes(6), 0x40 | rng.randrange(16), *rng.randbytes(1), 0x80 | rng.randrange(64), *rng.randbytes(7)])  # noqa: E731
        H = hashlib.sha256(b'{}').digest()
        put = lambda t, **f: db.execute(f'INSERT INTO {t} ({",".join(f)}) VALUES ({",".join("?" for _ in f)})', tuple(f.values()))  # noqa: E731
        pol, sess, grp, w, ref, asg = [u() for _ in range(6)]
        put('policy_versions', policy_id=pol, version=1, kind='session', scope_id=sess, settings='{}', digest=H, created_at=0)
        put('lab_sessions', session_id=sess, mode='autonomous', status='active', policy_id=pol, policy_version=1, started_at=10)
        put('session_groups', group_id=grp, session_id=sess, label='pair')
        for o in (0, 1):
            put('session_group_members', member_id=u(), group_id=grp, participant_snapshot='{"alias":"synthetic"}', role='learner', ordinal=o)
        db.execute('UPDATE session_groups SET frozen_at=10 WHERE group_id=?', (grp,))
        put('workstations', workstation_id=w, installation_id=u(), status='active')
        put('content_references', reference_id=ref, pack_code='synthetic', pack_version='1', pack_digest=H, experiment_code='E5', experiment_version='1', variant_code='bench', rubric_ref='bench', manifest_ref=H)
        put('session_assignments', assignment_id=asg, group_id=grp, content_reference_id=ref, policy_id=pol, policy_version=1, status='active')
        rows = []
        for _ in range(n):
            at, ag = u(), u()
            put('attempt_grants', grant_id=ag, assignment_id=asg, attempt_id=at, authorized_owner=w, policy_id=pol, policy_version=1, status='issued', issued_at=10)
            put('experiment_attempts', attempt_id=at, assignment_id=asg, grant_id=ag, status='in_progress', created_at=10)
            man = u()   # one execution manifest per run (unique)
            put('run_execution_manifests', manifest_id=man, content_reference_id=ref, resolved_dependency_digest=H, runtime_version='bench', schema_version=1, payload_digest=H, immutable_payload=b'{}')
            rows.append((at, man))
        db.commit()
        s = time.perf_counter()
        for at, man in rows:
            run = u()
            put('simulation_runs', run_id=run, attempt_id=at, execution_manifest_id=man, status='running', created_at=10)
            put('execution_epochs', epoch_id=u(), run_id=run, status='active', created_at=10)
        db.commit()
        out['after_015' if hygiene else 'before_015'] = {'rows': n, 'us_per_run_and_epoch': (time.perf_counter() - s) / n * 1e6}
        db.close()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--clients', type=int, default=55, help='postes for the P-03 history cadence')
    ap.add_argument('--years', type=int, default=1)
    ap.add_argument('--evidence', type=int, default=95)
    ap.add_argument('--body-kib', type=int, default=16, help='report body per bundle; P-03 cites 500 KiB, the v2 parser caps 256 KiB')
    ap.add_argument('--bursts', default='10,20,40,55,60,100')
    ap.add_argument('--burst-body-kib', type=int, default=250, help='report body in burst bundles (near the 256 KiB v2 cap)')
    ap.add_argument('--seed', type=int, default=20261203)
    ap.add_argument('--no-grade', action='store_true')
    ap.add_argument('--db', required=True, help='teacher database file to create (must not exist)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    path = Path(a.db)
    if path.exists():
        raise SystemExit(f'{path} exists; refusing to overwrite')
    free = shutil.disk_usage(path.parent).free
    works = a.clients * WEEKS * SEANCES_PER_WEEK * a.years

    def guard(per_work):
        need = per_work * works * 1.15
        print(f'  measured {per_work / 1024:.1f} KiB/work -> estimated {need / GIB:.2f} GiB, free {free / GIB:.2f} GiB', flush=True)
        if need > free - RESERVE:
            raise SystemExit(f'disk guard: estimated {need / GIB:.2f} GiB exceeds free space minus {RESERVE / GIB:.0f} GiB reserve')

    def progress(y, k, n):
        if k % 21 == 20:
            print(f'  year {y + 1} seance {k + 1}/{WEEKS * SEANCES_PER_WEEK} works {n}', flush=True)

    result = {'machine': {'platform': platform.platform(), 'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
                          'cpus': os.cpu_count()},
              # file names only: the result is committed and must not carry the operator's paths
              'params': vars(a) | {'db': path.name, 'out': Path(a.out).name, 'works_history': works}}
    bursts = [int(c) for c in a.bursts.split(',')]
    t = Teacher(path, a.seed, a.clients, a.evidence, a.body_kib * 1024, seats=max(bursts))
    r0, s = resources(), time.perf_counter()
    t.history(a.years, grade=not a.no_grade, guard=guard, progress=progress)
    result['history'] = {'works': t.works, 'seconds': time.perf_counter() - s, 'files_mib': files_mib(path), 'resources': delta(r0, resources())}
    print('history', json.dumps(result['history']), flush=True)
    result['reads'] = reads(t)
    # same data without the 015 lookup indexes, then 015 again (idempotent) before the bursts
    t.db.executescript('DROP INDEX ix_group_members_student; DROP INDEX ix_individual_results_member;')
    result['reads_without_015_lookup_indexes'] = reads(t)
    t.db.executescript((index_audit.ROOT / index_audit.HYGIENE).read_text())
    t.body_bytes = a.burst_body_kib * 1024
    result['bursts'] = [burst(t, c) for c in bursts]
    result['stress_no_retry'] = burst(t, max(bursts), busy_ms=20, retry=False)
    result['files_after_bursts_mib'] = files_mib(path)
    t.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    result['integrity'] = t.db.execute('PRAGMA quick_check').fetchone()[0]
    result['fk_violations'] = len(t.db.execute('PRAGMA foreign_key_check').fetchall())
    t.db.close()
    student = path.with_name(path.stem + '-student.db')
    if student.exists():
        raise SystemExit(f'{student} exists; refusing to overwrite')
    result['student'] = student_autosave(student)
    for suffix in ('', '-wal', '-shm'):
        Path(str(student) + suffix).unlink(missing_ok=True)
    result['index_write_cost'] = index_write_cost()
    Path(a.out).write_text(json.dumps(result, indent=1))
    for bu in result['bursts'] + [result['stress_no_retry']]:
        print(f"burst {bu['clients']:>3} busy={bu['busy_timeout_ms']} retry={bu['retry']}: p95 {bu['ack']['p95_ms']} ms, last ACK {bu['last_ack_ms']} ms, busy {bu['busy_events']}, failed {bu['failed']}, lost {bu['lost']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
