"""TBS transport uses real API on Windows; same command codec exercised on swtpm TCP only."""
import json
import os
import socket
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from windows_native_anchor import NVAnchor,WindowsTBS,header,parse_response,tpm2b
from trust_continuity import sha

class CodecTests(unittest.TestCase):
    def test_reject_bad_response(self):
        for r in (b'',header(0x8001,1,b''),header(0x8002,0,b''),header(0x8001,0,b'')+b'x'):
            with self.assertRaises(ValueError):parse_response(r,0x8001)
    def test_index_and_credential_bounds(self):
        for idx in (0x01c00002,0x1500000):
            with self.assertRaises(ValueError):NVAnchor(lambda r:b'',idx,b'',b'')
    def test_boot_clock(self):
        from boot_clock import boot_elapsed_ns
        first=boot_elapsed_ns();self.assertGreater(first,0);self.assertGreaterEqual(boot_elapsed_ns(),first)
    def test_dpapi_user_scoped(self):
        if sys.platform!='win32':self.skipTest('Windows only')
        from windows_credentials import seal,unseal
        credential=os.urandom(32);name=b'\x00\x0b'+bytes(32);index=0x150001a
        context=b'fixture-service'
        sealed=seal(credential,context+b'\x00'+struct.pack('>I',index)+name)
        self.assertNotEqual(sealed,credential)
        native=NVAnchor.from_dpapi(lambda _:b'',index,name,sealed,context)
        self.assertEqual(native.credential,credential)
        with self.assertRaises(OSError):NVAnchor.from_dpapi(lambda _:b'',index,name,sealed,b'another-context')
        bad=sealed[:-1]+bytes([sealed[-1]^1])
        with self.assertRaises((OSError,ValueError)):NVAnchor.from_dpapi(lambda _:b'',index,name,bad,context)
    def test_dpapi_pilot_state(self):
        if sys.platform!='win32':self.skipTest('Windows only')
        from native_provisioning import EK_TEMPLATE,AK_TEMPLATE,KeyBlobs
        from windows_pilot_state import PilotState,save,load
        from windows_native_anchor import tpm2b
        # Structural public-area fixtures only; not genuine hardware keys.
        modulus=b'\x81'+bytes(254)+b'\x01'
        ek=tpm2b(EK_TEMPLATE[2:-256]+modulus)
        ak=tpm2b(AK_TEMPLATE[2:-2]+tpm2b(modulus))
        identity=('pilot','repository','epoch');index=0x150001a
        state=PilotState(identity,index,KeyBlobs(ek,ak,tpm2b(b'wrapped-fixture')),os.urandom(32),os.urandom(32),os.urandom(32))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'pilot.dpapi';save(p,state)
            cipher=p.read_bytes()
            self.assertNotIn(state.ak_auth,cipher);self.assertNotIn(state.nv_auth,cipher)
            self.assertEqual(load(p,identity,index),state)
            with self.assertRaises(ValueError):save(p,state)
            with self.assertRaises(OSError):load(p,('other',*identity[1:]),index)
            with self.assertRaises(OSError):load(p,identity,index+1)
            # Verify the provisioner never defines NV if the live EK/AK reload fails.
            from unittest.mock import Mock,patch
            from windows_pilot_state import define_from_state
            from trust_continuity import sha,canonical,ROLES
            leaf=b'fixture-leaf'; state2=PilotState(identity,index,state.blobs,state.ak_auth,state.nv_auth,sha(leaf))
            q=Path(tmp)/'pilot2.dpapi';save(q,state2)
            approval=Mock();validator=Mock()
            cfg={'index':index,'ekSha256':sha(ek).hex(),'akSha256':sha(ak).hex(),'leafSha256':sha(leaf).hex()}
            bundle={r:canonical({'signed':{'_type':r,'version':1}}) for r in ROLES}
            approval.approved.return_value=(cfg,Path(tmp)/'roots.pem',b'',bundle)
            with patch('windows_pilot_state.validate_evidence'),patch('windows_pilot_state.open_application_keys',side_effect=ValueError('live EK changed')),patch('windows_pilot_state.define_application_index') as define:
                with self.assertRaises(ValueError):define_from_state(q,identity,index,Mock(),owner_auth=b'',endorsement_auth=b'',leaf=leaf,approval=approval,validator=validator,approval_confirmed=True)
                define.assert_not_called()
            p.write_bytes(cipher[:-1]+bytes([cipher[-1]^1]))
            with self.assertRaises((ValueError,OSError)):load(p,identity,index)
    def test_native_context(self):
        if sys.platform!='win32':self.skipTest('Windows only')
        try:
            with WindowsTBS() as tbs:
                print('TBS_CONTEXT_OPENED_READONLY',flush=True)
                # GetCapability TPM_PROPERTIES, no mutation.
                raw=tbs.submit(header(0x8001,0x17a,struct.pack('>III',6,0x100,1)))
                self.assertTrue(parse_response(raw,0x8001))
        except OSError as e:
            print('TBS_CONTEXT_UNAVAILABLE: '+str(e),flush=True)
            self.skipTest('TPM or TBS unavailable; no native TPM qualification')

def swtpm_submit(request):
    import socket
    with socket.create_connection(('127.0.0.1',2321),timeout=5) as sock:
        sock.sendall(request)
        def exact(n):
            parts=[]
            while n:
                b=sock.recv(n)
                if not b:raise ValueError('truncated simulator response')
                parts.append(b);n-=len(b)
            return b''.join(parts)
        h=exact(10);size=int.from_bytes(h[2:6],'big')
        if not 10<=size<=4096:raise ValueError('simulator response length')
        return h+exact(size-10)

def swtpm_codec(root,run):
    index=0x150001a;secret=os.urandom(16).hex().encode()
    (root/'codec-auth').write_bytes(secret)
    run('tpm2_nvdefine',hex(index),'-C','o','-g','sha256','-s','32','-a','authread|authwrite|nt=extend','-p','file:'+str(root/'codec-auth'))
    (root/'codec-init').write_bytes(bytes(32))
    run('tpm2_nvextend',hex(index),'-C',hex(index),'-P','file:'+str(root/'codec-auth'),'-i',str(root/'codec-init'))
    def submit(request):
        # Only disposable swtpm listener (never Windows or host TPM).
        with socket.create_connection(('127.0.0.1',2321),timeout=5) as sock:
            sock.sendall(request)
            def exact(n):
                parts=[]
                while n:
                    b=sock.recv(n)
                    if not b:raise ValueError('truncated simulator response')
                    parts.append(b);n-=len(b)
                return b''.join(parts)
            h=exact(10);size=int.from_bytes(h[2:6],'big')
            if not 10<=size<=4096:raise ValueError('simulator response length')
            return h+exact(size-10)
    name=b'\x00\x0b'+sha(struct.pack('>IHIHH',index,0x000b,0x20040044,0,32))
    anchor=NVAnchor(submit,index,name,secret)
    before=anchor.read()
    assert before==sha(bytes(64))
    anchor.extend(bytes(32))
    assert anchor.read()==sha(before+bytes(32))
    wrong=NVAnchor(submit,index,name,b'x'*32)
    try:wrong.extend(bytes(32))
    except ValueError:pass
    else:raise AssertionError('wrong NV credential accepted')
    assert anchor.read()==sha(before+bytes(32))
    print('PASS: native adapter TPM command codec verified against real swtpm',flush=True)
if __name__=='__main__':unittest.main()
