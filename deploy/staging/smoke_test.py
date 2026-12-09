"""Small HTTPS smoke test; creates fixtures exclusively in the verified staging DB."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import email
import json
import os
from pathlib import Path
import re
import secrets
from time import time
import urllib.error
import urllib.request

from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import create_database_engine
from app.modules.users.models import User

settings = get_settings()
assert settings.env == 'staging'
assert 'riskdesk_pwa_stage_20261208' in settings.database_url
base = os.environ['STAGING_API_URL'].rstrip('/')
assert base == 'https://idol-convicted-define-blogs.trycloudflare.com', 'Refuse any API origin other than the audited Staging endpoint'
engine = create_database_engine(settings.database_url)
with engine.connect() as connection:
    assert connection.scalar(text('SELECT DB_NAME()')) == 'riskdesk_pwa_stage_20261208'
checks = []


def request(method, path, body=None, token=None, expected=200, headers=None):
    hdr = dict(headers or {})
    if token:
        hdr['Authorization'] = 'Bearer ' + token
    if body is not None:
        hdr['Content-Type'] = 'application/json'
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=hdr, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=90)
    except urllib.error.HTTPError as exc:
        response = exc
    raw = response.read()
    assert response.status in ([expected] if isinstance(expected, int) else expected), f'{method} {path}: {response.status}, expected {expected}'
    checks.append({'method': method, 'path': path, 'status': response.status})
    return json.loads(raw) if raw else None


password = 'Stage-' + secrets.token_urlsafe(20)
stamp = str(int(time()))
members = {}
for role in ['viewer', 'admin']:
    address = f'pwa-smoke-{role}-{stamp}@example.test'
    with Session(engine) as session, session.begin():
        user = User(email=address, full_name='Staging smoke ' + role, role=role, hashed_password=hash_password(password))
        session.add(user)
    members[role] = {'email': address, 'password': password}

request('GET', '/ready')
request('GET', '/api/v1/public/overview')
for path in ['/api/v1/companies', '/api/v1/watchlists', '/api/v1/alerts', '/api/v1/admin/users', '/api/v1/inference/model-info']:
    request('GET', path, expected=401)
request('POST', '/api/v1/auth/register', {'email': f'no-escalation-{stamp}@example.test', 'full_name': 'Stage rejected', 'password': password, 'role': 'admin'}, expected=422)
member = {'email': f'pwa-smoke-member-{stamp}@example.test', 'full_name': 'Staging smoke member', 'password': password}
registered = request('POST', '/api/v1/auth/register', member, expected=201)
assert registered['user_info']['role'] == 'analyst'
members['analyst'] = {'email': member['email'], 'password': password}
tokens = {}
for role, credentials in members.items():
    result = request('POST', '/api/v1/auth/login', credentials)
    assert result['user_info']['role'] == role
    tokens[role] = result['access_token']
    request('GET', '/api/v1/auth/me', token=tokens[role])
    request('GET', '/api/v1/admin/users', token=tokens[role], expected=200 if role == 'admin' else 403)
    request('GET', '/api/v1/alerts', token=tokens[role])
    request('GET', '/api/v1/watchlists', token=tokens[role])

token = tokens['analyst']
companies = request('GET', '/api/v1/companies?page_size=1', token=token)
ticker = companies['items'][0]['ticker']
for suffix in ['', '/score-history', '/score-breakdown', '/financial-trend?metric=net_margin', '/peers']:
    request('GET', '/api/v1/companies/' + ticker + suffix, token=token)
watchlist = request('POST', '/api/v1/watchlists', {'name': 'HTTPS smoke ' + stamp}, token=token, expected=201)
wid = str(watchlist['id'])
request('POST', '/api/v1/watchlists/' + wid + '/items', {'ticker': ticker}, token=token, expected=201)
request('GET', '/api/v1/watchlists/' + wid, token=tokens['viewer'], expected=[403, 404])
request('DELETE', '/api/v1/watchlists/' + wid, token=tokens['viewer'], expected=[403, 404])
request('DELETE', '/api/v1/watchlists/' + wid, token=token, expected=204)
rule = request('POST', '/api/v1/alerts/rules', {'name': 'HTTPS smoke ' + stamp, 'rule_type': 'score_threshold', 'config': {'threshold': 0.6}}, token=token, expected=201)
request('DELETE', '/api/v1/alerts/rules/' + str(rule['id']), token=tokens['viewer'], expected=[403, 404])
request('DELETE', '/api/v1/alerts/rules/' + str(rule['id']), token=token, expected=204)
for role in ['analyst', 'viewer']:
    model = request('GET', '/api/v1/inference/model-info', token=tokens[role])
    request('POST', '/api/v1/inference/predict', {'features': {name: 0.0 for name in model['feature_names']}}, token=tokens[role])
    example = json.loads(Path('/app/release/bankruptcy/examples.json').read_text())[0]
    result = request('POST', '/api/v1/bankruptcy/predict', {'features': example['features'], 'report_year': example['report_year'], 'display_name': 'HTTPS smoke ' + stamp}, token=tokens[role])
    aid = str(result['assessment_id'])
    other = tokens['viewer' if role == 'analyst' else 'analyst']
    request('GET', '/api/v1/bankruptcy/assessments/' + aid, token=other, expected=[403, 404])
    request('DELETE', '/api/v1/bankruptcy/assessments/' + aid, token=tokens[role], expected=204)

forgot = request('POST', '/api/v1/auth/forgot-password', {'email': member['email']})
assert not forgot.get('debug_reset_token')
mail = None
for path in sorted(Path('/mail').glob('*.json'), reverse=True):
    item = json.loads(path.read_text())
    if member['email'] in item['recipients']:
        mail = email.message_from_string(item['message'])
        break
assert mail is not None, 'SMTP capture missing'
body = mail.get_payload(decode=True).decode(mail.get_content_charset() or 'utf-8')
reset_token = re.search(r'token=([A-Za-z0-9_-]+)', body).group(1)
new_password = 'Stage-reset-' + secrets.token_urlsafe(20)
request('POST', '/api/v1/auth/reset-password', {'token': reset_token, 'new_password': new_password}, expected=204)
request('GET', '/api/v1/auth/me', token=token, expected=401)
request('POST', '/api/v1/auth/reset-password', {'token': reset_token, 'new_password': password}, expected=[400, 401, 422])
fresh = request('POST', '/api/v1/auth/login', {'email': member['email'], 'password': new_password})
request('POST', '/api/v1/auth/logout', token=fresh['access_token'], expected=204)
request('GET', '/api/v1/auth/me', token=fresh['access_token'], expected=401)
engine.dispose()
print(json.dumps({'passed': len(checks), 'api': base, 'smtp': 'private capture; reset token consumed once', 'checks': checks}))
