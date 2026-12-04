import json
import struct
import unittest
from run_adaptive_lab import geometry


def model(index=2):
    raw=struct.pack('<9f3H',0,0,0,1,0,0,0,1,0,0,1,index)
    doc=dict(buffers=[dict(byteLength=len(raw))],bufferViews=[dict(buffer=0,byteLength=36),dict(buffer=0,byteOffset=36,byteLength=6)],accessors=[dict(bufferView=0,componentType=5126,count=3,type='VEC3'),dict(bufferView=1,componentType=5123,count=3,type='SCALAR')],meshes=[dict(primitives=[dict(attributes=dict(POSITION=0),indices=1)])])
    j=json.dumps(doc).encode();j+=b' '*(-len(j)%4);raw+=b'\0'*(-len(raw)%4)
    body=struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(raw),b'BIN\0')+raw
    return struct.pack('<4sII',b'glTF',2,12+len(body))+body

class ExtractTests(unittest.TestCase):
    def test_extract(self):
        mi,pi,v,i=next(geometry(model()));self.assertEqual((mi,pi,len(v)),(0,0,36));self.assertEqual(struct.unpack('<3I',i),(0,1,2))
    def test_index_bounds(self):
        with self.assertRaises(ValueError): list(geometry(model(3)))
    def test_truncated(self):
        with self.assertRaises(ValueError): list(geometry(model()[:-1]))

if __name__=='__main__': unittest.main()
