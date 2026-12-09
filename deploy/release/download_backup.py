import hashlib,subprocess
from pathlib import Path
root=Path('F:/RiskDesk/artifacts')
private=root/'readiness-private'
private.mkdir(exist_ok=True)
script=(root/'release-readiness/deploy/release/backup-copy-only.sh').read_bytes()
partial=private/'production.bak.partial'
if (private/'production.bak').exists() or partial.exists():
    raise SystemExit('Refuse to overwrite a previous backup')
with partial.open('wb') as target:
    result=subprocess.run(['ssh','-i','C:/Users/hp/.ssh/riskdesk-sg-key.pem','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','ubuntu@52.77.1.54','APPROVE_COPY_ONLY_BACKUP=riskdesk-production bash -s'],input=script,stdout=target)
if result.returncode:
    raise SystemExit('Copy-only backup failed; partial file is not a valid backup')
path=private/'production.bak';partial.replace(path)
sha=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
print('Downloaded COPY_ONLY backup: bytes='+str(path.stat().st_size)+' sha256='+sha)
(root/'release-readiness/results/backup-sha256.txt').write_text(sha+'\n',encoding='utf-8')
