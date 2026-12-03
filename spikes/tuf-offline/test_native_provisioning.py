"""Disposable simulator only: exercise actual native create/load/define codecs.
No Windows hierarchy password or physical TPM access.
"""
import os
from trust_continuity import Journal,sha
from nv_attestation import nv_name,parse_nv_attest,verify_signature
from native_enrollment import NativeEvidence
from native_provisioning import create_application_keys,open_application_keys,define_application_index,KeyBlobs
from ek_certificate import rsa_public

def exercise(root,submit,run,ek,leaf,ca,bundle,clock,check,reject):
    ak_auth=os.urandom(32);nv_auth=os.urandom(32);index=0x150001c
    kwargs=dict(endorsement_auth=b'',ak_auth=ak_auth,leaf=leaf,intermediates=b'',approved_roots=ca,approved_roots_sha256=sha(ca.read_bytes()))
    reject(lambda:create_application_keys(submit,**{**kwargs,'approved_roots_sha256':bytes(32)}))
    blobs=create_application_keys(submit,**kwargs)
    check('native CreatePrimary reproduces certified EK and Create/Load generates restricted application AK',blobs.ek_public==ek and len(blobs.ak_private)>2)
    name=nv_name(index,0x20040044)
    args=dict(expected_name=name,owner_auth=b'',nv_auth=nv_auth,approval_confirmed=True)
    reject(lambda:define_application_index(submit,index,**{**args,'approval_confirmed':False}))
    anchor=define_application_index(submit,index,**args)
    reject(lambda:define_application_index(submit,index,**args))
    check('native NV_DefineSpace creates only approved free application index and refuses duplicate',anchor.read()==bytes(32))
    j=Journal(root/'native-provision-journal.sqlite',anchor,'native-pilot','fixture-repo','fixture-epoch')
    j.bootstrap(bundle,clock)
    nonce=os.urandom(32)
    # All handles from the creation step were flushed. Reopen the wrapped AK and certify.
    with open_application_keys(submit,blobs,endorsement_auth=b'') as (ek_handle,ak_handle):
        evidence=NativeEvidence(submit,ek_handle,ak_handle,anchor,sha(blobs.ek_public),sha(blobs.ak_public),ak_auth)
        raw,sig=evidence.certify(nonce)
        _,pem,_=rsa_public(blobs.ak_public,'ak')
        verify_signature(pem,raw,sig)
        check('wrapped application AK reloaded without persistent handle and certifies first real NV state',parse_nv_attest(raw)['digest']==j.observe())
