"""Cooperative installation ownership. Reference code; not an ACL/security boundary."""
import errno
import os
import stat
from pathlib import Path
from threading import Lock

from dc03_connections import Busy
from dc03_wal import ManagedConnections
from dc03_windows_security import WindowsAclError


MARKER = '.virtual-learn-owner.lock'


class OwnershipError(RuntimeError):
    pass


def _reject_redirect(path):
    info = path.lstat()
    if path.is_symlink() or path.is_junction() or (
            getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)):
        raise OwnershipError('redirected installation path')


def _windows_fixed_volume(path):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    get_volume = kernel.GetVolumePathNameW
    get_volume.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    get_volume.restype = wintypes.BOOL
    get_type = kernel.GetDriveTypeW
    get_type.argtypes = [wintypes.LPCWSTR]
    get_type.restype = wintypes.UINT
    volume = ctypes.create_unicode_buffer(32768)
    if not get_volume(str(path), volume, len(volume)) or get_type(volume.value) != 3:
        raise OwnershipError('installation requires a fixed local volume')


class InstallationOwner:
    """Lock a pre-provisioned stable marker, never create, truncate or unlink it.

    One private, local installation root per DB. All participants must cooperate.
    No fork while holding the lock; descriptors are not inheritable across exec.
    """
    def __init__(self, root):
        root = Path(root)
        if not root.is_absolute() or '..' in root.parts or not root.is_dir():
            raise OwnershipError('invalid installation root')
        if os.name == 'nt' and root.drive.startswith('\\\\'):
            raise OwnershipError('network root refused')
        try:
            for p in (root, *root.parents):
                _reject_redirect(p)
            if os.name == 'nt':
                _windows_fixed_volume(root)
                from dc03_windows_security import assert_private_acl
                assert_private_acl(root)
        except (OSError, WindowsAclError) as exc:
            raise OwnershipError('installation root inaccessible') from exc
        self.path = root / MARKER
        self.fd = None
        self.pid = os.getpid()
        self.guard = Lock()
        try:
            if os.name == 'posix':
                s = root.stat()
                if s.st_uid != os.getuid() or s.st_mode & 0o077:
                    raise OwnershipError('installation root must be private')
            _reject_redirect(self.path)
            if os.name == 'nt':
                from dc03_windows_security import assert_private_acl
                assert_private_acl(self.path)
            flags = os.O_RDWR | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NONBLOCK', 0)
            fd = os.open(self.path, flags)
            try:
                s = os.fstat(fd)
                if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size != 1:
                    raise OwnershipError('invalid owner marker')
                if os.name == 'posix' and (s.st_uid != os.getuid() or s.st_mode & 0o077):
                    raise OwnershipError('owner marker must be private')
                if not os.path.samestat(s, self.path.lstat()):
                    raise OwnershipError('owner marker changed')
                os.set_inheritable(fd, False)
                self._acquire(fd)
                if not os.path.samestat(s, self.path.lstat()):
                    raise OwnershipError('owner marker replaced')
                self.fd = fd
            except BaseException:
                os.close(fd)
                raise
        except (OSError, WindowsAclError) as exc:
            raise OwnershipError('owner marker inaccessible') from exc

    @staticmethod
    def _acquire(fd):
        try:
            if os.name == 'posix':
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif os.name == 'nt':
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                raise OwnershipError('unsupported operating system')
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise Busy('installation already owned') from exc
            raise

    def close(self):
        if os.getpid() != self.pid:
            raise OwnershipError('owner cannot be released by forked child')
        with self.guard:
            if self.fd is not None:
                fd, self.fd = self.fd, None
                os.close(fd)

    def __enter__(self):
        if self.fd is None or os.getpid() != self.pid:
            raise OwnershipError('owner not active')
        return self

    def __exit__(self, *exc):
        self.close()


class OwnedConnections(ManagedConnections):
    """Acquire before workers start; release only after successful complete drain."""
    def __init__(self, factory, **limits):
        # ProfileFactory wraps ReferenceFactory. Derive root from the admitted
        # installation rather than a second independent caller-supplied path.
        reference = getattr(factory, 'factory', factory)
        self.owner = InstallationOwner(reference.installation.root)
        try:
            super().__init__(factory, **limits)
        except BaseException:
            self.owner.close()
            raise

    def close(self, timeout):
        quiescent = super().close(timeout)
        if quiescent:
            self.owner.close()
        return quiescent
