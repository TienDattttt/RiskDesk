"""Real Staging mail capture regression; never contacts an external SMTP sender."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import email
import json
from pathlib import Path
import re
import secrets
import urllib.error
import urllib.request
from sqlalchemy import text
from app.core.config import get_settings
from app.db.session import create_database_engine

s = get_settings()
assert s.env == 'staging' and s.smtp_host == 'smtp' and not s.smtp_use_tls
expected = 'https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app'
assert s.app_public_url.rstrip('/') == expected
base = 'https://idol-convicted-define-blogs.trycloudflare.com'
engine = create_database_engine(s.database_url)
with engine.connect() as c:
    assert c.scalar(text('SELECT DB_NAME()')) == 'riskdesk_pwa_stage_20261208'
address = 'pwa-final-mail-' + secrets.token_hex(10) + '@example.test'
password = 'Stage-' + secrets.token_urlsafe(20)
checks = []
def request(path, body, status=200):
    req = urllib.request.Request(base + '/api/v1/auth/' + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'}, method='POST')
    try:
        response = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as exc:
        response = exc
    assert response.status == status, 'Unexpected auth response'
    raw = response.read()
    checks.append({'route': path, 'status': response.status})
    return json.loads(raw) if raw else None
try:
    request('register', {'email': address, 'full_name': 'Mail UAT', 'password': password}, 201)
    result = request('forgot-password', {'email': address})
    assert not result.get('debug_reset_token')
    message = None
    for path in sorted(Path('/mail').glob('*.json'), reverse=True):
        item = json.loads(path.read_text())
        if address in item['recipients']:
            message = email.message_from_string(item['message'])
            break
    assert message is not None, 'Captured mail missing'
    body = message.get_payload(decode=True).decode(message.get_content_charset() or 'utf-8')
    assert expected in body, 'Mail link points to wrong Preview'
    token = re.search(r'token=([A-Za-z0-9_-]+)', body).group(1)
    with urllib.request.urlopen(expected, timeout=60) as response:
        assert response.status == 200
    with engine.begin() as c:
        result = c.execute(text("UPDATE account_tokens SET expires_at=DATEADD(second,-1,SYSUTCDATETIME()) WHERE user_id=(SELECT id FROM users WHERE email=:email) AND purpose='password_reset' AND used_at IS NULL"), {'email': address})
        assert result.rowcount == 1
    request('reset-password', {'token': token, 'new_password': 'Stage-' + secrets.token_urlsafe(20)}, 400)
    print(json.dumps({'status': 'passed', 'checks': checks, 'mail_link_preview': expected, 'expired_token_rejected': True, 'external_email_sent': False}))
finally:
    with engine.begin() as c:
        c.execute(text('UPDATE users SET is_active=0,auth_version=auth_version+1 WHERE email=:email'), {'email': address})
    engine.dispose()
