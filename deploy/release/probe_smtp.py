"""Probe a NEW Production Gmail secret. Default authenticates only; never logs secrets."""
import argparse,json,smtplib,ssl,sys
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--secret-file',type=Path,required=True)
a=p.parse_args()
try:
    value=a.secret_file.read_text(encoding='utf-8').strip().replace(' ','')
    if len(value)!=16 or not value.isascii() or not value.isalnum():
        raise ValueError('Invalid private App Password format')
    with smtplib.SMTP('smtp.gmail.com',587,timeout=20) as client:
        client.ehlo();client.starttls(context=ssl.create_default_context());client.ehlo()
        client.login('riskdesksupport@gmail.com',value)
    print(json.dumps({'gmail_starttls_verified':True,'new_production_credential_authenticated':True,'email_sent':False}))
except Exception as error:
    print(json.dumps({'authenticated':False,'error_type':type(error).__name__,'smtp_code':getattr(error,'smtp_code',None),'secret_disclosed':False}))
    sys.exit(1)
