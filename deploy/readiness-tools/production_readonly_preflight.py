"""Only HTTPS GET and pinned SSH reads; no credentials or private rows exported."""
import json, os, pathlib, subprocess, tempfile, urllib.parse, urllib.request

def main():
    assert os.environ['LIGHTSAIL_HOST']=='52.77.1.54'
    assert os.environ['LIGHTSAIL_USER']=='ubuntu'
    project=os.environ['VERCEL_PROJECT_ID']
    assert project=='prj_vWEYz0pRP6ucwjEy5zNjWfDCT3BI'
    url='https://api.vercel.com/v9/projects/'+project+'?'+urllib.parse.urlencode({'teamId':os.environ['VERCEL_ORG_ID']})
    with urllib.request.urlopen(urllib.request.Request(url,headers={'Authorization':'Bearer '+os.environ['VERCEL_TOKEN']}),timeout=30) as response:
        data=json.load(response)
    assert data['id']==project
    assert not data.get('link'), 'Git auto-deploy must remain disconnected'
    deployment=(data.get('targets') or {}).get('production') or {}
    assert deployment.get('id',deployment.get('uid'))=='dpl_3su58aEvAjXRnFtWbCdVCMBfFiVb'
    # SELECT, GET, stat, SMTP AUTH (no mail), image inspect and compose config only.
    remote="""import json,os,stat,subprocess,pathlib,smtplib,ssl
checks={}
for name,uid,mode in [('/opt/riskdesk/secrets/production-smtp-password',10001,0o400),('/opt/riskdesk/release-production.env',None,0o600)]:
 s=os.stat(name);assert stat.S_ISREG(s.st_mode);assert stat.S_IMODE(s.st_mode)==mode
 if uid is not None:assert s.st_uid==uid
checks['smtp_file_permissions']=True
settings={}
for line in pathlib.Path('/opt/riskdesk/release-production.env').read_text().splitlines():
 if line and not line.startswith('#') and '=' in line:
  k,v=line.split('=',1);settings[k]=v.strip().strip('"').strip("'")
assert settings['RELEASE_SMTP_HOST']=='smtp.gmail.com'
assert settings['RELEASE_SMTP_PORT']=='587'
assert settings['RELEASE_SMTP_USERNAME']=='riskdesksupport@gmail.com'
with smtplib.SMTP('smtp.gmail.com',587,timeout=20) as smtp:
 smtp.ehlo();smtp.starttls(context=ssl.create_default_context());smtp.ehlo()
 smtp.login('riskdesksupport@gmail.com',pathlib.Path('/opt/riskdesk/secrets/production-smtp-password').read_text().strip())
checks['gmail_auth_starttls']=True;checks['email_sent']=False
code='import json,urllib.request;from sqlalchemy import text;from app.core.config import get_settings;from app.db.session import create_database_engine;e=create_database_engine(get_settings().database_url);s=e.connect();r=list(s.scalars(text("SELECT version_num FROM alembic_version")));s.close();e.dispose();assert r==["0009"];response=urllib.request.urlopen("http://127.0.0.1:8000/ready",timeout=20);assert response.status==200;print(json.dumps({"revision":r,"ready":True}))'
p=subprocess.run(['docker','exec','riskdesk-prod-api-1','python','-c',code],text=True,capture_output=True,timeout=40)
assert p.returncode==0,'Read-only container check failed'
checks.update(json.loads(p.stdout))
p=subprocess.run(['docker','image','inspect','sha256:ea13a901ac610beca2e4d72a769616ed23bb5bbcfad1ac8d67effb35ed1f7dc0','--format','{{.Id}}'],text=True,capture_output=True,timeout=15)
assert p.returncode==0;checks['rollback_image_present']=True
p=subprocess.run(['docker','compose','--project-directory','/opt/riskdesk','--env-file','/opt/riskdesk/.env.lightsail','-p','riskdesk-prod','-f','/opt/riskdesk/compose.yaml','-f','/opt/riskdesk/compose.lightsail.yaml','config','--quiet'],text=True,capture_output=True,timeout=20)
assert p.returncode==0;checks['legacy_compose_valid']=True
print(json.dumps(checks))
"""
    with tempfile.TemporaryDirectory() as directory:
        directory=pathlib.Path(directory);directory.chmod(0o700)
        key=directory/'key';known=directory/'known_hosts'
        key.write_text(os.environ['LIGHTSAIL_SSH_KEY'].replace('\r\n','\n').strip()+'\n');key.chmod(0o600)
        known.write_text(os.environ['LIGHTSAIL_KNOWN_HOSTS'].strip()+'\n');known.chmod(0o600)
        args=['ssh','-i',str(key),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(known),'-o','ConnectTimeout=15','ubuntu@52.77.1.54','sudo -n python3 -']
        result=subprocess.run(args,input=remote,text=True,capture_output=True,timeout=160)
        assert result.returncode==0,'Pinned read-only SSH preflight failed'
        checks=json.loads(result.stdout)
    checks.update(vercel_token_valid=True,ssh_key_valid=True,git_auto_deploy_disconnected=True,official_deployment_unchanged=True,production_written=False)
    pathlib.Path('production-readonly-preflight.json').write_text(json.dumps(checks,indent=2)+'\n')
    print(json.dumps(checks))

if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Read-only preflight failed: '+type(error).__name__+'; no credentials or remote output exported')
