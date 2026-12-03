"""Restricted static GLB preflight for laboratory fixtures, NOT Khronos validation.

Only a bounded self-contained, extension-free subset is recognized. No loader,
URI resolver, decoder, GPU allocation or scientific compatibility assertion.
"""
import math
import os
import stat
import struct
from dataclasses import dataclass
from exchange_spike import decode
from local_cas import StorageError

MAX_FILE=16*1024*1024
MAX_JSON=256*1024
MAX_ITEMS=4096
MAX_NODES=20000
MAX_DEPTH=32
MAX_ELEMENTS=1000000

@dataclass(frozen=True)
class GLBPreflight:
    binary_bytes:int
    accessors:int
    elements:int
    status:str='PREFLIGHT_ONLY'
    engine_compatibility:str='UNKNOWN'

def require(ok,msg):
    if not ok: raise StorageError(msg)

def integer(value,lo=0,hi=MAX_FILE):
    require(type(value) is int and lo<=value<=hi,'integer bounds')
    return value

def records(doc,key):
    result=doc.get(key,[])
    require(type(result) is list and len(result)<=MAX_ITEMS and
            all(type(x) is dict for x in result),'record bounds')
    return result

def shape(doc):
    pending=[(doc,0)]
    count=0
    while pending:
        value,depth=pending.pop()
        count+=1
        require(count<=MAX_NODES and depth<=MAX_DEPTH,'JSON complexity')
        if type(value) is dict:
            # Offline closed profile: no resource resolution or extension decoding.
            require(not ({'uri','extensions','extensionsUsed','extensionsRequired','extras'} & value.keys()),
                    'external resource or unsupported feature')
            pending.extend((v,depth+1) for v in value.values())
        elif type(value) is list:
            require(len(value)<=MAX_ITEMS,'array bounds')
            pending.extend((v,depth+1) for v in value)
        elif type(value) is float:
            require(math.isfinite(value),'nonfinite value')

def preflight(source):
    """Read from an already opened regular private file; no external I/O."""
    info=os.fstat(source.fileno())
    require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and
            not (getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)) and
            20<=info.st_size<=MAX_FILE,'GLB file bounds')
    source.seek(0)
    header=source.read(12)
    require(len(header)==12,'GLB header')
    magic,version,length=struct.unpack('<4sII',header)
    require(magic==b'glTF' and version==2 and length==info.st_size,'GLB header mismatch')
    chunk=source.read(8)
    require(len(chunk)==8,'JSON header')
    n,kind=struct.unpack('<I4s',chunk)
    require(kind==b'JSON' and 0<n<=MAX_JSON and n%4==0 and 20+n<=length,'JSON chunk bounds')
    raw=source.read(n)
    require(len(raw)==n,'JSON truncated')
    try: doc=decode(raw)
    except ValueError as e: raise StorageError('invalid GLB JSON') from e
    require(type(doc) is dict,'GLB root')
    shape(doc)
    # Strict candidate static subset. Unsupported constructs are not declared invalid glTF.
    require(set(doc)<= {'asset','buffers','bufferViews','accessors','meshes','nodes','scenes','scene','materials'},'unsupported root feature')
    asset=doc.get('asset')
    require(type(asset) is dict and asset.get('version')=='2.0' and
            asset.get('minVersion','2.0')=='2.0','asset version')
    binary=0
    if source.tell()<length:
        chunk=source.read(8)
        require(len(chunk)==8,'BIN header')
        binary,kind=struct.unpack('<I4s',chunk)
        require(kind==b'BIN\x00' and binary%4==0 and
                source.tell()+binary==length,'BIN chunk bounds')
    buffers=records(doc,'buffers')
    require(len(buffers)==(1 if binary else 0),'embedded buffer required')
    capacity=integer(buffers[0].get('byteLength'),1) if buffers else 0
    require(capacity<=binary<=capacity+3,'BIN length mismatch')
    if binary>capacity:
        source.seek(length-(binary-capacity))
        require(source.read(binary-capacity)==b'\x00'*(binary-capacity),'BIN padding')
    views=records(doc,'bufferViews')
    bounds=[]
    for view in views:
        require(bool(buffers) and integer(view.get('buffer'),0,0)==0,'buffer reference')
        offset=integer(view.get('byteOffset',0))
        size=integer(view.get('byteLength'),1)
        require(offset+size<=capacity,'bufferView overflow')
        stride=integer(view['byteStride'],4,252) if 'byteStride' in view else None
        require(stride is None or stride%4==0,'byteStride alignment')
        bounds.append((offset,size,stride))
    accessors=records(doc,'accessors')
    widths={5120:1,5121:1,5122:2,5123:2,5125:4,5126:4}
    components={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}
    total=0
    for accessor in accessors:
        require('sparse' not in accessor and bool(bounds),'unsupported sparse or absent view')
        index=integer(accessor.get('bufferView'),0,len(bounds)-1)
        component=integer(accessor.get('componentType'))
        kind=accessor.get('type')
        require(component in widths and type(kind) is str and kind in components,'unsupported accessor type')
        width=widths[component]
        elem=width*components[kind]
        count=integer(accessor.get('count'),1,MAX_ELEMENTS)
        total+=count
        require(total<=MAX_ELEMENTS,'aggregate element budget')
        start=integer(accessor.get('byteOffset',0))
        offset,size,stride=bounds[index]
        step=stride if stride is not None else elem
        require(start%width==0 and (offset+start)%width==0 and step>=elem and step%width==0
                and start+(count-1)*step+elem<=size,'accessor overflow or alignment')
    # No mesh/node semantics, topology, indices or scientific dimensions inferred.
    return GLBPreflight(binary,len(accessors),total)
