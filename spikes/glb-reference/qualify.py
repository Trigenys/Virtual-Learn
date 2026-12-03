"""Reference validation + independent geometry oracle for a synthetic metre triangle.

Not an E5 or scientific acceptance test. The reference dependency is lab-only.
"""
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'sqlite-core'))
from glb_preflight import preflight
from local_cas import StorageError

def model(vertices=((0.,0.,0.),(1.,0.,0.),(0.,1.,0.)), indices=(0,1,2), change=None):
    raw=struct.pack('<9f3H',*(x for v in vertices for x in v),*indices)
    doc={'asset':{'version':'2.0'},'scene':0,'scenes':[{'nodes':[0]}],
         'nodes':[{'mesh':0}],'meshes':[{'primitives':[{'attributes':{'POSITION':0},'indices':1}]}],
         'buffers':[{'byteLength':len(raw)}],
         'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':36,'target':34962},
                        {'buffer':0,'byteOffset':36,'byteLength':6,'target':34963}],
         'accessors':[{'bufferView':0,'componentType':5126,'count':3,'type':'VEC3',
                       'min':[0,0,0],'max':[1,1,0]},
                      {'bufferView':1,'componentType':5123,'count':3,'type':'SCALAR'}]}
    if change:change(doc)
    j=json.dumps(doc,separators=(',',':'),allow_nan=False).encode()
    j+=b' '*(-len(j)%4)
    raw+=b'\0'*(-len(raw)%4)
    body=struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(raw),b'BIN\0')+raw
    return struct.pack('<4sII',b'glTF',2,12+len(body))+body

def preliminary(raw):
    with tempfile.NamedTemporaryFile('w+b') as f:
        f.write(raw);f.flush()
        return preflight(f)

def reference(raw):
    p=subprocess.run(['node','--max-old-space-size=128',str(HERE/'validate.cjs')],
        input=raw,capture_output=True,timeout=20,check=True)
    if len(p.stdout)>65536:raise AssertionError('reference report too large')
    return json.loads(p.stdout)

def geometry(raw):
    """Independent oracle for this exact synthetic fixture, not arbitrary models."""
    jsize=struct.unpack_from('<I',raw,12)[0]
    points=struct.unpack_from('<9f',raw,28+jsize)
    a,b,c=(points[i:i+3] for i in (0,3,6))
    u=tuple(y-x for x,y in zip(a,b));v=tuple(y-x for x,y in zip(a,c))
    cross=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
    area=math.sqrt(sum(x*x for x in cross))/2
    return math.isclose(math.dist(a,b),1,abs_tol=1e-6) and math.isclose(math.dist(a,c),1,abs_tol=1e-6) and math.isclose(area,0.5,abs_tol=1e-6)

def main():
    good=model()
    assert preliminary(good).status=='PREFLIGHT_ONLY'
    valid=reference(good);assert valid['errors']==0,valid
    assert geometry(good)
    # A perfectly legal but rescaled asset must fail the independent scientific fixture oracle.
    scaled=model(vertices=((0.,0.,0.),(2.,0.,0.),(0.,2.,0.)),
                 change=lambda d:d['accessors'][0].update(max=[2,2,0]))
    preliminary(scaled);q=reference(scaled);assert q['errors']==0,q
    assert not geometry(scaled)
    invalid=[('out-of-range-index',model(indices=(0,1,3))),
             ('node-cycle',model(change=lambda d:d['nodes'][0].update(children=[0]))),
             ('wrong-position-bounds',model(change=lambda d:d['accessors'][0].update(max=[2,2,0])))]
    results=[]
    for name,raw in invalid:
        preliminary(raw) # deliberately beyond cheap structural preflight
        report=reference(raw)
        assert report['errors']>0,(name,report)
        results.append({'case':name,'reference':report})
    report={'scope':'synthetic GLB laboratory only','validator':valid['version'],
            'valid_triangle':valid,'legal_scaled_triangle_rejected_by_geometry_oracle':True,
            'invalid_cases':results,'engine_compatibility':'UNKNOWN','target_hardware':'NOT_EXECUTED',
            'E5_scientific_validation':'NOT_EXECUTED'}
    Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))
if __name__=='__main__':main()
