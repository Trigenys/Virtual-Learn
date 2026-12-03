"""Encrypted SQLite backup + verified remote copy. Only an approved external remote and public GPG keyring."""
import sys
import argparse, datetime, fcntl, hashlib, json, os, re, shutil, sqlite3, stat, subprocess, tarfile, tempfile, time
from pathlib import Path
from contextlib import closing

def require(ok,msg):
    if not ok:raise ValueError(msg)
def run(*args,timeout=60):
    r=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
    require(r.returncode==0,'operation failed: '+str(args[0]))
    return r.stdout
def private(p,dir=False):
    s=p.lstat()
    require((stat.S_ISDIR(s.st_mode) if dir else stat.S_ISREG(s.st_mode)) and s.st_uid==os.getuid() and s.st_mode&0o077==0,'unsafe private path')
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def snapshot(data,work):
    private(data,True);private(data/'state',True);private(data/'keys',True)
    src=data/'state'/'authority.sqlite';private(src)
    dst=work/'authority.sqlite';deadline=time.monotonic()+60
    def progress(*args):require(time.monotonic()<deadline,'backup deadline')
    with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True,timeout=3)) as s,closing(sqlite3.connect(dst)) as d:
        s.backup(d,pages=64,progress=progress,sleep=.05)
        require(d.execute('PRAGMA integrity_check').fetchone()==('ok',),'SQLite integrity')
        rows=d.execute('SELECT kid FROM authority_identity').fetchall()
        require(len(rows)==1,'authority identity');kid=rows[0][0]
    dst.chmod(0o600)
    keys=work/'keys';keys.mkdir(mode=0o700)
    def copy(p,q,limit):
        require(stat.S_ISREG(p.lstat().st_mode) and p.stat().st_size<=limit,'file bounds')
        shutil.copyfile(p,q);q.chmod(0o600)
    for name in ('checkpoint.key','checkpoint.pub','time.key','time.pub','tls.key','tls.crt'):
        p=data/'keys'/name
        if name.endswith('.key'):private(p)
        copy(p,keys/name,65536)
    for name in ('checkpoint','time'):
        pub=run('openssl','pkey','-pubin','-in',str(keys/(name+'.pub')),'-outform','DER')
        derived=run('openssl','pkey','-in',str(keys/(name+'.key')),'-pubout','-outform','DER')
        require(pub==derived,'signing key mismatch')
        if name=='checkpoint':require(hashlib.sha256(pub).hexdigest()==kid,'checkpoint kid mismatch')
    require(run('openssl','x509','-in',str(keys/'tls.crt'),'-pubkey','-noout')==run('openssl','pkey','-in',str(keys/'tls.key'),'-pubout'),'TLS key mismatch')
    if (data/'keys'/'enrollment-approval').exists():
        p=data/'keys'/'enrollment-approval';private(p,True)
        q=keys/'enrollment-approval';q.mkdir(mode=0o700)
        for name in ('approval.json','roots.pem','intermediates.pem','bootstrap.json'):copy(p/name,q/name,1500000)
    for name in ('acl.json','compose.env'):
        private(data/name);copy(data/name,work/name,65536)
    (work/'backup-metadata.json').write_text(json.dumps({'schema':1,'checkpointKid':kid,'databaseSha256':digest(dst),'createdUtc':datetime.datetime.now(datetime.timezone.utc).isoformat()},sort_keys=True)+'\n')
def encrypt(work,out,home,recipient):
    private(home,True)
    require(re.fullmatch(r'[0-9A-F]{40}|[0-9A-F]{64}',recipient),'full approved fingerprint')
    args=['gpg','--homedir',str(home),'--batch','--no-tty','--no-auto-key-retrieve']
    listing=run(*args,'--with-colons','--list-keys',recipient).decode()
    require(any(x.split(':')[9]==recipient for x in listing.splitlines() if x.startswith('fpr:')),'recipient not found')
    require(not any(x.startswith(b'sec:') for x in run(*args,'--with-colons','--list-secret-keys').splitlines()),'private key forbidden on backup host')
    with out.open('xb') as f:
        proc=subprocess.Popen(args+['--trust-model','always','--recipient',recipient,'--encrypt'],stdin=subprocess.PIPE,stdout=f,stderr=subprocess.DEVNULL)
        try:
            with tarfile.open(fileobj=proc.stdin,mode='w|gz') as tar:
                for p in sorted(work.iterdir()):tar.add(p,arcname=p.name)
            proc.stdin.close();require(proc.wait(timeout=60)==0,'encryption failed')
            f.flush();os.fsync(f.fileno())
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
    require(out.stat().st_size>0,'empty ciphertext')
def upload(out,config,remote):
    private(config)
    require(re.fullmatch(r'[A-Za-z0-9_-]+:[A-Za-z0-9_./-]+',remote) and '..' not in remote.split(':',1)[1].split('/'),'approved remote prefix required')
    dest=remote.rstrip('/')+'/'+out.name
    args=['rclone','--config',str(config),'--contimeout','10s','--timeout','30s','--retries','2']
    run(*args,'copyto','--immutable',str(out),dest,timeout=180)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='vl-cipher-readback-') as tmp:
        received=Path(tmp)/'ciphertext'
        run(*args,'copyto',dest,str(received),timeout=180)
        require(received.stat().st_size==out.stat().st_size and digest(received)==digest(out),'remote ciphertext mismatch')
# Reviewed shared client from Trigenys/trigenys-storage@0bbd2ab7c1fe3a653eda0265b9cd707186928d87.
STORAGE_CLIENT_SHA256='2f9d35f7653312cbfeddfd60065c420350d2d0e13fb379e7e91b521fc8aee986'

def upload_storage(out,client,config):
    private(config)
    st=client.lstat()
    require(client.is_absolute() and client.resolve()==client and stat.S_ISREG(st.st_mode) and st.st_uid in (0,os.getuid()) and not st.st_mode&0o022 and digest(client)==STORAGE_CLIENT_SHA256,'reviewed shared Storage client required')
    cfg=json.loads(config.read_text())
    require((cfg.get('tenant'),cfg.get('repository'))==('virtual-learn','authority'),'wrong shared Storage repository')
    output=run(sys.executable,str(client),'--config',str(config),'--backup',str(out),'--tag','virtual-learn-authority','--full-check',timeout=550).decode().splitlines()
    require(len(output)==2 and output[1]=='TRIGENYS_OFFSITE_BACKUP_VERIFIED','shared client did not verify backup')
    proof=json.loads(output[0])
    require(proof.get('byteRoundTrip') is True and proof.get('fullRepositoryCheck') is True and proof.get('sha256')=={str(out):digest(out)} and re.fullmatch(r'[0-9a-f]{8,64}',proof.get('snapshot','')),'shared backup proof mismatch')

def configured_args(path,expected_data=None):
    private(path)
    require(path.stat().st_size<=8192,'backup configuration too large')
    common={'VL_DATA':'--data','VL_BACKUP_OUTPUT':'--output','VL_GPG_HOME':'--gnupg-home','VL_GPG_RECIPIENT':'--recipient'}
    legacy={'VL_RCLONE_CONFIG':'--rclone-config','VL_BACKUP_REMOTE':'--remote'}
    shared={'VL_STORAGE_CLIENT':'--storage-client','VL_STORAGE_CONFIG':'--storage-config'}
    cfg={}
    for line in path.read_text().splitlines():
        if not line or line.startswith('#'):continue
        k,sep,v=line.partition('=')
        require(sep and k in (common|legacy|shared) and k not in cfg and v and v.strip()==v and not any(c in v for c in map(chr,(39,34,13,10,92))),'invalid literal backup configuration')
        cfg[k]=v
    mapping=common|shared if set(cfg)==set(common|shared) else common|legacy
    require(set(cfg)==set(mapping) and (expected_data is None or cfg['VL_DATA']==str(expected_data)),'backup scope or transport mismatch')
    return [x for k,flag in mapping.items() for x in (flag,cfg[k])]

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    for x in ('data','output','gnupg-home'):p.add_argument('--'+x,type=Path,required=True)
    for x in ('rclone-config','storage-client','storage-config'):p.add_argument('--'+x,type=Path)
    p.add_argument('--recipient',required=True);p.add_argument('--remote')
    argv=sys.argv[1:]
    if argv and argv[0]=='--env-file':
        require(len(argv) in (2,4) and (len(argv)==2 or argv[2]=='--expected-data'),'invalid env-file arguments')
        argv=configured_args(Path(argv[1]),Path(argv[3]) if len(argv)==4 else None)
    a=p.parse_args(argv)
    shared=bool(a.storage_client and a.storage_config and not a.rclone_config and not a.remote)
    legacy=bool(a.rclone_config and a.remote and not a.storage_client and not a.storage_config)
    require(shared or legacy,'select exactly one approved backup transport')
    for x in (a.data,a.output,a.gnupg_home,*((a.storage_client,a.storage_config) if shared else (a.rclone_config,))):require(x.is_absolute(),'absolute paths required')
    private(a.data,True);private(a.output,True)
    require(a.output!=a.data and a.data not in a.output.parents,'separate backup directory required')
    with (a.data/'.acl-operator.lock').open('a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        out=a.output/('virtual-learn-trust-'+stamp+'-'+os.urandom(4).hex()+'.tar.gz.gpg')
        partial=out.with_suffix('.gpg.partial')
        try:
            with tempfile.TemporaryDirectory(prefix='vl-plain-',dir=a.output) as tmp:
                snapshot(a.data,Path(tmp));encrypt(Path(tmp),partial,a.gnupg_home,a.recipient)
            os.replace(partial,out)
        finally:partial.unlink(missing_ok=True)
    if shared:upload_storage(out,a.storage_client,a.storage_config)
    else:upload(out,a.rclone_config,a.remote)
    print('ST06_OFFSITE_BACKUP_VERIFIED',out.name,'sha256='+digest(out))
if __name__=='__main__':main()
