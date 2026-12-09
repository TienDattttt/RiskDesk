import hashlib,subprocess,tarfile,os
from configure_smtp_secret import validate_destination
from pathlib import Path

def create_extraction_root(private):
    destination=validate_destination(private/'runtime')
    destination.mkdir(mode=0o700,exist_ok=False)
    return destination

def main():
    root=Path('F:/RiskDesk/artifacts')
    private=root/'readiness-private';path=private/'runtime.tar.gz'
    partial=private/'runtime.tar.gz.partial'
    if path.exists() or partial.exists(): raise SystemExit('Refuse to overwrite archive or partial transfer')
    if not hasattr(tarfile,'data_filter'): raise SystemExit('Safe extraction requires Python 3.11.8+ or 3.12+')
    validate_destination(partial)
    destination=create_extraction_root(private)
    script=(root/'release-readiness/deploy/release/archive_runtime_data.py').read_bytes()
    with os.fdopen(os.open(partial,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_NOFOLLOW',0),0o600),'wb') as target:
        result=subprocess.run(['ssh','-i','C:/Users/hp/.ssh/riskdesk-sg-key.pem','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','ubuntu@52.77.1.54','docker exec -i -e APPROVE_RUNTIME_ARCHIVE=riskdesk-production riskdesk-prod-api-1 python -'],input=script,stdout=target)
    if result.returncode: raise SystemExit('Archive failed')
    with tarfile.open(partial) as archive:
        for member in archive.getmembers():
            if not (member.isdir() or member.isfile()) or member.name.split('/')[0] not in ('models','reports'):
                raise SystemExit('Unexpected runtime archive entry; archive retained as partial')
        archive.extractall(destination,filter='data')
    partial.rename(path)
    sha=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
    (root/'release-readiness/results/runtime-sha256.txt').write_text(sha+'\n',encoding='utf-8')
    print('Runtime archive verified/extracted: bytes='+str(path.stat().st_size)+' sha256='+sha)

if __name__=='__main__': main()
