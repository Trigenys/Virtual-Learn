"""ST-08 offline laboratory; only generated trusted textures."""
import argparse, hashlib, io, json, re, shutil, subprocess, tempfile, time
from pathlib import Path
from PIL import Image, __version__ as pillow_version
from texture_lab import fixture
from texture_oracle import compare
from normal_mip_oracle import compare_normals, srgb_linear

MODES = {'png': None, 'webp': None, 'rgba8': [], 'etc1s': ['--encode','basis-lz'], 'uastc': ['--encode','uastc'], 'uastc-zstd': ['--encode','uastc','--zstd','9']}
def sha(b): return hashlib.sha256(b).hexdigest()
def cmd(args):
    p=subprocess.run([str(x) for x in args],capture_output=True,timeout=90,check=True)
    return (p.stdout+p.stderr).decode(errors='replace')
def fixtures():
    for alpha in (False,True):
        image,regions=fixture(alpha)
        yield ('alpha' if alpha else 'opaque',image,regions,'srgb')
    raw=bytes(c for y in range(64) for x in range(64) for c in ((230 if x//4%2==0 else 25,128,204) if y<32 else (128,230 if x//4%2==0 else 25,204)))
    yield 'normal',Image.frombytes('RGB',(64,64),raw).convert('RGBA'),None,'linear'
def metrics(image,out,regions):
    if image.size!=out.size: raise ValueError('decoded dimensions')
    if regions is None:
        return compare_normals(image.convert('RGB').tobytes(),out.convert('RGB').tobytes(),limit_deg=3)
    return compare(*image.size,image.tobytes(),out.tobytes(),regions,exact_alpha=True)
def ticks(image,level):
    rgb=image.convert('RGB'); n=rgb.width; values=[srgb_linear(rgb.getpixel((x,rgb.height//2))[0]) for x in range(n)]
    contrasts=[]
    for x in range(0,64,8):
        a,b=x>>level,(x+4)>>level
        v=values[b]; contrasts.append(max(0,(v-values[a])/v) if a!=b and v else 0)
    return {'level':level,'retained':sum(v>=.3 for v in contrasts),'expected':8,'min_contrast':min(contrasts)}
def baseline(image,mode):
    f=io.BytesIO(); t=time.perf_counter_ns(); image.save(f,format='PNG' if mode=='png' else 'WEBP',**({} if mode=='png' else {'lossless':True,'exact':True})); data=f.getvalue(); enc=time.perf_counter_ns()-t
    t=time.perf_counter_ns()
    with Image.open(io.BytesIO(data)) as decoded: out=decoded.convert('RGBA')
    return data,out,enc,time.perf_counter_ns()-t
def ktx_roundtrip(ktx,root,image,tf,mode,mips=False):
    source=root/'input.png'; target=root/'out.ktx2'; image.save(source)
    fmt='R8G8B8A8_SRGB' if tf=='srgb' else 'R8G8B8A8_UNORM'
    args=[ktx,'create','--format',fmt,'--assign-tf',tf,'--assign-primaries','bt709']+MODES[mode]
    if mips: args+=['--generate-mipmap']
    t=time.perf_counter_ns();cmd(args+[source,target]);enc=time.perf_counter_ns()-t
    cmd([ktx,'validate',target]); data=target.read_bytes()
    if len(data)>16*1024*1024: raise ValueError('unexpected output size')
    levels=[]; dec=0
    for level in range(4 if mips else 1):
        output=root/f'level-{level}.png'; args=[ktx,'extract','--level',str(level)]
        if mode!='rgba8': args+=['--transcode','rgba8']
        t=time.perf_counter_ns();cmd(args+[target,output])
        with Image.open(output) as decoded: out=decoded.convert('RGBA')
        dec+=time.perf_counter_ns()-t;levels.append(out)
    return data,levels,enc,dec

def run(ktx=None):
    cases=[]
    for name,image,regions,tf in fixtures():
        rows=[]
        for mode in MODES:
            if ktx is None and MODES[mode] is not None: continue
            samples=[]
            try:
                for _ in range(3):
                    if MODES[mode] is None: data,out,enc,dec=baseline(image,mode)
                    else:
                        with tempfile.TemporaryDirectory() as tmp:
                            data,levels,enc,dec=ktx_roundtrip(ktx,Path(tmp),image,tf,mode);out=levels[0]
                    samples.append(dict(bytes=len(data),sha256=sha(data),decoded_sha256=sha(out.tobytes()),encode_ns=enc,decode_ns=dec,fidelity=metrics(image,out,regions)))
                rows.append(dict(mode=mode,status='EXECUTED',samples=samples))
            except (ValueError,OSError,subprocess.SubprocessError) as e:
                rows.append(dict(mode=mode,status='FAILED',error=str(e),stderr=str(getattr(e,'stderr',b''))[:2000],samples=samples))
        cases.append(dict(name=name,tf=tf,size=image.size,reference_sha256=sha(image.tobytes()),rows=rows))
    mips=[]
    if ktx:
        image=Image.new('RGBA',(64,64));image.putdata([(8,8,8,255) if x%8==0 else (200,200,200,255) for y in range(64) for x in range(64)])
        for mode in ['rgba8','etc1s','uastc','uastc-zstd']:
            try:
                with tempfile.TemporaryDirectory() as tmp: data,levels,enc,dec=ktx_roundtrip(ktx,Path(tmp),image,'srgb',mode,True)
                mips.append(dict(mode=mode,status='EXECUTED',bytes=len(data),encode_ns=enc,extract_four_levels_ns=dec,levels=[ticks(im,i) for i,im in enumerate(levels)]))
            except (ValueError,OSError,subprocess.SubprocessError) as e: mips.append(dict(mode=mode,status='FAILED',error=str(e),stderr=str(getattr(e,'stderr',b''))[:2000]))
    ok=all(r['status']=='EXECUTED' for c in cases for r in c['rows']) and all(r['status']=='EXECUTED' for r in mips)
    return dict(schema='vl-st08-ktx/1',status=('BASELINE_ONLY' if ok else 'PARTIAL') if not ktx else ('EXECUTED' if ok else 'PARTIAL'),pillow=pillow_version,cases=cases,mips=mips)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ktx');p.add_argument('--baseline',action='store_true');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    ktx=None; version=None
    if not a.baseline:
        ktx=shutil.which(a.ktx or 'ktx')
        if not ktx: p.error('Install official KTX-Software 4.4.2 or specify --ktx path')
        version=cmd([ktx,'--version']).strip()
        if not re.search(r'(?<![\d.])4\.4\.2(?![\d.])',version): p.error('KTX 4.4.2 required: '+version)
    report=run(ktx);report.update(ktx_version=version,ktx_exe_sha256=sha(Path(ktx).read_bytes()) if ktx else None,harness_sha256=sha(Path(__file__).read_bytes()))
    with a.output.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2,allow_nan=False);f.write('\n')
    print(report['status']+': '+str(a.output))
if __name__=='__main__':main()
