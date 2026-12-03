"""Real swtpm AK and NV_Certify, independent lab authority and real TUF fixture receipts."""
import base64
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from tpm_lab_support import run,start,stop,assert_free_ports
from trust_continuity import Journal
from test_nv_binding import TPMAnchor
from nv_attestation import parse_nv_attest,nv_name
from secure_enrollment import SecureEnrollment,CheckpointSigner,verify_checkpoint,command

def check(name,ok):
    assert ok,name
    CHECKS.append(name);print('PASS: '+name,flush=True)
def reject(fn):
    try:fn()
    except (ValueError,sqlite3.Error):return
    raise AssertionError('expected refusal')
def read_receipt(j):
    with closing(sqlite3.connect(j.file)) as db:
        return db.execute("SELECT receipt FROM states WHERE slot='active'").fetchone()[0]
def activate(root,blob,allow_failure=False):
    (root/'credential.blob').write_bytes(blob)
    session=root/'policy.ctx';out=root/'activated.bin'
    out.unlink(missing_ok=True)
    run('tpm2_startauthsession','--policy-session','-S',str(session))
    try:
        run('tpm2_policysecret','-S',str(session),'-c','e')
        result=run('tpm2_activatecredential','-Q','-c','0x81010002','-C','0x81010001','-i',str(root/'credential.blob'),'-o',str(out),'-P','session:'+str(session),allow_failure=allow_failure)
        return None if result.returncode else out.read_bytes()
    finally:run('tpm2_flushcontext',str(session),allow_failure=True)
def certify(root,nonce,index=TPMAnchor.INDEX):
    attest=root/'attestation.bin';sig=root/'sig.bin'
    run('tpm2_nvcertify','-C','0x81010002','-c','o','-g','sha256','-f','plain','-s','rsassa','-q',nonce.hex(),'-o',str(sig),'--attestation',str(attest),'--size','32',index)
    return attest.read_bytes(),sig.read_bytes()
CHECKS=[]
def main():
    f=json.load(sys.stdin);snaps=f['snapshots']
    bundle=lambda i:{k:base64.b64decode(v,validate=True) for k,v in snaps[i]['metadata'].items()}
    with tempfile.TemporaryDirectory(prefix='vl-nv-certify-') as tmp:
        root=Path(tmp);state=root/'swtpm';state.mkdir(mode=0o700)
        assert_free_ports()
        with (root/'swtpm.log').open('w+b') as log:
            p=start(state,log)
            try:
                # Only disposable simulator, handles explicitly reserved within it.
                run('tpm2_createek','-G','rsa','-c','0x81010001','-u',str(root/'ek.pub'))
                run('tpm2_createak','-C','0x81010001','-G','rsa','-g','sha256','-s','rsassa','-c',str(root/'ak.ctx'),'-u',str(root/'ak.pub'))
                run('tpm2_flushcontext','-t')
                run('tpm2_evictcontrol','-C','o','-c',str(root/'ak.ctx'),'0x81010002')
                run('tpm2_flushcontext','-t')
                run('tpm2_readpublic','-c','0x81010002','-f','pem','-o',str(root/'ak.pem'),'-q',str(root/'ak.qname'),'-n',str(root/'ak.name'))
                signer=(root/'ak.qname').read_bytes()
                # tpm2-tools name file is raw TPM2B_NAME contents; support length-prefixed output only if exact.
                if len(signer)==36 and signer[:2]==b'\x00\x22':signer=signer[2:]
                pem=(root/'ak.pem').read_bytes()
                authfile=root/'main-index-auth';authfile.write_bytes(os.urandom(16).hex().encode())
                run('tpm2_nvdefine',TPMAnchor.INDEX,'-C','o','-g','sha256','-s','32','-a','ownerread|authwrite|nt=extend','-p','file:'+str(authfile))
                anchor=TPMAnchor(run,root,authfile)
                j=Journal(root/'journal.sqlite',anchor,'fixture-device','fixture-repo','fixture-epoch')
                j.bootstrap(bundle(0),snaps[0]['clock'])
                identity=('fixture-device','fixture-repo','fixture-epoch')
                ids=dict(zip(('device','repository','epoch'),identity),policy='st06-lab-v1')
                # Separate authority signing key, never part of device state or TPM enrollment.
                keys=root/'authority-keys';keys.mkdir(mode=0o700)
                private=keys/'checkpoint.key';public=keys/'checkpoint.pub'
                command('openssl','genpkey','-algorithm','ED25519','-out',str(private))
                command('openssl','pkey','-in',str(private),'-pubout','-out',str(public))
                signer_service=CheckpointSigner(private,public)
                a=SecureEnrollment(root/'authority.sqlite',signer_service)
                ak_name=(root/'ak.name').read_bytes()
                if len(ak_name)==36 and ak_name[:2]==b'\x00\x22':ak_name=ak_name[2:]
                # The disposable CA signs the actual simulated EK public key, not a software substitute.
                from ek_certificate import validate_evidence
                run('tpm2_readpublic','-c','0x81010001','-f','pem','-o',str(root/'ek.pem'))
                ca=root/'fixture-ca.pem';cakey=root/'fixture-ca.key';leaf=root/'fixture-ek.pem'
                command('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=ST06 fixture CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign','-keyout',str(cakey),'-out',str(ca))
                command('openssl','req','-new','-key',str(cakey),'-subj','/CN=Fixture EK','-out',str(root/'fixture.csr'))
                (root/'ek.ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,keyEncipherment\nextendedKeyUsage=2.23.133.8.1\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n')
                command('openssl','x509','-req','-in',str(root/'fixture.csr'),'-CA',str(ca),'-CAkey',str(cakey),'-set_serial','1','-days','1','-force_pubkey',str(root/'ek.pem'),'-extfile',str(root/'ek.ext'),'-out',str(leaf))
                ek=(root/'ek.pub').read_bytes();ak=(root/'ak.pub').read_bytes();cert=leaf.read_bytes()
                derived,pub_derived,qn=validate_evidence(ek,ak,cert,b'',ca)
                check('EK certificate chain and TPM public areas derive exact AK Name and Qualified Name',derived==ak_name and qn==signer)
                reject(lambda:validate_evidence(ak,ak,cert,b'',ca))
                reject(lambda:validate_evidence(ek,ak,ca.read_bytes(),b'',ca))
                wrongca=root/'untrusted-ca.pem'
                command('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=Untrusted CA','-keyout',str(root/'untrusted.key'),'-out',str(wrongca))
                reject(lambda:validate_evidence(ek,ak,cert,b'',wrongca))
                check('untrusted certificate root, CA-as-leaf and wrong TPM public area rejected',True)
                nonce,blob=a.begin_certified(ids,ek,ak,cert,b'',ca,int(TPMAnchor.INDEX,16),read_receipt(j),anchor.read(),attributes=0x20020044)
                reject(lambda:a.challenge(*identity))
                check('approved enrollment alone cannot reconcile before credential activation',True)
                # Credential constructed for a different AK name cannot be activated by the actual AK.
                (root/'wrong-secret').write_bytes(bytes(32))
                wrong_name=ak_name[:2]+bytes([ak_name[2]^1])+ak_name[3:]
                command('tpm2_makecredential','-Q','-T','none','-u',str(root/'ek.pub'),'-s',str(root/'wrong-secret'),'-n',wrong_name.hex(),'-o',str(root/'wrong-blob'))
                check('real TPM refuses credential bound to another AK name',activate(root,(root/'wrong-blob').read_bytes(),True) is None)
                secret=activate(root,blob)
                eraw,esig=certify(root,nonce)
                reject(lambda:a.complete(identity,nonce,bytes(32),eraw,esig))
                reject(lambda:a.complete(('other-device',*identity[1:]),nonce,secret,eraw,esig))
                check('wrong activation secret and identity rejected',True)
                a.complete(identity,nonce,secret,eraw,esig)
                check('MakeCredential and ActivateCredential prove approved EK/AK possession with initial NV evidence',True)
                reject(lambda:a.complete(identity,nonce,secret,eraw,esig))
                reject(lambda:a.begin_approved(ids,(root/'ek.pub').read_bytes(),ak_name,pem,signer,int(TPMAnchor.INDEX,16),read_receipt(j),anchor.read(),attributes=0x20020044))
                check('enrollment replay and implicit replacement refused',True)
                nonce=a.challenge(*identity);raw,sig=certify(root,nonce)
                proof=parse_nv_attest(raw)
                check('genuine AK NV Certify has pinned index name and exact journal digest',proof['index']==nv_name(int(TPMAnchor.INDEX,16),0x20020044) and proof['digest']==anchor.read())
                check('fresh proof accepted against enrolled AK',a.reconcile(*identity,nonce,raw,sig,[])==(1,anchor.read()))
                reject(lambda:a.reconcile(*identity,nonce,raw,sig,[]))
                check('same challenge replay refused',True)
                fresh=a.challenge(*identity)
                reject(lambda:a.reconcile(*identity,fresh,raw,sig,[]))
                check('old signature cannot answer fresh challenge',True)
                raw2,sig2=certify(root,fresh)
                reject(lambda:a.reconcile('other-device',*identity[1:],fresh,raw2,sig2,[]))
                reject(lambda:a.reconcile(identity[0],identity[1],'other-epoch',fresh,raw2,sig2,[]))
                check('wrong device or enrollment epoch refused',True)
                bad=bytearray(sig2);bad[-1]^=1
                reject(lambda:a.reconcile(*identity,fresh,raw2,bytes(bad),[]))
                bad=bytearray(raw2);bad[-1]^=1
                reject(lambda:a.reconcile(*identity,fresh,bytes(bad),sig2,[]))
                reject(lambda:a.reconcile(*identity,fresh,raw2+b'x',sig2,[]))
                check('forged signature, content and trailing data rejected',True)
                # Certify a different actual NV index using the SAME legitimate AK.
                other='0x1500018'
                run('tpm2_nvdefine',other,'-C','o','-g','sha256','-s','32','-a','ownerread|ownerwrite|nt=extend')
                (root/'other.bin').write_bytes(bytes(32))
                run('tpm2_nvextend',other,'-C','o','-i',str(root/'other.bin'))
                wrong,ws=certify(root,fresh,other)
                reject(lambda:a.reconcile(*identity,fresh,wrong,ws,[]))
                check('valid AK signature over a different NV index rejected',True)
                check('invalid submissions did not consume correct challenge',a.reconcile(*identity,fresh,raw2,sig2,[])==(1,anchor.read()))
                stale=a.challenge(*identity);oldraw,oldsig=certify(root,stale)
                # Offline advance twice using exact previously TUF-verified metadata.
                checkpoint=j.observe()
                for i in (1,2):
                    assert j.prepare(bundle(i),snaps[i]['clock'])
                    j.commit(bundle(i),snaps[i]['clock'])
                j=Journal(j.file,anchor,'fixture-device','fixture-repo','fixture-epoch')
                chain=j.export_chain(1,checkpoint)
                check('durable journal exports exact offline transition chain after restart',len(chain)==2)
                new=a.challenge(*identity);r3,s3=certify(root,new)
                reject(lambda:a.reconcile(*identity,new,r3,s3,[]))
                reject(lambda:a.reconcile(*identity,new,r3,s3,[chain[1]]))
                reject(lambda:a.reconcile(*identity,new,r3,s3,list(reversed(chain))))
                check('fresh NV proof alone cannot skip checkpoint chain',True)
                check('two exact offline transitions advance external checkpoint',a.reconcile(*identity,new,r3,s3,chain)==(3,anchor.read()))
                with closing(sqlite3.connect(a.file)) as db:
                    body,signature=db.execute('SELECT body,signature FROM signed_checkpoint WHERE nonce=?',(new,)).fetchone()
                check('Ed25519 checkpoint verifies using pinned authority public key',verify_checkpoint(public,body,signature,identity,new,3,anchor.read()))
                reject(lambda:verify_checkpoint(public,body,signature,identity,stale,3,anchor.read()))
                reject(lambda:verify_checkpoint(public,body,signature,identity,new,2,anchor.read()))
                corrupt=bytes([signature[0]^1])+signature[1:]
                reject(lambda:verify_checkpoint(public,body,corrupt,identity,new,3,anchor.read()))
                check('checkpoint replay, rollback and modified signature rejected',True)
                reject(lambda:a.reconcile(*identity,stale,oldraw,oldsig,[]))
                check('previously genuine unconsumed old proof refused after checkpoint advanced',True)
                expired=a.challenge(*identity);er,es=certify(root,expired)
                with closing(sqlite3.connect(a.file)) as db,db:db.execute('UPDATE challenge SET expires=0 WHERE nonce=?',(expired,))
                reject(lambda:a.reconcile(*identity,expired,er,es,[]))
                check('expired challenge refused',True)
                # Force a signing failure: no accepted challenge or audit row may leak from rolled-back transaction.
                retry=a.challenge(*identity);rr,rs=certify(root,retry)
                a.checkpoint_signer=lambda *args: (_ for _ in ()).throw(ValueError('signer unavailable'))
                reject(lambda:a.reconcile(*identity,retry,rr,rs,[]))
                with closing(sqlite3.connect(a.file)) as db:
                    check('signer failure rolls back challenge and checkpoint audit',db.execute('SELECT used FROM challenge WHERE nonce=?',(retry,)).fetchone()==(0,) and db.execute('SELECT count(*) FROM signed_checkpoint').fetchone()==(3,))
                a.checkpoint_signer=signer_service
                with closing(sqlite3.connect(a.file)) as db:
                    check('checkpoint and accepted challenge audit atomic',db.execute('SELECT generation FROM device').fetchone()==(3,) and db.execute('SELECT count(*) FROM audit').fetchone()==(3,) and db.execute('SELECT count(*) FROM challenge WHERE used=1').fetchone()==(3,))
                # Exercise separately authorized NV writing on a disposable index, not the OS TPM.
                authindex='0x1500019';authfile=root/'nv-auth';authfile.write_bytes(os.urandom(16).hex().encode())
                run('tpm2_nvdefine',authindex,'-C','o','-g','sha256','-s','32','-a','ownerread|authwrite|nt=extend','-p','file:'+str(authfile))
                inp=root/'protected-input';inp.write_bytes(bytes(32))
                denied=run('tpm2_nvextend',authindex,'-C','o','-i',str(inp),allow_failure=True)
                check('protected NV index denies owner-hierarchy extend without index authorization',denied.returncode!=0)
                denied=run('tpm2_nvextend',authindex,'-C',authindex,'-i',str(inp),allow_failure=True)
                check('protected NV index denies missing index credential',denied.returncode!=0)
                run('tpm2_nvextend',authindex,'-C',authindex,'-P','file:'+str(authfile),'-i',str(inp))
                check('authorized NV index extend succeeds with correct credential',run('tpm2_nvread',authindex,'-C','o','-s','32').stdout==__import__('hashlib').sha256(bytes(64)).digest())
                from test_native_adapters import swtpm_codec
                swtpm_codec(root,run)
                check('native adapter command codec read/extend/refusal tested on swtpm',True)
                from test_enrollment_api import exercise as enroll_api
                from test_native_adapters import swtpm_submit
                enroll_api(root,identity,bundle(0),snaps[0]['clock'],f['node'],signer_service,public,ek,ak,cert,ca,run,swtpm_submit,check,reject)
                from test_native_provisioning import exercise as provision_native
                provision_native(root,swtpm_submit,run,ek,cert,ca,bundle(0),snaps[0]['clock'],check,reject)
                from test_authority_transport import exercise
                exercise(root,a,j,identity,certify,bundle,snaps[3]['clock'],public,f['node'],f['manifests'],check,reject)
            finally:stop(p)
    report={'scope':'real swtpm NV_Certify, pinned lab AK, local authority reference','checks':CHECKS,'count':len(CHECKS),'production_enrollment':False,'remote_service_deployed':False,'trusted_time_qualified':False}
    Path(os.environ['ST06_NV_ATTESTATION_REPORT']).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__':main()
