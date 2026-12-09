"""Real old/new HTTP + SMTP OTP against the approved restored clone only."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import hashlib,json,os,secrets,time
from pathlib import Path
import httpx
from sqlalchemy import create_engine,text
from backend.tests.otp_mail_capture import captured_otp
os.environ['ENV']='test';os.environ['MAIL_CAPTURE_ROOT']='/runtime/mail'
fixture=json.loads(Path('/private/clone-fixtures.json').read_text())
old=httpx.Client(base_url='http://riskdesk-readiness-api-old:8000',timeout=60)
new=httpx.Client(base_url='http://riskdesk-readiness-api-new:8000',timeout=60)
checks=[]
def call(client,method,path,expected=200,token=None,body=None):
    r=client.request(method,path,headers={'Authorization':'Bearer '+token} if token else {},json=body)
    assert r.status_code==expected, f'{method} {path}: {r.status_code}'
    checks.append({'method':method,'path':path,'status':r.status_code,'backend':'new' if client is new else 'old'})
    return r

def login(client,role):
    account=fixture['accounts'][role]
    return call(client,'POST','/api/v1/auth/login',body={'email':account['email'],'password':account.get('password',fixture['password'])}).json()
for client in (old,new):call(client,'GET','/ready')
legacy=login(old,'analyst');token=legacy['access_token']
before=call(old,'POST','/api/v1/watchlists',201,token,{'name':'Before upgrade synthetic'}).json()['id']
call(new,'GET',f'/api/v1/watchlists/{before}',token=token)
after=call(new,'POST','/api/v1/watchlists',201,token,{'name':'After upgrade synthetic'}).json()['id']
call(new,'POST',f'/api/v1/watchlists/{after}/items',201,token,{'ticker':'FPT'})
call(old,'GET',f'/api/v1/watchlists/{after}',token=token)
auth={role:login(new,role) for role in ('viewer','analyst','admin')}
for role,data in auth.items():
    token=data['access_token'];call(new,'GET','/api/v1/auth/me',token=token)
    call(new,'GET','/api/v1/admin/users',200 if role=='admin' else 403,token)
    if role!='admin': call(new,'GET',f'/api/v1/watchlists/{after}',200 if role=='analyst' else 404,token)
    call(new,'GET','/api/v1/companies/FPT',token=token)
# Real SMTP delivery to synthetic capture, then real reset and change completion.
for role,purpose in [('analyst','password_reset'),('viewer','password_change')]:
    data=auth[role];account=fixture['accounts'][role];token=data['access_token'];issued=time.time()
    change=purpose=='password_change'
    path='/api/v1/auth/change-password/request-otp' if change else '/api/v1/auth/forgot-password'
    body={'current_password':account.get('password',fixture['password'])} if change else {'email':account['email']}
    challenge=call(new,'POST',path,token=token if change else None,body=body).json()
    otp=captured_otp(account['email'],after=issued,purpose=purpose)
    verify='/api/v1/auth/change-password/verify-otp' if change else '/api/v1/auth/password-reset/verify-otp'
    grant=call(new,'POST',verify,token=token if change else None,body={'challenge_id':challenge['challenge_id'],'otp':otp}).json()['verification_token']
    replacement='Changed9!'+secrets.token_hex(18)
    save='/api/v1/auth/change-password' if change else '/api/v1/auth/reset-password'
    call(new,'POST',save,204,token if change else None,{'verification_token':grant,'new_password':replacement})
    call(new,'POST',verify,400,token if change else None,{'challenge_id':challenge['challenge_id'],'otp':otp}) if not change else None
    call(new,'GET','/api/v1/auth/me',401,token)
    call(old,'GET','/api/v1/auth/me',401,token)
    account['password']=replacement
    login(old,role) # New password remains valid after application rollback.
    auth[role]=login(new,role)
    Path('/private/clone-fixtures.json').write_text(json.dumps(fixture),encoding='utf-8')
    Path('/private/browser-auth.json').write_text(json.dumps(auth),encoding='utf-8')
report=call(new,'POST','/api/v1/reports/company/FPT',201,auth['analyst']['access_token']).json()
pdf=call(new,'GET',report['download_url'],token=auth['analyst']['access_token'])
assert pdf.content.startswith(b'%PDF')
call(new,'GET',report['download_url'],404,auth['viewer']['access_token'])
call(old,'GET',report['download_url'],token=auth['analyst']['access_token'])
# Verify every ORIGINAL row remains byte-for-byte equivalent by content hash.
password=os.environ['READINESS_SQL_PASSWORD'];url='mssql+pyodbc://sa:'+password+'@sql:1433/riskdesk_production_clone?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes'
engine=create_engine(url);baseline=json.loads(Path('/private/clone-baseline.json').read_text())
with engine.connect() as c:
    assert c.scalar(text('SELECT DB_NAME()'))=='riskdesk_production_clone'
    for table,data in baseline.items():
        current={hashlib.sha256(json.dumps(dict(row),sort_keys=True,default=str,ensure_ascii=False).encode()).hexdigest() for row in c.execute(text('SELECT * FROM ['+table+']')).mappings()}
        assert set(data['rows'])<=current, 'Original data changed: '+table
engine.dispose()
Path('/private/clone-fixtures.json').write_text(json.dumps(fixture),encoding='utf-8')
Path('/private/browser-auth.json').write_text(json.dumps(auth),encoding='utf-8')
result={'checks':checks,'passed':len(checks),'original_data_unchanged':True,'new_watchlist_and_report_survive_application_rollback':True,
    'new_password_survives_rollback':True,'old_sessions_revoked_on_both_backends':True,'smtp_capture_real_otp_lifecycle':2,'real_email_sent':False}
Path('/results/clone-http-rollback.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({key:value for key,value in result.items() if key!='checks'}),flush=True)
