"""Compile real Compose overlays with synthetic values; never starts services."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json,subprocess,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as temporary:
    env=Path(temporary)/'test.env'
    env.write_text('\n'.join([
      'APP_ENV=production','API_DOMAIN=api.example.org','ACME_EMAIL=ops@example.org',
      'APP_PUBLIC_URL=https://riskdesk-drab.vercel.app','CORS_ORIGINS=["https://riskdesk-drab.vercel.app"]',
      'DATABASE_URL=mssql+pyodbc://test:test@sql:1433/riskdesk_clone?driver=ODBC+Driver+18+for+SQL+Server',
      'REDIS_URL=redis://redis:6379/0','JWT_SECRET='+'a'*64,'MSSQL_SA_PASSWORD=synthetic-only',
      'REDIS_PASSWORD=synthetic-only','DB_MIGRATION_PASSWORD=synthetic-only','DB_APP_PASSWORD=synthetic-only',
      'RELEASE_BACKEND_IMAGE=riskdesk-backend:'+'a'*40,'RELEASE_SMTP_HOST=smtp.gmail.com',
      'RELEASE_SMTP_USERNAME=riskdesksupport@gmail.com','RELEASE_SMTP_FROM=riskdesksupport@gmail.com',
      'RELEASE_SMTP_SECRET_FILE=/private/production-smtp-password'])+'\n')
    command=['docker','compose','--project-directory',str(root),'--env-file',str(env),'-p','riskdesk-readiness-compile',
      '-f',str(root/'compose.yaml'),'-f',str(root/'compose.lightsail.yaml'),'-f',str(root/'deploy/release/compose.upgrade.yaml'),
      'config','--format','json']
    result=subprocess.run(command,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    config=json.loads(result.stdout)
    for name in ('api','worker','beat'):
        service=config['services'][name]
        assert not service.get('depends_on'), 'Unexpected init dependency'
        assert service['image']=='riskdesk-backend:'+'a'*40
        assert service['environment']['ENABLE_SELF_REGISTRATION']=='true'
        assert service['environment']['SMTP_PASSWORD']==''
        assert service['environment']['SMTP_PASSWORD_FILE']=='/run/secrets/riskdesk-production-smtp'
        assert service['environment']['APP_PUBLIC_URL']=='https://riskdesk-drab.vercel.app'
        assert any(item['target']=='/run/secrets/riskdesk-production-smtp' and item['read_only'] for item in service['volumes'])
    output={'real_compose_config_valid':True,'init_dependencies_removed_for_existing_services':True,'same_image_for_api_worker_beat':True,'production_secret_readonly_mount':True,'services_started':False}
    (root/'results/compose-upgrade.json').write_text(json.dumps(output,indent=2))
    print(json.dumps(output))
