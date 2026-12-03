"""Exercise the actual shared library through a foreign ABI. No product DB."""
import ctypes
import os
from pathlib import Path
import sys
import time

root = Path(__file__).resolve().parent
library = root / "target" / "release" / ("vl_persistence_probe.dll" if os.name == "nt" else "libvl_persistence_probe.so")
lib = ctypes.CDLL(str(library))
lib.vl_probe_abi_version.argtypes = []
lib.vl_probe_abi_version.restype = ctypes.c_uint32
lib.vl_probe_roundtrip.argtypes = [ctypes.c_int64]
lib.vl_probe_roundtrip.restype = ctypes.c_int32
assert lib.vl_probe_abi_version() == 1
values = [-(2**63), -(2**53+1), 0, 2**53+1, 2**63-1]
times = []
for _ in range(20):
    for value in values:
        start = time.perf_counter_ns()
        assert lib.vl_probe_roundtrip(value) == 0
        times.append((time.perf_counter_ns()-start)/1e6)
times.sort()
print(f"ABI 100/100 PASS, artifact {library.stat().st_size} bytes, p50 {times[49]:.3f} ms, p95 {times[94]:.3f} ms, max {times[-1]:.3f} ms")
