"""Offline lab handoff: reuse pinned meshopt provisioner; optional pinned public corpus."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import urllib.request
from run_meshopt_lab import provision, git_blob, FILES, PIN
import shutil

REF='e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea'
MODELS={'Avocado':(8110040,'dd79cb8043a835f8589bf9f8e55c9a2c672360b5'),
        'WaterBottle':(8966700,'27894ec0ce010ba689e04e4801520ebb5ccc849f')}
CAP=16*1024*1024

def require(ok):
    if not ok: raise ValueError('unsupported or inconsistent laboratory geometry')

def geometry(raw):
    require(20<=len(raw)<=CAP and struct.unpack_from('<4sII',raw)==(b'glTF',2,len(raw)))
    n,kind=struct.unpack_from('<I4s',raw,12)
    require(kind==b'JSON' and 0<n<=1024*1024 and 28+n<=len(raw))
    doc=json.loads(raw[20:20+n]); size,kind=struct.unpack_from('<I4s',raw,20+n)
    require(kind==b'BIN\0' and 28+n+size==len(raw))
    data=memoryview(raw)[28+n:]; buffers=doc['buffers']
    require(len(buffers)==1 and 'uri' not in buffers[0] and 0<buffers[0]['byteLength']<=size)
    def accessor(index,position):
        a=doc['accessors'][index]; view=doc['bufferViews'][a['bufferView']]
        require('sparse' not in a and not a.get('normalized',False) and not view.get('extensions') and view['buffer']==0)
        component=a['componentType']; count=a['count']
        require(type(count) is int and 0<count<=CAP//4)
        require((component==5126 and a['type']=='VEC3') if position else (component in (5121,5123,5125) and a['type']=='SCALAR'))
        width=12 if position else {5121:1,5123:2,5125:4}[component]
        start=view.get('byteOffset',0); length=view['byteLength']; relative=a.get('byteOffset',0); stride=view.get('byteStride',width)
        require(all(type(x) is int for x in (start,length,relative,stride)) and 0<=start and 0<=relative and width<=stride<=252 and start+length<=buffers[0]['byteLength'] and relative+(count-1)*stride+width<=length and count*(12 if position else 4)<=CAP)
        out=bytearray()
        for k in range(count):
            b=data[start+relative+k*stride:start+relative+k*stride+width]
            out.extend(b if position else int.from_bytes(b,'little').to_bytes(4,'little'))
        return bytes(out)
    for mi,mesh in enumerate(doc['meshes']):
        for pi,p in enumerate(mesh['primitives']):
            if p.get('mode',4)!=4 or 'indices' not in p or 'POSITION' not in p['attributes'] or p.get('extensions'): continue
            v=accessor(p['attributes']['POSITION'],True); i=accessor(p['indices'],False)
            require(len(v)+len(i)<=CAP and len(i)%12==0 and len(v)>=36 and len(i)>=12)
            require(all(x[0]<len(v)//12 for x in struct.iter_unpack('<I',i)))
            yield mi,pi,v,i

def public_assets(root):
    for name,(size,digest) in MODELS.items():
        url=f'https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/{REF}/Models/{name}/glTF-Binary/{name}.glb'
        with urllib.request.urlopen(url,timeout=45) as f:
            require(f.geturl()==url); raw=f.read(size+1)
        require(len(raw)==size and git_blob(raw)==digest)
        count=0
        for mi,pi,v,i in geometry(raw):
            count+=1; p=root/f'{name}-{mi}-{pi}.json'
            p.write_text(json.dumps(dict(model=name,mesh=mi,primitive=pi,upstream=REF,glb_blob=digest,glb_sha256=hashlib.sha256(raw).hexdigest(),vertex_sha256=hashlib.sha256(v).hexdigest(),index_sha256=hashlib.sha256(i).hexdigest())),encoding='utf-8')
            Path(str(p)+'.v').write_bytes(v);Path(str(p)+'.i').write_bytes(i)
        require(count>0)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--output',type=Path,required=True);p.add_argument('--baseline',action='store_true');p.add_argument('--public-assets',action='store_true');p.add_argument('--upstream-dir',type=Path);a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    node=shutil.which('node');require(node is not None)
    lab=Path(__file__).with_name('adaptive_lab.cjs').resolve()
    with tempfile.TemporaryDirectory(prefix='vl-adaptive-') as tmp:
        root=Path(tmp); corpus=root/'corpus';corpus.mkdir()
        if a.public_assets: public_assets(corpus)
        if not a.baseline: provision(root,a.upstream_dir)
        import subprocess
        result=subprocess.run([node,str(lab),'--baseline' if a.baseline else str(root),str(corpus)],capture_output=True,check=True,timeout=180)
        require(len(result.stdout)<=4*1024*1024); report=json.loads(result.stdout)
        report.update(upstream=PIN if not a.baseline else None,harness_blob=git_blob(lab.read_bytes()),source_sha256={} if a.baseline else {n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in FILES})
        with a.output.open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,sort_keys=True);f.write('\n')
    print(report['codec_status']+': '+str(a.output))

if __name__=='__main__': main()
