"""ST-07 archive transport port: only qualified adapters may be enabled.

Physical format selection is not rendering-engine or native ABI selection.
No automatic fallback, file-extension dispatch, dynamic plugin or shell.
This lab interface intentionally returns private materialized paths, retaining
the existing CAS/TUF lifecycle. A future random-read port is separate.
"""
from contextlib import contextmanager
from enum import Enum
from pack_archive import Limits, staged_archive
from local_cas import StorageError

class PackFormat(str, Enum):
    ZIP32 = 'zip32'
    THOLOS_V1 = 'tholos-v1'

def supported_formats():
    """Installed adapters, not formats merely recognized by specification."""
    return (PackFormat.ZIP32,)

@contextmanager
def stage_pack(source, raw_manifest, platform, staging_root, limits=Limits(),
               *, archive_format=PackFormat.ZIP32, expected_archive=None):
    # Caller selects a trusted format explicitly; never infer or retry.
    if type(archive_format) is not PackFormat:
        raise StorageError('explicit pack format required')
    if archive_format is not PackFormat.ZIP32:
        raise StorageError('pack format not qualified')
    with staged_archive(source, raw_manifest, platform, staging_root, limits,
                        expected_archive=expected_archive) as staged:
        yield staged
