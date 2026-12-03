import json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import authority_backup as b

class SharedStorageTests(unittest.TestCase):
    def test_shared_config_exact_transport_and_scope(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"backup.env"
            common="VL_DATA=/authority\nVL_BACKUP_OUTPUT=/ciphertexts\nVL_GPG_HOME=/gpg\nVL_GPG_RECIPIENT=approved\n"
            path.write_text(common+"VL_STORAGE_CLIENT=/client.py\nVL_STORAGE_CONFIG=/storage.json\n");path.chmod(0o600)
            args=b.configured_args(path,Path("/authority"))
            self.assertIn("--storage-client",args);self.assertNotIn("--rclone-config",args)
            with self.assertRaises(ValueError):b.configured_args(path,Path("/different"))
            path.write_text(path.read_text()+"VL_BACKUP_REMOTE=remote:path\n")
            with self.assertRaises(ValueError):b.configured_args(path)
    def test_verified_snapshot_required(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);client=root/"client.py";client.write_text("# fixture\n");client.chmod(0o600)
            cfg=root/"storage.json";cfg.write_text(json.dumps(dict(tenant="virtual-learn",repository="authority")));cfg.chmod(0o600)
            out=root/"cipher.gpg";out.write_bytes(b"ciphertext");out.chmod(0o600)
            proof={"snapshot":"a"*64,"byteRoundTrip":True,"fullRepositoryCheck":True,"sha256":{str(out):b.digest(out)}}
            with patch.object(b,"STORAGE_CLIENT_SHA256",b.digest(client)),patch.object(b,"run",return_value=(json.dumps(proof)+"\nTRIGENYS_OFFSITE_BACKUP_VERIFIED\n").encode()) as run:
                b.upload_storage(out,client,cfg)
                self.assertIn("--full-check",run.call_args.args)
                run.return_value=(json.dumps({**proof,"sha256":{str(out):"0"*64}})+"\nTRIGENYS_OFFSITE_BACKUP_VERIFIED\n").encode()
                with self.assertRaises(ValueError):b.upload_storage(out,client,cfg)
                cfg.write_text(json.dumps(dict(tenant="other",repository="authority")))
                with self.assertRaises(ValueError):b.upload_storage(out,client,cfg)
if __name__=="__main__":unittest.main()
