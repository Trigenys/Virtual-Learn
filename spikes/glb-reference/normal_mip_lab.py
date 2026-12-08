"""Generated normal map roundtrips and deterministic mip probes; Pillow lab only."""
import io
import json
from PIL import Image, __version__, features
from normal_mip_oracle import compare_normals, mean_normal, tick_mip


def report():
    # Alternating 4-pixel opposing tangent normals, with a second orthogonal band.
    raw=bytes(c for y in range(64) for x in range(64) for c in
              ((230 if x//4%2==0 else 25,128,204) if y<32 else (128,230 if x//4%2==0 else 25,204)))
    image=Image.frombytes('RGB',(64,64),raw)
    rows=[]
    for fmt,params in [('PNG',{}),('WEBP',{'lossless':True}),('WEBP',{'quality':90}),('WEBP',{'quality':60}),('JPEG',{'quality':95,'subsampling':0}),('JPEG',{'quality':75})]:
        f=io.BytesIO(); image.save(f,format=fmt,**params); data=f.getvalue()
        with Image.open(io.BytesIO(data)) as decoded:
            assert decoded.size==(64,64)
            out=decoded.convert('RGB').tobytes()
        rows.append(dict(format=fmt,params=params,bytes=len(data),**compare_normals(raw,out,limit_deg=3)))
    row=bytes(8 if x%8==0 else 200 for x in range(64))
    marks=list(range(0,64,8)); gaps=[x+4 for x in marks]
    return dict(schema='vl-st08-normal-mip/1',scope='synthetic offline; not GPU or KTX2',pillow=__version__,
                libwebp=features.version('webp'),jpeg=features.version('jpg'),normal_limit_deg=3,
                normal_roundtrips=rows,mean_normal=mean_normal([(230,128,204),(25,128,204)]),
                tick_min_contrast=.3,mips=[tick_mip(row,marks,gaps,s,min_contrast=.3) for s in (1,2,4,8,16,32,64)])

if __name__=='__main__': print(json.dumps(report(),indent=2,sort_keys=True))
