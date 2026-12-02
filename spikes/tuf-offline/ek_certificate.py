"""Narrow RSA2048 EK/AK evidence validation. Trust roots supplied by approved provisioner,
never by a device. Fixture CA does not establish genuine manufacturer provenance.
No AIA fetching, implicit OS trust, EK certificate revocation policy or general TPM parser.
"""
import base64
import hmac
import struct
import tempfile
from pathlib import Path
from secure_enrollment import command
from trust_continuity import require,sha

def der(tag,data):
    n=len(data)
    length=bytes([n]) if n<128 else bytes([0x80+len(n.to_bytes((n.bit_length()+7)//8,'big'))])+n.to_bytes((n.bit_length()+7)//8,'big')
    return bytes([tag])+length+data
def integer(n):
    raw=n.to_bytes(max(1,(n.bit_length()+7)//8),'big')
    return der(2,(b'\x00' if raw[0]&128 else b'')+raw)

def rsa_public(blob,kind):
    require(type(blob) is bytes and 2<len(blob)<=4096 and int.from_bytes(blob[:2],'big')==len(blob)-2,'TPM2B_PUBLIC bounds')
    area=blob[2:];pos=0
    def take(n):
        nonlocal pos
        require(pos+n<=len(area),'truncated TPM public')
        r=area[pos:pos+n];pos+=n;return r
    def uint(n=2):return int.from_bytes(take(n),'big')
    def sized(limit):
        n=uint();require(n<=limit,'TPM2B size');return take(n)
    require(uint()==1 and uint()==0x000b,'RSA SHA256 template required')
    attrs=uint(4);policy=sized(64)
    require(attrs&0x10032==0x10032,'restricted fixed TPM key required')
    if kind=='ek':
        require(attrs&0x60000==0x20000 and uint()==6 and uint()==128 and uint()==0x0043 and uint()==0x0010,'RSA EK template')
    else:
        require(kind=='ak' and attrs&0x60000==0x40000 and uint()==0x0010 and uint()==0x0014 and uint()==0x000b,'RSA AK template')
    require(uint()==2048,'RSA size')
    exp=uint(4);require(exp in (0,65537),'RSA exponent')
    modulus=sized(256);require(len(modulus)==256 and modulus[0]&128 and modulus[-1]&1 and pos==len(area),'RSA public modulus')
    rsa=der(0x30,integer(int.from_bytes(modulus,'big'))+integer(65537))
    spki=der(0x30,bytes.fromhex('300d06092a864886f70d0101010500')+der(3,b'\x00'+rsa))
    pem=b'-----BEGIN PUBLIC KEY-----\n'+base64.b64encode(spki)+b'\n-----END PUBLIC KEY-----\n'
    name=b'\x00\x0b'+sha(area)
    return spki,pem,name

def validate_certificate(leaf,intermediates,roots,ek_spki):
    require(type(leaf) is bytes and 0<len(leaf)<=16384 and leaf.count(b'-----BEGIN CERTIFICATE-----')==1,'EK leaf bounds')
    require(type(intermediates) is bytes and len(intermediates)<=65536 and isinstance(roots,Path) and roots.is_file(),'approved certificate store required')
    with tempfile.TemporaryDirectory(prefix='vl-ek-cert-') as tmp:
        d=Path(tmp);(d/'leaf.pem').write_bytes(leaf)
        args=['openssl','verify','-no-CAfile','-no-CApath','-no-CAstore','-trusted',str(roots),'-x509_strict','-purpose','any']
        if intermediates:
            (d/'intermediates.pem').write_bytes(intermediates);args+=['-untrusted',str(d/'intermediates.pem')]
        command(*args,str(d/'leaf.pem'))
        pem=command('openssl','x509','-in',str(d/'leaf.pem'),'-pubkey','-noout')
        (d/'ek.pem').write_bytes(pem)
        cert_spki=command('openssl','pkey','-pubin','-in',str(d/'ek.pem'),'-outform','DER')
        require(hmac.compare_digest(cert_spki,ek_spki),'certificate does not bind EK public key')
        # Deliberately narrow local profile: EKU OID, non-CA and RSA encipherment.
        ext=command('openssl','x509','-in',str(d/'leaf.pem'),'-noout','-ext','basicConstraints,keyUsage,extendedKeyUsage').decode('ascii')
        require('CA:FALSE' in ext and 'Key Encipherment' in ext and ('2.23.133.8.1' in ext or 'TCG EK Certificate' in ext or 'Endorsement Key Certificate' in ext),'EK certificate local profile')
    return True

def validate_evidence(ek_public,ak_public,leaf,intermediates,roots):
    spki,_,ek_name=rsa_public(ek_public,'ek')
    _,ak_pem,ak_name=rsa_public(ak_public,'ak')
    validate_certificate(leaf,intermediates,roots,spki)
    ek_qname=b'\x00\x0b'+sha(bytes.fromhex('4000000b')+ek_name)
    ak_qname=b'\x00\x0b'+sha(ek_qname+ak_name)
    return ak_name,ak_pem,ak_qname
