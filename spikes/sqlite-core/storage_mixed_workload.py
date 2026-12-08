"""Finite open-loop scheduled ST-08 lab: actual pack lifecycle and catalogue.

One writer, disposable DB, real CAS, fixture trust and synthetic save rows.
No runtime scheduler, TUF/ZIP import, application SLA or hard quota claim.
"""
import argparse
from contextlib import closing
import hashlib
import io
import itertools
import json
from pathlib import Path
import platform
import sqlite3
import statistics
import tempfile
import threading
import time

from local_cas import LocalCAS
from pack_lifecycle import Packs
from pack_catalogue import list_candidates
from exchange_spike import transaction
from storage_sqlite_calibration import schema, sizes

HERE=Path(__file__).resolve().parent
TARGET='win-x64'
MODES=('save-only','mixed-short','mixed-pinned')
SAVE_COUNT=40
PACK_COUNT=6
INTERVAL_NS=2_000_000


def raw_pack(code,version,assets,dependencies=()):
    return json.dumps(dict(v=1,pack=code,version=str(version),platform=TARGET,
                           sequence=version,assets=assets,dependencies=list(dependencies)),
                      separators=(',',':')).encode()


def wait_until(deadline):
    delay=deadline-time.perf_counter_ns()
    if delay>0:
        time.sleep(delay/1e9)


def summarize(values):
    return dict(n=len(values),median_ns=statistics.median(values),max_ns=max(values)) if values else dict(n=0)


def run_case(page,mode,repeat):
    if page not in (1024,4096) or mode not in MODES:
        raise ValueError('unsupported lab scenario')
    with tempfile.TemporaryDirectory(prefix='vl-st08-mixed-') as tmp:
        root=Path(tmp); path=root/'packs.db'; cas=LocalCAS(root/'cas')
        data=b'fixture asset'*64
        h=hashlib.sha256(data).hexdigest()
        cas.put(io.BytesIO(data),h,len(data))
        assets=[dict(sha256=h,size=len(data),purpose=f'asset-{i:04d}',
                     media_type='application/octet-stream') for i in range(128)]
        trusted=set()
        def authorize(raw):
            trusted.add(hashlib.sha256(raw).digest())
            return raw
        with closing(sqlite3.connect(path,isolation_level=None,timeout=2)) as db:
            db.execute(f'PRAGMA page_size={page}')
            assert db.execute('PRAGMA journal_mode=WAL').fetchone()==('wal',)
            db.execute('PRAGMA synchronous=FULL')
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA recursive_triggers=ON')
            db.execute('PRAGMA wal_autocheckpoint=0')
            for sql in schema(HERE): db.executescript(sql)
            db.execute('CREATE TABLE lab_saves(id INTEGER PRIMARY KEY, payload BLOB NOT NULL) STRICT')
            packs=Packs(db,cas,TARGET,lambda raw:hashlib.sha256(raw).digest() in trusted)
            core=authorize(raw_pack('core',1,assets[:1])); packs.stage(core,1)
            instrument=authorize(raw_pack('instrument',1,assets[:1],[hashlib.sha256(core).hexdigest()]))
            packs.stage(instrument,1)
            dep=hashlib.sha256(instrument).hexdigest()
            for version in range(1,9):
                packs.stage(authorize(raw_pack('history',version,assets[:8],[dep])),1)
            candidates=[authorize(raw_pack('mixed',i+1,assets,[dep])) for i in range(PACK_COUNT)]
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            ready=threading.Event(); start=threading.Event(); done=threading.Event(); read_complete=threading.Event()
            errors=[]; reads=[]; pinned_counts=[]; origin=[0]
            def reader():
                try:
                    with closing(sqlite3.connect(path,isolation_level=None,timeout=2)) as rd:
                        rd.execute('PRAGMA query_only=ON')
                        if mode=='mixed-pinned':
                            rd.execute('BEGIN')
                            pinned_counts.append(rd.execute('SELECT count(*) FROM installed_packs').fetchone()[0])
                        ready.set()
                        if not start.wait(5): raise RuntimeError('start timeout')
                        for i in range(SAVE_COUNT):
                            if done.is_set(): raise RuntimeError('early stop')
                            deadline=origin[0]+i*INTERVAL_NS
                            wait_until(deadline)
                            began=time.perf_counter_ns()
                            page_result=list_candidates(rd,TARGET,limit=20)
                            assert page_result.rows
                            end=time.perf_counter_ns()
                            reads.append(dict(scheduled_ns=i*INTERVAL_NS,wait_ns=max(0,began-deadline),
                                              service_ns=end-began,latency_ns=end-deadline))
                        read_complete.set()
                        if mode=='mixed-pinned':
                            if not done.wait(5): raise RuntimeError('writer timeout')
                            pinned_counts.append(rd.execute('SELECT count(*) FROM installed_packs').fetchone()[0])
                            rd.rollback()
                except BaseException as e:
                    errors.append(repr(e)); ready.set(); read_complete.set()
            thread=None
            if mode!='save-only':
                thread=threading.Thread(target=reader,daemon=True); thread.start()
                if not ready.wait(5): raise RuntimeError('reader timeout')
            jobs=[(i*INTERVAL_NS,'save',i) for i in range(SAVE_COUNT)]
            if mode!='save-only':
                jobs += [(1_000_000+i*12_000_000,'pack',i) for i in range(PACK_COUNT)]
            jobs += [(9_000_000+i*10_000_000,'checkpoint',i) for i in range(7)]
            jobs.sort()
            observations=[]; checkpoints=[]; peak=sizes(path)
            origin[0]=time.perf_counter_ns()+5_000_000; start.set()
            try:
                for offset,kind,i in jobs:
                    deadline=origin[0]+offset; wait_until(deadline)
                    began=time.perf_counter_ns()
                    if kind=='save':
                        with transaction(db): db.execute('INSERT INTO lab_saves VALUES(?,?)',(i,b'x'*4096))
                    elif kind=='pack':
                        packs.stage(candidates[i],2)
                    else:
                        checkpoints.append(tuple(db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone()))
                    end=time.perf_counter_ns()
                    observations.append(dict(kind=kind,scheduled_ns=offset,wait_ns=max(0,began-deadline),
                                             service_ns=end-began,latency_ns=end-deadline))
                    for k,v in sizes(path).items(): peak[k]=max(peak[k],v)
                if thread is not None:
                    if not read_complete.wait(5): raise RuntimeError('catalogue read timeout')
                final_before=tuple(db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone())
                for k,v in sizes(path).items(): peak[k]=max(peak[k],v)
            finally:
                done.set()
                if thread is not None: thread.join(5)
            if thread is not None and thread.is_alive(): raise RuntimeError('reader did not exit')
            if errors: raise RuntimeError(str(errors))
            if mode!='save-only': assert len(reads)==SAVE_COUNT
            expected=10+(PACK_COUNT if mode!='save-only' else 0)
            assert db.execute('SELECT id,payload FROM lab_saves ORDER BY id').fetchall()==[(i,b'x'*4096) for i in range(SAVE_COUNT)]
            assert db.execute('SELECT count(*) FROM installed_packs').fetchone()==(expected,)
            assert db.execute('SELECT count(*) FROM pack_dependencies').fetchone()==(expected-1,)
            assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
            assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
            cas.verify(h,len(data))
            if mode=='mixed-pinned': assert pinned_counts==[10,10]
            after=tuple(db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone())
            assert after[1]==after[2]
            return dict(page=page,mode=mode,repeat=repeat,observations=observations,reads=reads,
                        peak_logical=peak,checkpoints=checkpoints,final_before=final_before,final_after=after,
                        saves_verified=SAVE_COUNT,packs_verified=expected,pinned_counts=pinned_counts)


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--output',type=Path,required=True); args=parser.parse_args()
    cases=[run_case(page,mode,repeat) for page,mode,repeat in itertools.product((1024,4096),MODES,(1,2,3))]
    result=dict(schema='vl-st08-mixed-workload/1',python=platform.python_version(),sqlite=sqlite3.sqlite_version,
                platform=platform.platform(),cases=cases,scope='scheduled laboratory workload; not target performance')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    for mode in MODES:
        rows=[r for r in cases if r['mode']==mode]
        saves=[o['latency_ns'] for r in rows for o in r['observations'] if o['kind']=='save']
        print(mode,summarize(saves),'wal_max',max(r['peak_logical']['wal'] for r in rows))


if __name__=='__main__': main()
