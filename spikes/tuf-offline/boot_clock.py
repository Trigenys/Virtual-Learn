"""Elapsed time includes suspension on supported systems; no wall-clock fallback.
Process restart discards all time windows. Kernel/VM integrity and drift remain assumptions.
"""
import ctypes
import sys
import time

def boot_elapsed_ns():
    if sys.platform=='win32':
        f=ctypes.WinDLL('kernel32.dll').GetTickCount64;f.argtypes=[];f.restype=ctypes.c_uint64
        return int(f())*1_000_000
    if sys.platform.startswith('linux') and hasattr(time,'CLOCK_BOOTTIME'):
        return time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    raise ValueError('suspend-inclusive clock unavailable')
