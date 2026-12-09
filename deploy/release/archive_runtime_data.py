"""Stream ONLY model/report volumes after approval; never env files or secrets."""
import os,sys,tarfile
from pathlib import Path
assert os.environ.get('APPROVE_RUNTIME_ARCHIVE')=='riskdesk-production'
roots={'models':Path('/model-artifacts'),'reports':Path('/app/storage/reports')}
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz',dereference=False) as archive:
    for label,root in roots.items():
        assert root.is_dir() and not root.is_symlink()
        archive.add(root,arcname=label)
