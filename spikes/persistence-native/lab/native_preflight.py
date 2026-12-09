"""Read-only inventory for the native lab; readiness is not qualification."""
import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path


REQUIRED_RUST = (1, 96, 1)
GUEST_TOOLS = ('qemu-system-x86_64', 'qemu-io', 'busybox', 'cpio', 'gzip',
               'mkfs.ext4', 'modprobe', 'dmsetup', 'ldd', 'sha256sum')


def version(command):
    if not shutil.which(command):
        return None
    try:
        result = subprocess.run([command, '--version'], capture_output=True,
                                text=True, timeout=5, check=False)
        if result.returncode == 0:
            return result.stdout.splitlines()[0][:256] if result.stdout else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def matches_rust(value, tool):
    if not value:
        return False
    match = re.match(rf'^{tool} (\d+)\.(\d+)\.(\d+)(?:\s|$)', value)
    return bool(match and tuple(map(int, match.groups())) == REQUIRED_RUST)


def assess(rustc, cargo, python, tools, linux_x86, kernel, modules):
    fixture = python >= (3, 12)
    compile_ready = matches_rust(rustc, 'rustc') and matches_rust(cargo, 'cargo')
    guest = fixture and compile_ready and linux_x86 and kernel and modules and all(tools.values())
    return {'fixture_prerequisites': fixture, 'compile_toolchain': compile_ready,
            'guest_host_prerequisites': bool(guest), 'native_compiled': False,
            'guest_executed': False, 'qualified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', choices=('compile', 'guest'), default='guest')
    args = parser.parse_args()
    rustc, cargo = version('rustc'), version('cargo')
    tools = {name: shutil.which(name) is not None for name in GUEST_TOOLS}
    release = platform.release()
    kernel = Path('/boot', f'vmlinuz-{release}').is_file()
    modules = Path('/lib/modules', release).is_dir()
    host = platform.system() == 'Linux' and platform.machine() == 'x86_64'
    flags = assess(rustc, cargo, sys.version_info[:2], tools, host, kernel, modules)
    print(json.dumps({'scope': 'read-only prerequisite inventory', 'rustc': rustc,
                      'cargo': cargo, 'python': platform.python_version(),
                      'linux_x86_64': host, 'kernel_file_present': kernel,
                      'module_directory_present': modules, 'tools': tools,
                      'gates': flags}, indent=2, sort_keys=True))
    return 0 if flags['compile_toolchain' if args.require == 'compile' else 'guest_host_prerequisites'] else 2


if __name__ == '__main__':
    sys.exit(main())
