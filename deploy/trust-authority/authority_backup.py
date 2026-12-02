"""Encrypted SQLite backup + verified remote copy. Only an approved external remote and public GPG keyring."""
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
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    for x in ('data','output','gnupg-home','rclone-config'):p.add_argument('--'+x,type=Path,required=True)
    p.add_argument('--recipient',required=True);p.add_argument('--remote',required=True);a=p.parse_args()
    for x in (a.data,a.output,a.gnupg_home,a.rclone_config):require(x.is_absolute(),'absolute paths required')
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
    upload(out,a.rclone_config,a.remote)
    print('ST06_OFFSITE_BACKUP_VERIFIED',out.name,'sha256='+digest(out))
if __name__=='__main__':main()
