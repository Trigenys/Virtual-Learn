"""Offline RGBA8 fixture oracle. No image decoder or production policy."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Region:
    name: str
    x: int
    y: int
    w: int
    h: int
    max_error: int


def compare(width, height, reference, decoded, regions, *, exact_alpha):
    if (type(width) is not int or type(height) is not int or
            not 1 <= width <= 4096 or not 1 <= height <= 4096 or
            type(reference) is not bytes or type(decoded) is not bytes or
            len(reference) != len(decoded) or len(reference) != width*height*4 or
            type(exact_alpha) is not bool):
        raise ValueError('RGBA8 bounds')
    if not 1 <= len(regions) <= 64:
        raise ValueError('explicit critical regions required')
    seen=set(); results=[]
    for r in regions:
        if (type(r) is not Region or type(r.name) is not str or not r.name or r.name in seen or
                any(type(v) is not int for v in (r.x,r.y,r.w,r.h,r.max_error)) or
                not (0 <= r.x < width and 0 <= r.y < height and 1 <= r.w <= width-r.x and
                     1 <= r.h <= height-r.y and 0 <= r.max_error <= 255)):
            raise ValueError('invalid critical region')
        seen.add(r.name)
        peak=0; changed=0
        for y in range(r.y,r.y+r.h):
            for x in range(r.x,r.x+r.w):
                k=4*(y*width+x)
                error=max(abs(reference[k+c]-decoded[k+c]) for c in range(3))
                peak=max(peak,error); changed+=error>r.max_error
        results.append(dict(name=r.name,max_rgb_error=peak,pixels_over_limit=changed,accepted=changed==0))
    alpha_changes=sum(a!=b for a,b in zip(reference[3::4],decoded[3::4]))
    mse=sum((a-b)**2 for i,(a,b) in enumerate(zip(reference,decoded)) if i%4!=3)/(width*height*3)
    return dict(rgb_psnr_db=None if mse==0 else 10*math.log10(255**2/mse),
                rgb_exact=mse==0,alpha_changes=alpha_changes,regions=results,
                accepted=all(r['accepted'] for r in results) and (not exact_alpha or not alpha_changes))
