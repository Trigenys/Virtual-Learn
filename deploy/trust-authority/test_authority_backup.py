"""Real local GPG encryption/decryption and SQLite backup; simulated remote transport.
No external credentials, no live VPS or actual offsite claim.
"""
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import authority_backup as b

class BackupTests(unittest.TestCase):
    def test_encrypted_snapshot_and_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);data=base/'data';work=base/'snapshot';pub=base/'pub';priv=base/'priv'
            for d in (data,work,pub,priv):d.mkdir(mode=0o700)
            for name in ('state','keys'):(data/name).mkdir(mode=0o700)
            keys=data/'keys'
            for name in ('checkpoint','time'):
                b.run('openssl','genpkey','-algorithm','ED25519','-out',str(keys/(name+'.key')))
                (keys/(name+'.pub')).write_bytes(b.run('openssl','pkey','-in',str(keys/(name+'.key')),'-pubout'))
            b.run('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-keyout',str(keys/'tls.key'),'-out',str(keys/'tls.crt'))
            kid=hashlib.sha256(b.run('openssl','pkey','-pubin','-in',str(keys/'checkpoint.pub'),'-outform','DER')).hexdigest()
            dbfile=data/'state'/'authority.sqlite'
            with closing(sqlite3.connect(dbfile)) as db,db:
                db.execute('CREATE TABLE authority_identity(kid TEXT PRIMARY KEY)')
                db.execute('INSERT INTO authority_identity VALUES(?)',(kid,))
            for p in (dbfile,keys/'checkpoint.key',keys/'time.key',keys/'tls.key'):p.chmod(0o600)
            for name,content in [('acl.json','{"schema":1,"assignments":[]}'),('compose.env','VL_PORT=8797\n')]:
                p=data/name;p.write_text(content);p.chmod(0o600)
            b.snapshot(data,work)
            b.run('gpg','--homedir',str(priv),'--batch','--pinentry-mode','loopback','--passphrase','','--quick-generate-key','ST06 Backup Fixture <fixture@example.invalid>','rsa2048','encr','1d')
            listing=b.run('gpg','--homedir',str(priv),'--with-colons','--list-keys').decode()
            fingerprint=next(x.split(':')[9] for x in listing.splitlines() if x.startswith('fpr:'))
            exported=b.run('gpg','--homedir',str(priv),'--export',fingerprint)
            export=base/'pub.gpg';export.write_bytes(exported)
            b.run('gpg','--homedir',str(pub),'--batch','--import',str(export))
            with self.assertRaises(ValueError):b.encrypt(work,base/'refuse.gpg',priv,fingerprint)
            cipher=base/'backup.tar.gz.gpg';b.encrypt(work,cipher,pub,fingerprint)
            clear=b.run('gpg','--homedir',str(priv),'--batch','--pinentry-mode','loopback','--passphrase','','--decrypt',str(cipher))
            with tarfile.open(fileobj=io.BytesIO(clear),mode='r:gz') as tar:
                metadata=json.load(tar.extractfile('backup-metadata.json'))
                self.assertEqual(metadata['checkpointKid'],kid)
                self.assertEqual(hashlib.sha256(tar.extractfile('authority.sqlite').read()).hexdigest(),metadata['databaseSha256'])
                self.assertIn('keys/checkpoint.key',tar.getnames())
            # Test remote integrity behavior with isolated local fake transport.
            config=base/'rclone.conf';config.write_text('[fixture]\n');config.chmod(0o600)
            remote=base/'remote';remote.mkdir()
            def transport(*args,**kw):
                self.assertEqual(args[0],'rclone')
                source,dest=args[-2:]
                if dest.startswith('fixture:'):shutil.copyfile(source,remote/Path(dest).name)
                else:shutil.copyfile(remote/Path(source).name,dest)
                return b''
            with patch.object(b,'run',side_effect=transport):b.upload(cipher,config,'fixture:backups')
            def corrupt(*args,**kw):
                transport(*args,**kw)
                if not args[-1].startswith('fixture:'):Path(args[-1]).write_bytes(b'corrupt')
                return b''
            with patch.object(b,'run',side_effect=corrupt),self.assertRaises(ValueError):b.upload(cipher,config,'fixture:backups')
            self.assertTrue(cipher.is_file())
            print('ST06_BACKUP_FIXTURE_OK')
if __name__=='__main__':unittest.main()
