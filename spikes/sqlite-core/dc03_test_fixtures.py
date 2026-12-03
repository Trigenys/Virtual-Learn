"""Provision disposable test roots, never change ACLs on an installed database."""
import os
import subprocess

from dc03_windows_security import assert_private_acl, current_user_sid


def prepare_private_fixture(root):
    if os.name != 'nt':
        return
    sid = current_user_sid()
    # Python 3.13's mkdir(mode=0700) sets its own Windows DACL rather
    # than necessarily inheriting the CI parent. Clear explicit defaults
    # on this new empty temporary directory before applying our policy.
    subprocess.run(['icacls', str(root), '/reset'], check=True, capture_output=True)
    subprocess.run(['icacls', str(root), '/inheritance:r', '/grant:r',
                    f'*{sid}:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F',
                    '*S-1-5-32-544:(OI)(CI)F'], check=True, capture_output=True)
    assert_private_acl(root)
