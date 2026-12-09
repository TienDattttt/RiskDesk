"""Verify runtime files and add synthetic accounts ONLY in the restored clone."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import hashlib,json,os,secrets
from pathlib import Path
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from app.core.security import hash_password
from app.modules.users.models import User
password=os.environ['READINESS_SQL_PASSWORD']
url='mssql+pyodbc://sa:'+password+'@sql:1433/riskdesk_production_clone?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes'
engine=create_engine(url)
with engine.connect() as c:
    assert c.scalar(text('SELECT DB_NAME()'))=='riskdesk_production_clone'
    models=list(c.execute(text('SELECT artifact_path,artifact_sha256 FROM model_versions')).mappings())
    reports=list(c.scalars(text('SELECT file_path FROM reports')))
    for row in models:
        path=(Path('/runtime/models')/row['artifact_path']).resolve()
        assert path.is_relative_to(Path('/runtime/models')) and path.is_file(), 'Missing model artifact'
        assert hashlib.file_digest(path.open('rb'),'sha256').hexdigest()==row['artifact_sha256'], 'Model checksum mismatch'
    for value in reports:
        original=Path(value)
        if original.is_absolute(): relative=original.relative_to('/app/storage/reports')
        else:
            relative=Path(str(original).removeprefix('storage/reports/'))
        path=(Path('/runtime/reports')/relative).resolve()
        assert path.is_relative_to(Path('/runtime/reports')) and path.is_file(), 'Missing original report'
fixture={'password':'Clone9!'+secrets.token_hex(18),'jwt':'isolated-readiness-'+secrets.token_hex(32),'accounts':{}}
with Session(engine) as session,session.begin():
    for role in ('viewer','analyst','admin'):
        user=User(email='readiness-'+role+'@example.test',full_name='Readiness '+role,role=role,hashed_password=hash_password(fixture['password']))
        session.add(user);session.flush();fixture['accounts'][role]={'id':user.id,'email':user.email}
Path('/private/clone-fixtures.json').write_text(json.dumps(fixture),encoding='utf-8')
Path('/private/runtime.env').write_text('\n'.join([
    'ENV=test','DATABASE_URL='+url,'REDIS_URL=redis://redis:6379/4','JWT_SECRET='+fixture['jwt'],
    'REPORTS_STORAGE_PATH=/app/storage/reports','MODEL_PATH=/candidate/release/runtime/financial_distress_model.joblib','MODEL_ARTIFACTS_DIR=/model-artifacts',
    'BANKRUPTCY_RELEASE_PATH=/candidate/release/bankruptcy','CORS_ORIGINS=["http://127.0.0.1:18490"]',
    'ENABLE_SELF_REGISTRATION=true','APP_PUBLIC_URL=http://127.0.0.1:18490','SMTP_HOST=smtp','SMTP_PORT=1025',
    'SMTP_FROM_EMAIL=riskdesksupport@gmail.com','SMTP_USE_TLS=false','SMTP_USE_SSL=false','OPENBLAS_NUM_THREADS=1','OMP_NUM_THREADS=1'])+'\n',encoding='utf-8')
Path('/runtime/mail').mkdir(exist_ok=True)
result={'original_model_files_verified':len(models),'original_report_files_present':len(reports),'synthetic_accounts_added_to_clone_only':3}
Path('/results/runtime-reconcile.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
