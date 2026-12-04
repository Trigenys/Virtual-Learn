"""Local-only Pillow laboratory; generated fixture, not KTX2 or GPU proof."""
import io
import json
from PIL import Image, ImageDraw, __version__, features
from texture_oracle import Region, compare


def fixture(alpha=False):
    img=Image.new('RGBA',(256,256),(200,200,200,255)); d=ImageDraw.Draw(img)
    # Low contrast decorative area, thin tick marks and discrete indicator colors.
    for y in range(128,256):
        d.line((0,y,255,y),fill=(160+y%32,170+y%32,180+y%32,255))
    for x in range(16,241,8):
        d.line((x,24,x,48 if x%32==16 else 36),fill=(8,8,8,255),width=1)
    d.rectangle((20,64,43,87),fill=(240,16,16,255))
    d.rectangle((44,64,67,87),fill=(16,240,16,255))
    if alpha:
        d.rectangle((100,64,123,87),fill=(200,200,200,0))
    return img,[Region('graduations',16,24,225,25,4),Region('indicators',20,64,48,24,4)]


def report():
    cases=[]
    for alpha in (False,True):
        img,regions=fixture(alpha)
        formats=[('PNG',{}),('WEBP',{'lossless':True,'exact':True}),('WEBP',{'quality':90}),('WEBP',{'quality':60})]
        if not alpha: formats.extend([('JPEG',{'quality':95,'subsampling':0}),('JPEG',{'quality':75})])
        for fmt,params in formats:
            stream=io.BytesIO(); source=img.convert('RGB') if fmt=='JPEG' else img
            source.save(stream,format=fmt,**params); data=stream.getvalue()
            with Image.open(io.BytesIO(data)) as decoded:
                assert decoded.size==img.size
                out=decoded.convert('RGBA').tobytes()
            r=compare(*img.size,img.tobytes(),out,regions,exact_alpha=True)
            cases.append(dict(alpha_fixture=alpha,format=fmt,parameters=params,bytes=len(data),**r))
    return dict(schema='vl-st08-texture-lab/1',scope='synthetic local RGBA8, not KTX2',pillow=__version__,webp=features.version('webp'),jpeg=features.version('jpg'),cases=cases)


if __name__=='__main__': print(json.dumps(report(),indent=2,sort_keys=True))
