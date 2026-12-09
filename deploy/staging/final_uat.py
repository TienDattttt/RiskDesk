"""Sequential real-HTTPS UAT. Run only in the isolated Staging runner.

Reuses smoke_test.py; credentials/tokens never leave this process. Only this run's
synthetic accounts are deactivated. No release-data or scoring-batch mutations.
"""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import contextlib
import io
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

from sqlalchemy import text

namespace = {'__name__': '__staging_smoke__'}
original_open = urllib.request.urlopen
last_request = 0.0


def paced_open(*args, **kwargs):
    global last_request
    time.sleep(max(0.0, 0.9 - (time.monotonic() - last_request)))
    last_request = time.monotonic()
    return original_open(*args, **kwargs)


urllib.request.urlopen = paced_open
extra = []
cleanup = []
failure = None
try:
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(Path('/uat/smoke_test.py').read_text(), 'smoke_test.py', 'exec'), namespace)
    request = namespace['request']
    engine = namespace['engine']
    tokens = namespace['tokens']
    analyst = request('POST', '/api/v1/auth/login', {
        'email': namespace['member']['email'], 'password': namespace['new_password'],
    })['access_token']
    tokens['analyst'] = analyst
    viewer = tokens['viewer']
    options = request('GET', '/api/v1/screening/options', token=analyst)
    year = max(options['years'])
    filters = {'year': year, 'conditions': {}, 'exchange': 'HOSE'}
    for suffix in ['summary', 'distribution', 'movers', 'transitions', 'trend', 'sector-heatmap']:
        request('GET', '/api/v1/portfolio/' + suffix, token=viewer)
    companies = request('GET', '/api/v1/companies?search=FPT', token=analyst)
    assert any(row['ticker'] == 'FPT' for row in companies['items'])
    request('POST', '/api/v1/screening/filter', filters, token=viewer)
    view = request('POST', '/api/v1/screening/views', {'name': 'Final UAT', 'filters': filters}, token=viewer, expected=201)
    request('GET', f"/api/v1/screening/views/{view['id']}/run", token=analyst, expected=404)
    request('GET', f"/api/v1/screening/views/{view['id']}/run", token=viewer)
    request('DELETE', f"/api/v1/screening/views/{view['id']}", token=viewer, expected=204)

    for role in ['analyst', 'viewer']:
        owner = tokens[role]
        other = tokens['viewer' if role == 'analyst' else 'analyst']
        watch = request('POST', '/api/v1/watchlists', {'name': 'Final UAT ' + role}, token=owner, expected=201)
        wid = watch['id']
        request('POST', f'/api/v1/watchlists/{wid}/items', {'ticker': 'FPT'}, token=owner, expected=201)
        request('POST', f'/api/v1/watchlists/{wid}/items', {'ticker': 'FPT'}, token=owner, expected=409)
        rule = request('POST', '/api/v1/alerts/rules', {
            'name': 'Final UAT ' + role, 'rule_type': 'score_threshold',
            'scope': {'watchlist_id': wid}, 'config': {'threshold': 0.6},
        }, token=owner, expected=201)
        request('PATCH', f"/api/v1/alerts/rules/{rule['id']}", {'name': 'Denied'}, token=other, expected=404)
        for route, body in [('/company/FPT', None), (f'/watchlist/{wid}', None), ('/screening', {'filters': filters})]:
            report = request('POST', '/api/v1/reports' + route, body, token=owner, expected=201)
            rid = report['report_id']
            listed = request('GET', '/api/v1/reports', token=owner)
            assert any(row['report_id'] == rid and row['file_available'] for row in listed)
            with engine.connect() as connection:
                assert connection.scalar(text('SELECT COUNT(*) FROM reports r JOIN users u ON u.id=r.generated_by WHERE r.id=:id AND u.email=:email'),
                                         {'id': rid, 'email': namespace['members'][role]['email']}) == 1
            request('GET', report['download_url'], token=other, expected=404)
            request('DELETE', f'/api/v1/reports/{rid}', token=tokens['admin'], expected=404)
            req = urllib.request.Request(namespace['base'] + report['download_url'], headers={'Authorization': 'Bearer ' + owner})
            with paced_open(req, timeout=90) as response:
                raw = response.read()
                assert response.status == 200
                assert response.headers['Cache-Control'] == 'private, no-store'
                assert raw.startswith(b'%PDF-') or raw.startswith(b'PK\x03\x04')
                extra.append({'check': 'real report download', 'role': role, 'bytes': len(raw), 'type': response.headers['Content-Type']})
            request('DELETE', f'/api/v1/reports/{rid}', token=owner, expected=204)
        request('DELETE', f"/api/v1/alerts/rules/{rule['id']}", token=owner, expected=204)
        request('DELETE', f'/api/v1/watchlists/{wid}', token=owner, expected=204)
    for token in tokens.values():
        request('POST', '/api/v1/auth/logout', token=token, expected=204)
        request('GET', '/api/v1/auth/me', token=token, expected=401)
except Exception as exc:
    # Error type only: no response bodies, passwords or bearer tokens in evidence.
    failure = type(exc).__name__
    if isinstance(exc, AssertionError):
        failure += ': ' + str(exc)[:180]
finally:
    engine = namespace.get('engine')
    stamp = namespace.get('stamp')
    if engine is not None and stamp is not None:
        addresses = [f'pwa-smoke-{role}-{stamp}@example.test' for role in ['viewer', 'admin', 'member']]
        with engine.begin() as connection:
            assert connection.scalar(text('SELECT DB_NAME()')) == 'riskdesk_pwa_stage_20261208'
            for address in addresses:
                result = connection.execute(text('UPDATE users SET is_active=0, auth_version=auth_version+1 WHERE email=:email'), {'email': address})
                cleanup.append({'account': address, 'deactivated': result.rowcount})
        engine.dispose()
    urllib.request.urlopen = original_open
    print(json.dumps({'status': 'failed' if failure else 'passed', 'failure': failure,
                      'checks': namespace.get('checks', []), 'extra': extra,
                      'cleanup': cleanup, 'email_delivery': 'capture only; no external SMTP'}))
if failure:
    raise SystemExit(1)
