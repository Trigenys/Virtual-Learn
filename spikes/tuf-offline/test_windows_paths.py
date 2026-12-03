"""Windows-only junction qualification on real runner filesystem, not physical power-loss proof."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'sqlite-core'))
from local_cas import LocalCAS, StorageError
with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    cas=LocalCAS(root/'cas')
    target=root/'outside'
    target.mkdir()
    junction=cas.objects/'ab'
    subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(junction),str(target)],check=True,capture_output=True)
    try:
        assert os.path.isjunction(junction)
        try: cas.path('ab'+'0'*62)
        except StorageError: pass
        else: raise AssertionError('junction was accepted')
        assert not list(target.iterdir())
    finally: junction.rmdir()
print('PASS: NTFS junction rejected without touching external directory')
