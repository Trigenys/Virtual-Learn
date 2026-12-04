#!/usr/bin/env python3
"""Qualification DB-06 locale, sans installation ni mutation du dépôt.
Windows : py -3 qualifier_db06.py
Linux : python3 qualifier_db06.py
Utilise uniquement Git et Python >= 3.12, avec les accès GitHub existants.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile

REPO = 'https://github.com/Trigenys/Virtual-Learn.git'
REFERENCE = 'c9a16a03d26fddfc43736dc021069a18f5ff82cd'
CANDIDATE = '0c7e75007d8d5cb377e0689a9c2101765fd18d9a'
LAB = 'bab6c7325d2904fae5b2a745ea024c2c4970d0a0'
SQL = {
    '001_autonomous_core.sql': '56f0e0b5f8e006af110bd67951fbe291447d4fce',
    '002_read_models.sql': 'f2db4ac46b98cbd81ad930123df83062a3e2932a',
    '003_exchange_common.sql': '7e654e052d0187177989c0ff57a49aeb272e4f5a',
    '004_exchange_sender.sql': '407f9a1f6189c6947f2b8d52fd2c5c17b74e953e',
    '005_exchange_receiver.sql': 'aa69571214cdb761ff44d39de2a51537557bc1d9',
    '006_school_roster.sql': '40c4103ef81d39ff0e3dfed92063ba5d0972d432',
    '007_teacher_profile_guards.sql': '8c7e224f5b3df6ff8242eced4685735e1bb890ed',
    '008_evaluation.sql': '09d223d86404d744eda6062a3209c7426a8c3c85',
    '009_session_control.sql': '9f5384e9a3bc6deb89d15b1757455a5151041d6a',
    '010_scientific_journal.sql': 'f12413689c0635103544c549c1d96e9b465b15a8',
    '011_interop.sql': '0e648f39ac8fcd0b5ac153fb9fe4fe7511088ea7',
    '012_received_evidence.sql': 'c086ea3f72c6e9b2060b5dea4a3fc7eff896d424',
    '013_asset_registry.sql': 'e1a12d44fe1adbee969b65b1233b7af014ce8777',
    '014_pack_lifecycle.sql': 'd0d4cdc155171237cb137c00e44e98117d3d00c7',
    '015_index_hygiene.sql': 'c22946caf7fe5860783ddaee6a4d48692a9f7317',
    'profile_schema.py': 'c39a888dfc7cb804ea01c6466bcb5292e98ed5d2',
}
BASE = dict(SQL)
BASE['migration_runner.py'] = 'c80f2535e47ee5897496e97faec87e931e725f94'
FIX = {**SQL, 'migration_runner.py': 'e0be2b44e6f74dd253d9316c4de4850bc659231c',
       'migration_durability.py': '2414fffdcd508e0123e5982fc83c6056bd30dc73',
       'test_migrations.py': '98d971195fc62583c1537547ccc09c04bc76a183',
       'test_migration_durability.py': '814896bd0b373ac77eafbd7b4a505bb66ecc5b0b'}
MATRIX = '56de8abca9585134a77fef447729b47914f84fcf'
MATRIX_RUN = r'''import json,sys,tempfile
from pathlib import Path
sys.path[:0] = [sys.argv[1], sys.argv[2]]
import migration_runner as runner
import db06_migration_matrix as matrix
with tempfile.TemporaryDirectory(prefix='vl-real-matrix-') as tmp:
    rows = matrix.case_matrix(runner,Path(tmp))
print(json.dumps(rows))
'''


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode('ascii')+data).hexdigest()


def git(root, *args, timeout=180):
    p = subprocess.run(['git', '-C', str(root), *args], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout, check=False)
    if p.returncode:
        # Do not copy possible credential-helper output into a persistent report.
        raise RuntimeError(f'Git {args[0]} a echoue (code {p.returncode}). Verifier acces GitHub, authentification et reseau.')
    return p.stdout


def ensure_revision(root, revision):
    try:
        actual = git(root, 'rev-parse', '--verify', revision+'^{commit}').decode().strip()
    except RuntimeError:
        git(root, 'fetch', '--no-tags', '--depth=1', REPO, revision)
        actual = git(root, 'rev-parse', '--verify', revision+'^{commit}').decode().strip()
    require(actual == revision, 'revision Git inattendue')


def export_file(root, revision, path, expected, target):
    data = git(root, 'show', f'{revision}:{path}')
    require(blob(data) == expected, f'empreinte Git inattendue : {path}')
    with target.open('xb') as f:
        f.write(data)
    return hashlib.sha256(data).hexdigest()


def export_sources(root, revision, lock, dest):
    dest.mkdir()
    return {name: export_file(root,revision,'spikes/sqlite-core/'+name,sha,dest/name)
            for name,sha in lock.items()}


def run_python(code, args, cwd, timeout=300):
    return subprocess.run([sys.executable,'-I','-B','-c',code,*map(str,args)], cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          encoding='utf-8',errors='replace',timeout=timeout, check=False)


def matrix_run(source, lab, root):
    p = run_python(MATRIX_RUN, [source,lab], root)
    require(p.returncode == 0, 'matrice en echec : '+p.stderr[-3000:])
    rows = json.loads(p.stdout)
    versions = {'A':[0,1,3,4,7,8], 'S':[0,1,3,4,7,8], 'T':[0,1,2,3,5,6,7,8]}
    expected = {(profile,mode,v) for profile,vs in versions.items() for mode in ('wal','delete') for v in vs}
    keys = [(r['profile'],r['journal'],r['start']) for r in rows]
    require(len(keys)==40 and set(keys)==expected, 'matrice incomplete ou dupliquee')
    require(all(r['passed'] is True and r['idempotent'] is True and r['end']==9 for r in rows),'oracle matrice incomplet')
    require(all(r['restore_verified'] is True and r['backup_verified'] is True for r in rows if r['start']!=0),'restauration manquante')
    return rows


def regression(source, root):
    code = r'''import sys,unittest,json
sys.path.insert(0,sys.argv[1])
suite=unittest.defaultTestLoader.loadTestsFromNames(['test_migration_durability','test_migrations'])
r=unittest.TextTestRunner(verbosity=2).run(suite)
print(json.dumps({'ran':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'skipped':[list(x) for x in [(str(t),why) for t,why in r.skipped]],'success':r.wasSuccessful()}))
sys.exit(0 if r.wasSuccessful() else 1)
'''
    p=run_python(code,[source],root,timeout=600)
    try:
        result=json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError,IndexError):
        result={'success':False,'ran':0,'skipped':[]}
    result.update(exit_code=p.returncode, log=p.stderr[-30000:])
    require(p.returncode==0 and result['success'] and result['ran']>0, 'regression DB06 en echec : '+p.stderr[-4000:])
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,help='checkout local existant : lecture des objets Git uniquement, sans fetch ni changement de branche')
    parser.add_argument('--output',type=Path,default=Path.cwd()/('db06-qualification-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json'))
    args=parser.parse_args()
    report={'scope':'DB06 Python / SQLite local, not Rust or QEMU; no physical power-loss qualification',
            'reference':REFERENCE,'candidate':CANDIDATE,'lab':LAB,'python':platform.python_version(),
            'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'status':'NOT_EXECUTED','stages':{}}
    out=args.output.resolve()
    # Reserve report name before running, never overwrite a prior proof.
    with out.open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2)
    rc=1
    try:
        require(sys.version_info >= (3,12),'Python 3.12 ou superieur requis')
        require(shutil.which('git') is not None,'Git non disponible dans PATH')
        with tempfile.TemporaryDirectory(prefix='vl-db06-qualification-') as tmp:
            work=Path(tmp)
            if args.repo:
                repo=args.repo.resolve()
                for rev in (REFERENCE,CANDIDATE,LAB):
                    require(git(repo,'rev-parse','--verify',rev+'^{commit}').decode().strip()==rev,'revision absente du depot local')
            else:
                repo=work/'repo';repo.mkdir()
                git(repo,'init','--quiet','--template=')
                for rev in (REFERENCE,CANDIDATE,LAB):
                    print('Recuperation de '+rev[:12],flush=True)
                    ensure_revision(repo,rev)
            base,fix,lab=(work/n for n in ('reference','candidate','lab'))
            report['stages']['source_sha256']={'reference':export_sources(repo,REFERENCE,BASE,base),
                                                'candidate':export_sources(repo,CANDIDATE,FIX,fix)}
            lab.mkdir()
            report['stages']['source_sha256']['matrix']=export_file(repo,LAB,'spikes/persistence-native/lab/db06_migration_matrix.py',MATRIX,lab/'db06_migration_matrix.py')
            print('Sources exactes verifiees. Matrice historique...',flush=True)
            report['stages']['reference_matrix']=matrix_run(base,lab,work)
            print('Matrice du correctif...',flush=True)
            report['stages']['candidate_matrix']=matrix_run(fix,lab,work)
            print('Regression complete DB06 et tests de durabilite...',flush=True)
            report['stages']['candidate_regression']=regression(fix,work)
            report['status']='PASS_WITH_SKIPS' if report['stages']['candidate_regression']['skipped'] else 'PASS'
            rc=0
    except (Exception, KeyboardInterrupt) as e:
        report['status']='FAILED_OR_BLOCKED'
        report['error']=str(e)
        print('Qualification non acquise : '+str(e),file=sys.stderr)
    finally:
        out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('Rapport : '+str(out),flush=True)
    return rc


if __name__=='__main__':
    raise SystemExit(main())
