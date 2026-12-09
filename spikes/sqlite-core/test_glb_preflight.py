import json
import struct
import tempfile
import unittest
from glb_preflight import preflight
from local_cas import StorageError

def fixture(doc=None,bin_data=b'\x00'*12):
    if doc is None:
        doc={'asset':{'version':'2.0'},'buffers':[{'byteLength':12}],
             'bufferViews':[{'buffer':0,'byteLength':12}],
             'accessors':[{'bufferView':0,'componentType':5126,'count':1,'type':'VEC3'}]}
    raw=doc if isinstance(doc,bytes) else json.dumps(doc).encode()
    raw+=b' '*(-len(raw)%4)
    chunks=struct.pack('<I4s',len(raw),b'JSON')+raw
    if bin_data:
        chunks+=struct.pack('<I4s',len(bin_data),b'BIN\x00')+bin_data
    return struct.pack('<4sII',b'glTF',2,12+len(chunks))+chunks

class GLBTests(unittest.TestCase):
    def run_raw(self,raw):
        with tempfile.NamedTemporaryFile('w+b') as f:
            f.write(raw);f.flush()
            return preflight(f)
    def reject(self,raw):
        with self.assertRaises(StorageError):
            self.run_raw(raw)
    def document(self):
        return {'asset':{'version':'2.0'},'buffers':[{'byteLength':12}],
                'bufferViews':[{'buffer':0,'byteLength':12}],
                'accessors':[{'bufferView':0,'componentType':5126,'count':1,'type':'VEC3'}]}
    def test_good_is_not_full_validation(self):
        result=self.run_raw(fixture())
        self.assertEqual((result.binary_bytes,result.accessors,result.elements),(12,1,1))
        self.assertEqual(result.status,'PREFLIGHT_ONLY')
        self.assertEqual(result.engine_compatibility,'UNKNOWN')
    def test_header_mutations(self):
        raw=fixture()
        for offset in (0,4,8,12,16):
            changed=bytearray(raw);changed[offset]^=0xff
            with self.subTest(offset=offset):self.reject(changed)
        self.reject(raw[:-1]);self.reject(raw+b'x')
    def test_asset_version(self):
        doc=self.document();doc['asset']['version']='3.0';self.reject(fixture(doc))
    def test_external_and_extension(self):
        for key,value in [('uri','https://invalid.example/a'),('extensions',{}),('extras',{}),('extensionsRequired',['KHR_draco_mesh_compression'])]:
            doc=self.document();doc['buffers'][0][key]=value
            with self.subTest(key=key):self.reject(fixture(doc))
    def test_duplicate_json(self):
        self.reject(fixture(b'{"asset":{"version":"2.0","version":"2.0"}}',b''))
    def test_nonfinite_json(self):
        self.reject(fixture(b'{"asset":{"version":"2.0","x":1e999}}',b''))
    def test_buffer_view_overflow(self):
        doc=self.document();doc['bufferViews'][0]['byteOffset']=4;self.reject(fixture(doc))
    def test_accessor_overflow(self):
        for key,value in [('count',2),('byteOffset',1),('bufferView',1),('count',True),('type',[]),('sparse',{})]:
            doc=self.document();doc['accessors'][0][key]=value
            with self.subTest(key=key):self.reject(fixture(doc))
    def test_stride(self):
        doc=self.document();doc['bufferViews'][0]['byteStride']=4;self.reject(fixture(doc))
    def test_bin_padding(self):
        doc=self.document();doc['buffers'][0]['byteLength']=11
        doc['accessors']=[];doc['bufferViews'][0]['byteLength']=11
        self.reject(fixture(doc,b'\x00'*11+b'x'))
    def test_depth(self):
        doc=self.document();value=0
        for _ in range(34):value=[value]
        doc['asset']['generator']=value;self.reject(fixture(doc))
    def test_unknown_chunk(self):
        raw=bytearray(fixture());raw[-16:-12]=b'JUNK';self.reject(raw)
