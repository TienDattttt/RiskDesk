"""Create a NEW Production-only SMTP credential file; never imports Staging secrets."""
import argparse,getpass,os
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--secret-file',type=Path,required=True)
a=p.parse_args();path=a.secret_file.absolute()
if any(value in str(path).lower() for value in ('staging','gmail-uat','.env.stage')):
    p.error('Use a separate Production secret path')
if path.exists(): p.error('Refuse to overwrite an existing secret')
value=getpass.getpass('New Production Gmail App Password (hidden): ').replace(' ','')
if len(value)!=16 or not value.isascii() or not value.isalnum():
    p.error('Expected a 16-character Gmail App Password')
path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_NOFOLLOW',0),0o600)
with os.fdopen(fd,'w',encoding='utf-8') as f:
    f.write(value+'\n');f.flush();os.fsync(f.fileno())
print('Created separate credential file; no service or Production configuration changed.')
print('Before mounting on Linux: owner UID 10001, mode 0400; keep parent private.')
