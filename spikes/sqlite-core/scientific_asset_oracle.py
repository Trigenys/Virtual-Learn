"""Offline synthetic scientific geometry oracle; no GLB decoder or runtime gate."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import math
import struct
import zlib


@dataclass(frozen=True)
class Tolerance:
    position_m: float
    distance_m: float
    relative_area: float

    def __post_init__(self):
        if any(type(x) not in (int, float) or not math.isfinite(x) or x < 0
               for x in vars(self).values()):
            raise ValueError('invalid tolerance')


def area_vector(a, b, c):
    u = tuple(y-x for x,y in zip(a,b))
    v = tuple(y-x for x,y in zip(a,c))
    return (u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])


def mesh(vertices, faces):
    if not 3 <= len(vertices) <= 100000 or not 1 <= len(faces) <= 200000:
        raise ValueError('fixture size')
    if any(len(p)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e6 for x in p) for p in vertices):
        raise ValueError('invalid position')
    for face in faces:
        if len(face)!=3 or any(type(i) is not int or not 0<=i<len(vertices) for i in face) or len(set(face))!=3:
            raise ValueError('invalid triangle')


def oriented(face):
    a,b,c=face
    return min((a,b,c),(b,c,a),(c,a,b))


def compare(source, faces, decoded, decoded_faces, mapping, edges, tolerance):
    """mapping[decoded index] = source index, independently supplied offline.

    Compare identical oriented topology, pointwise displacement, critical
    distances, each triangle's relative area and normal orientation.
    No inferred nearest-neighbor correspondence or tolerance defaults.
    """
    mesh(source,faces); mesh(decoded,decoded_faces)
    if type(tolerance) is not Tolerance or len(mapping)!=len(decoded) or len(decoded)!=len(source) or any(type(i) is not int for i in mapping) or set(mapping)!=set(range(len(source))):
        raise ValueError('bijection required')
    aligned=[None]*len(source)
    for index,original in enumerate(mapping): aligned[original]=decoded[index]
    actual=Counter(oriented(tuple(mapping[i] for i in f)) for f in decoded_faces)
    topology=actual==Counter(oriented(f) for f in faces)
    displacement=max(math.dist(a,b) for a,b in zip(source,aligned))
    distance_error=0.0
    for a,b in edges:
        if type(a) is not int or type(b) is not int or not 0<=a<len(source) or not 0<=b<len(source) or a==b:
            raise ValueError('invalid critical edge')
        distance_error=max(distance_error,abs(math.dist(source[a],source[b])-math.dist(aligned[a],aligned[b])))
    area_error=0.0; orientation=True; collapsed=0
    for a,b,c in faces:
        ref=area_vector(source[a],source[b],source[c]); out=area_vector(aligned[a],aligned[b],aligned[c])
        length=math.hypot(*ref); decoded_length=math.hypot(*out)
        if length==0: raise ValueError('degenerate reference')
        if decoded_length==0: collapsed+=1
        orientation &= sum(x*y for x,y in zip(ref,out))>0
        area_error=max(area_error,abs(decoded_length-length)/length)
    return dict(topology=topology,max_position_m=displacement,max_distance_error_m=distance_error,
                max_relative_area_error=area_error,orientation=orientation,collapsed_triangles=collapsed,
                accepted=topology and orientation and not collapsed and displacement<=tolerance.position_m
                and distance_error<=tolerance.distance_m and area_error<=tolerance.relative_area)


def fixture():
    # Metre-scale object with a 0.1 mm clearance: not an approved E5 model.
    points=((0.,0.,0.),(1.,0.,0.),(0.,1.,0.),(.50001,.5,0.),(.50011,.5,0.),(.50001,.5001,0.))
    return points,((0,1,2),(3,4,5)),((0,1),(3,4),(3,5))


def quantize(points,bits):
    if type(bits) is not int or not 2<=bits<=24: raise ValueError('invalid bits')
    mesh(points,((0,1,2),))
    lo=tuple(min(p[i] for p in points) for i in range(3))
    extent=max(max(p[i] for p in points)-lo[i] for i in range(3))
    if extent==0: raise ValueError('empty extent')
    levels=(1<<bits)-1
    return tuple(tuple(lo[i]+round((p[i]-lo[i])*levels/extent)*extent/levels for i in range(3)) for p in points)


def lossless(raw):
    compressed=zlib.compress(raw,9)
    # The input is a locally produced, trusted fixture; not a decoder for imports.
    decoded=zlib.decompress(compressed)
    return dict(source_bytes=len(raw),compressed_bytes=len(compressed),exact=decoded==raw,
                sha256=hashlib.sha256(raw).hexdigest())


def report():
    points,faces,edges=fixture(); tol=Tolerance(5e-6,5e-6,.05)
    rows=[dict(bits=b,**compare(points,faces,quantize(points,b),faces,range(len(points)),edges,tol)) for b in (8,12,14,16,20,24)]
    # Canonical numerical fixture: exact IEEE754 binary64, not graphic positions.
    raw=b''.join(struct.pack('<d',i*.0001) for i in range(4096))
    return dict(schema='vl-st08-synthetic-fidelity/1',tolerance=vars(tol),quantization=rows,deflate=lossless(raw))


if __name__=='__main__':
    import json
    print(json.dumps(report(),indent=2,sort_keys=True))
