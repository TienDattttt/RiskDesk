"""Two real Gmail OTP deliveries with production mailer; synthetic SQLite accounts only.

Reuses accepted HTTP/Redis OTP harness. SQL Server locking/data persistence is
covered separately by clone HTTP tests; the lock is patched only for SQLite.
"""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json,os,secrets
from pathlib import Path
from unittest.mock import patch
from sqlalchemy.orm import Session
from app.core.config import Settings
from app.core.mailer import send_password_otp_email
from app.core.security import verify_password
from app.modules.users.models import User
from backend.tests.modules.auth.test_password_otp_unit import PasswordOtpTests

recipient=os.environ['APPROVED_TEST_RECIPIENT']
assert recipient.count('@')==1 and not any(ch.isspace() for ch in recipient), 'Explicit approved test recipient required'
results=[]
secret='isolated-production-mail-probe-'+secrets.token_hex(24)
for change in (False,True):
    case=PasswordOtpTests();case.setUp()
    try:
        case.email=recipient
        case.settings=Settings(_env_file=None,env='production',
            database_url='mssql+pyodbc://not-connected/synthetic_only?driver=ODBC+Driver+18+for+SQL+Server',
            redis_url=os.environ['REDIS_URL'],jwt_secret=secret,
            smtp_host='smtp.gmail.com',smtp_port=587,smtp_use_tls=True,
            smtp_username='riskdesksupport@gmail.com',smtp_from_email='riskdesksupport@gmail.com',
            smtp_password=os.environ['NEW_PRODUCTION_SMTP_PASSWORD'])
        case.client.app.state.settings=case.settings
        uid,headers=case.account();delivery={}
        def real_send(settings,**message):
            assert message['to_email']==recipient
            sent=send_password_otp_email(settings,**message)
            if sent:delivery.update(message) # OTP remains in process memory, never captured to disk.
            return sent
        with patch('app.modules.auth.router.send_password_otp_email',side_effect=real_send):
            request=case.client.post('/api/v1/auth/change-password/request-otp' if change else '/api/v1/auth/forgot-password',
                headers=headers if change else None,json={'current_password':'Original-Password-1'} if change else {'email':recipient})
        assert request.status_code==200 and 'otp' in delivery,'Real Gmail delivery did not succeed'
        verified=case.client.post('/api/v1/auth/change-password/verify-otp' if change else '/api/v1/auth/password-reset/verify-otp',
            headers=headers if change else None,json={'challenge_id':request.json()['challenge_id'],'otp':delivery.pop('otp')})
        assert verified.status_code==200
        password='Probe9!'+secrets.token_hex(16)
        with patch('app.modules.auth.service.acquire_transaction_lock',return_value=True):
            saved=case.client.post('/api/v1/auth/change-password' if change else '/api/v1/auth/reset-password',
                headers=headers if change else None,json={'verification_token':verified.json()['verification_token'],'new_password':password})
        assert saved.status_code==204
        with Session(case.engine) as db:
            user=db.get(User,uid);assert verify_password(password,user.hashed_password) and user.auth_version==1
        results.append({'purpose':'password_change' if change else 'password_reset','gmail_accepted':True,'otp_verified':True,'password_saved':True})
    finally:case.tearDown()
Path('/results/gmail-real-otp.json').write_text(json.dumps({'results':results,'real_messages':2,'production_data_or_config_changed':False,'synthetic_accounts_only':True,'otp_persisted':False,'inbox_confirmation':'pending'},indent=2),encoding='utf-8')
print(json.dumps({'real_messages':2,'api_otp_completed':2,'secret_or_otp_logged':False,'production_changed':False}))
