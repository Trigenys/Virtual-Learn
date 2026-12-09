"""Durability primitives for DB06 migration and standalone backup publication."""
import os
from pathlib import Path


def require_synchronous(db):
    if db.in_transaction:
        raise RuntimeError('synchronous policy must be set outside transaction')
    mode = db.execute('PRAGMA journal_mode').fetchone()[0]
    levels = {'wal': ('FULL', 2), 'delete': ('EXTRA', 3)}
    if mode not in levels:
        raise RuntimeError(f'unsupported migration journal: {mode}')
    setting, expected = levels[mode]
    db.execute('PRAGMA synchronous='+setting)
    if db.execute('PRAGMA synchronous').fetchone()[0] != expected:
        raise RuntimeError('migration synchronous policy not applied')
    return expected


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def prepare_directory(path):
    path = Path(path).absolute()
    path.mkdir(parents=True, exist_ok=True)
    if os.name == 'posix':
        # Also re-sync existing ancestors after a previous interrupted mkdir.
        for entry in (path, *path.parents):
            sync_directory(entry)
    elif os.name != 'nt':
        raise RuntimeError('unsupported backup filesystem platform')


def publish_backup(partial, destination, *, sync_file=None):
    partial, destination = Path(partial), Path(destination)
    if partial.parent.resolve() != destination.parent.resolve() or partial == destination:
        raise ValueError('backup publication requires distinct names in one directory')
    if sync_file is None:
        with partial.open('r+b') as handle:
            os.fsync(handle.fileno())
    else:
        sync_file(partial)
    if os.name == 'posix':
        # Atomic no-overwrite publication; the partial name is disposable.
        os.link(partial, destination)
        partial.unlink()
        sync_directory(destination.parent)
    elif os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
        move.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        move.restype = wintypes.BOOL
        # No REPLACE_EXISTING or COPY_ALLOWED. NTFS crash qualification separate.
        if not move(str(partial.absolute()), str(destination.absolute()), 0x8):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        raise RuntimeError('unsupported backup filesystem platform')
