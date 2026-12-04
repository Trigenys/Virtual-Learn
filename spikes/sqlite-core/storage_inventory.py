"""Bounded ST-08 inventory of a quiescent, private single-volume root.

Logical bytes only. No path supplied by an archive. Unknown files count as
other; no exclusion based on age, name suffix alone, or apparent garbage.
Caller must hold the existing writer operation and exclude other writers.
"""
from dataclasses import dataclass, fields
import os
from pathlib import Path
import shutil
import stat
import time

from local_cas import StorageError
from storage_quota import Bytes, amount, add

def require(ok, message):
    if not ok:
        raise StorageError(message)

def inspect_path(path):
    # Path.lstat, not DirEntry.stat: Windows DirEntry.stat may omit identity.
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not
            (getattr(info,'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)),
            'linked or reparse inventory path')
    require(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode),
            'unsupported inventory entry')
    require(info.st_dev != 0 and info.st_ino != 0,'unknown filesystem identity')
    if stat.S_ISREG(info.st_mode):
        require(info.st_nlink == 1,'linked inventory file')
    return info

@dataclass(frozen=True)
class InventoryLimits:
    entries: int = 100000
    depth: int = 32
    seconds: int = 10

    def __post_init__(self):
        require(all(type(v) is int and v > 0 for v in vars(self).values()),
                'invalid inventory limits')
        require(self.entries <= 100000 and self.depth <= 32 and self.seconds <= 30,
                'inventory laboratory ceiling')

@dataclass(frozen=True)
class Inventory:
    used: Bytes
    free_bytes: int
    entries: int
    files: int
    elapsed_ns: int

def inventory(root, *, db_name, cas_name='cas', cache_name='cache',
              backup_name='backups', limits=InventoryLimits()):
    """Layout contract: DB at root, CAS objects/staging under CAS directory.

    Unknown files (including lock DBs, trust state, orphan files) are counted.
    Inventory is not an atomic filesystem snapshot or a physical reservation.
    The private root must be canonical, without links in its ancestor chain;
    Windows mount/reparse points are rejected within the traversed tree.
    """
    require(type(limits) is InventoryLimits,'invalid inventory limits')
    names = (db_name, cas_name, cache_name, backup_name)
    require(all(type(n) is str and n and n not in ('.','..') and
                not any(c in n for c in '/\\:') for n in names),
            'invalid inventory layout')
    identities = [os.path.normcase(n) for n in (*names,db_name+'-wal',
                                                db_name+'-shm',db_name+'-journal')]
    require(len(set(identities)) == len(identities),'overlapping inventory layout')
    started = time.monotonic_ns()
    deadline = started + limits.seconds * 1000000000
    counts = {f.name:0 for f in fields(Bytes)}
    entries = files = 0
    seen = set()
    root = Path(root).absolute()
    def tick():
        require(time.monotonic_ns() <= deadline,'inventory deadline')
    def key(info):
        return (info.st_dev,info.st_ino)
    def classify(parts):
        first = os.path.normcase(parts[0])
        if len(parts) == 1:
            if first == os.path.normcase(db_name): return 'db'
            if first == os.path.normcase(db_name+'-wal'): return 'wal'
            if first in (os.path.normcase(db_name+'-journal'),os.path.normcase(db_name+'-shm')):
                return 'journal'
        if len(parts) >= 3 and first == os.path.normcase(cas_name):
            if os.path.normcase(parts[1]) == os.path.normcase('objects'): return 'cas'
            if os.path.normcase(parts[1]) == os.path.normcase('staging'): return 'staging'
        if len(parts) >= 2 and first == os.path.normcase(cache_name): return 'cache'
        if len(parts) >= 2 and first == os.path.normcase(backup_name): return 'backups'
        return 'other'
    try:
        # Validate all ancestors before descent; this is a cooperative private
        # root check, not protection against concurrent pathname replacement.
        for parent in reversed(root.parents):
            tick()
            info = inspect_path(parent)
            require(stat.S_ISDIR(info.st_mode),'invalid inventory ancestor')
        base = inspect_path(root)
        require(stat.S_ISDIR(base.st_mode),'invalid inventory root')
        device = base.st_dev
        seen.add(key(base))
        def walk(directory, parts):
            nonlocal entries, files
            tick()
            with os.scandir(directory) as children:
                for child in children:
                    tick()
                    entries += 1
                    require(entries <= limits.entries,'inventory entry limit')
                    path = directory / child.name
                    next_parts = (*parts,child.name)
                    require(len(next_parts) <= limits.depth,'inventory depth limit')
                    info = inspect_path(path)
                    require(info.st_dev == device,'cross-volume inventory')
                    identity = key(info)
                    require(identity not in seen,'duplicate inventory identity')
                    seen.add(identity)
                    if stat.S_ISDIR(info.st_mode):
                        walk(path,next_parts)
                    else:
                        category = classify(next_parts)
                        counts[category] = add(counts[category],amount(info.st_size))
                        files += 1
        walk(root,())
        tick()
        require(key(inspect_path(root)) == key(base),'inventory root changed')
        free = amount(shutil.disk_usage(root).free)
        tick()
    except OSError as e:
        raise StorageError('inventory incomplete') from e
    return Inventory(Bytes(**counts),free,entries,files,time.monotonic_ns()-started)
