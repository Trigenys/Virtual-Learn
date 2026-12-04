"""Offline fixture metrics: linear normal vectors and box-filtered tick contrast."""
import math
from statistics import median


def vector(rgb):
    if len(rgb)!=3 or any(type(c) is not int or not 0<=c<=255 for c in rgb):
        raise ValueError('RGB8 normal required')
    v=tuple(2*c/255-1 for c in rgb)
    length=math.hypot(*v)
    if length<0.01:
        raise ValueError('near-zero normal')
    return tuple(c/length for c in v)


def angle(a,b):
    dot=sum(x*y for x,y in zip(a,b))
    cross=(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
    return math.degrees(math.atan2(math.hypot(*cross),dot))


def compare_normals(reference,decoded,*,limit_deg):
    if (type(reference) is not bytes or type(decoded) is not bytes or
            len(reference)!=len(decoded) or not 3<=len(reference)<=3*4096*4096 or len(reference)%3 or
            type(limit_deg) not in (int,float) or not math.isfinite(limit_deg) or not 0<=limit_deg<=180):
        raise ValueError('normal fixture bounds')
    errors=sorted(angle(vector(reference[i:i+3]),vector(decoded[i:i+3])) for i in range(0,len(reference),3))
    exceeded=sum(e>limit_deg for e in errors)
    return dict(pixels=len(errors),median_deg=median(errors),p95_deg=errors[math.ceil(.95*len(errors))-1],
                max_deg=errors[-1],pixels_over_limit=exceeded,accepted=exceeded==0)


def mean_normal(rgb_pixels):
    if not 1<=len(rgb_pixels)<=65536: raise ValueError('normal footprint bounds')
    normals=[vector(p) for p in rgb_pixels]
    mean=tuple(sum(n[c] for n in normals)/len(normals) for c in range(3))
    length=math.hypot(*mean)
    return dict(resultant_length=length,direction=tuple(c/length for c in mean) if length>=0.01 else None)


def srgb_linear(c):
    if type(c) is not int or not 0<=c<=255: raise ValueError('sRGB8 required')
    x=c/255
    return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4


def tick_mip(row,marks,gaps,scale,*,min_contrast):
    """One-dimensional aligned linear box filter, not an actual GPU sampler."""
    if (type(row) is not bytes or not 1<=len(row)<=4096 or type(scale) is not int or
            scale<1 or scale&(scale-1) or len(row)%scale or not marks or len(marks)!=len(gaps) or
            type(min_contrast) not in (int,float) or not math.isfinite(min_contrast) or not 0<=min_contrast<=1):
        raise ValueError('mipmap fixture bounds')
    if any(type(x) is not int or not 0<=x<len(row) for x in (*marks,*gaps)): raise ValueError('invalid probe')
    mip=[sum(srgb_linear(c) for c in row[i:i+scale])/scale for i in range(0,len(row),scale)]
    pairs=[(m//scale,g//scale) for m,g in zip(marks,gaps)]
    contrasts=[max(0,(mip[g]-mip[m])/mip[g]) if mip[g]>0 else 0 for m,g in pairs]
    retained=sum(m!=g and c>=min_contrast for (m,g),c in zip(pairs,contrasts))
    return dict(scale=scale,texels=len(mip),retained=retained,expected=len(pairs),
                min_contrast=min(contrasts),accepted=retained==len(pairs))
