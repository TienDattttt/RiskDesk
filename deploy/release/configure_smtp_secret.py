"""Create a NEW Production-only SMTP credential file; never imports Staging secrets."""
import argparse,getpass,os,stat,subprocess,sys,warnings
from pathlib import Path
def validate_destination(path):
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Use an absolute Production secret path without traversal')
    for component in (path,*path.parents):
        if component.is_symlink() or (component.exists() and getattr(component.lstat(),'st_reparse_tag',0)):
            raise ValueError('Symlink or junction components are not allowed')
    approved=Path(__file__).resolve().parents[3]/'readiness-private'
    if not path.is_relative_to(approved) and any((parent/'.git').exists() for parent in path.parents):
        raise ValueError('Keep credentials outside source checkouts and release artifacts')
    if not path.parent.is_dir():
        raise ValueError('Prepare a private parent directory before entering a credential')
    if os.name=='nt':
        if not path.is_relative_to(approved):
            raise ValueError('On Windows use the approved readiness-private directory')
        script="$ErrorActionPreference='Stop'; Import-Module ($PSHOME+'/Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop; $a=Get-Acl -LiteralPath $env:RISKDESK_SECRET_PARENT; $ids=@([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544'); foreach($r in $a.Access){if($r.AccessControlType -eq 'Allow' -and $r.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -notin $ids){exit 2}}"
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env={**os.environ,'RISKDESK_SECRET_PARENT':str(path.parent)},capture_output=True,timeout=15)
        if result.returncode: raise ValueError('Parent ACL must be private to owner, SYSTEM and administrators')
    else:
        parent=path.parent.stat()
        if parent.st_uid!=os.getuid() or stat.S_IMODE(parent.st_mode)&0o077:
            raise ValueError('Parent must be owned by the current user with mode 0700')
    return path

def main():
    p=argparse.ArgumentParser();p.add_argument('--secret-file',type=Path,required=True)
    a=p.parse_args()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        p.error('Interactive terminal required; no credential was requested')
    try: path=validate_destination(a.secret_file)
    except ValueError as error: p.error(str(error))
    if any(value in str(path).lower() for value in ('staging','gmail-uat','.env.stage')):
        p.error('Use a separate Production secret path')
    if path.exists(): p.error('Refuse to overwrite an existing secret')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            value=getpass.getpass('New Production Gmail App Password (hidden): ').replace(' ','')
    except getpass.GetPassWarning: p.error('Hidden input unavailable; no credential saved')
    if len(value)!=16 or not value.isascii() or not value.isalnum():
        p.error('Expected a 16-character Gmail App Password')
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:
        f.write(value+'\n');f.flush();os.fsync(f.fileno())
    print('Created separate credential file; no service or Production configuration changed.')
    print('Before mounting on Linux: owner UID 10001, mode 0400; keep parent private.')
if __name__=='__main__': main()
