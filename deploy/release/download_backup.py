import hashlib,subprocess,os
from configure_smtp_secret import validate_destination
from pathlib import Path
root=Path('F:/RiskDesk/artifacts')
private=root/'readiness-private'
if not private.is_dir(): raise SystemExit('Prepare the owner-only backup directory first')
script=(root/'release-readiness/deploy/release/backup-copy-only.sh').read_bytes()
partial=private/'production.bak.partial'
if (private/'production.bak').exists() or partial.exists():
    raise SystemExit('Refuse to overwrite a previous backup')
validate_destination(partial)
with os.fdopen(os.open(partial,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_NOFOLLOW',0),0o600),'wb') as target:
    result=subprocess.run(['ssh','-i','C:/Users/hp/.ssh/riskdesk-sg-key.pem','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','ubuntu@52.77.1.54','APPROVE_COPY_ONLY_BACKUP=riskdesk-production bash -s'],input=script,stdout=target)
if result.returncode:
    raise SystemExit('Copy-only backup failed; partial file is not a valid backup')
path=private/'production.bak';partial.replace(path)
sha=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
print('Downloaded COPY_ONLY backup: bytes='+str(path.stat().st_size)+' sha256='+sha)
(root/'release-readiness/results/backup-sha256.txt').write_text(sha+'\n',encoding='utf-8')
