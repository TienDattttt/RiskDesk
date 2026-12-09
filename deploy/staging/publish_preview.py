"""Make exactly the audited Preview URL public; never modify project-wide protection."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json
import os
import re
import time
from pathlib import Path
import urllib.parse
import urllib.request

preview_url = os.environ.get('PWA_PREVIEW_URL', 'https://riskdesk-7ybbeunza-pth-aimy04s-projects.vercel.app')
parsed = urllib.parse.urlsplit(preview_url)
assert parsed.scheme == 'https' and not parsed.username and not parsed.password and not parsed.port
assert parsed.path in ('', '/') and not parsed.query and not parsed.fragment
HOST = parsed.hostname
assert re.fullmatch(r'riskdesk-[a-z0-9]+-pth-aimy04s-projects\.vercel\.app', HOST or '')
API = 'https://idol-convicted-define-blogs.trycloudflare.com'
assert HOST != 'riskdesk-drab.vercel.app'
query = urllib.parse.urlencode({'teamId': os.environ['VERCEL_ORG_ID']})


def vercel(path, body=None):
    req = urllib.request.Request('https://api.vercel.com' + path + '?' + query,
        headers={'Authorization': 'Bearer ' + os.environ['VERCEL_TOKEN'], 'Content-Type': 'application/json'},
        data=None if body is None else json.dumps(body).encode(), method='GET' if body is None else 'PATCH')
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


deployment = vercel('/v13/deployments/' + HOST)
assert deployment['url'] == HOST
assert deployment.get('target') in (None, 'preview'), 'Refuse a Production deployment'
assert deployment['projectId'] == os.environ['VERCEL_PROJECT_ID']
assert deployment['readyState'] == 'READY'
if os.environ.get('PWA_DEPLOY_COMMIT'):
    assert deployment.get('meta', {}).get('pwaBranch') == 'codex/mobile-pwa'
    assert deployment.get('meta', {}).get('pwaCommit') == os.environ['PWA_DEPLOY_COMMIT']
with urllib.request.urlopen('https://' + HOST + '/', timeout=30) as response:
    already_public = urllib.parse.urlsplit(response.url).hostname == HOST
if not already_public:
    vercel('/aliases/' + HOST + '/protection-bypass', {'override': {'scope': 'alias-protection-override', 'action': 'create'}})
# The exception propagates asynchronously to the edge.
for attempt in range(20):
    with urllib.request.urlopen('https://' + HOST + '/', timeout=30) as response:
        if urllib.parse.urlsplit(response.url).hostname == HOST:
            break
    time.sleep(3)
else:
    raise RuntimeError('Preview exception has not propagated; do not claim public access')
checks = []
def open_public(path, mime):
    # Protection exceptions can reach individual static paths at different times.
    for attempt in range(20):
        response = urllib.request.urlopen('https://' + HOST + path, timeout=30)
        if urllib.parse.urlsplit(response.url).hostname == HOST and response.status == 200 and mime in response.headers.get('Content-Type', ''):
            return response
        response.close()
        time.sleep(2)
    raise RuntimeError('Preview static resource is not publicly available with its expected MIME: ' + path)

for path, mime in [('/', 'text/html'), ('/manifest.webmanifest', 'application/manifest+json'), ('/sw.js', 'javascript')]:
    with open_public(path, mime) as response:
        assert urllib.parse.urlsplit(response.url).hostname == HOST, 'Unexpected authentication redirect'
        assert response.status == 200 and mime in response.headers['Content-Type']
        data = response.read().decode()
        if path == '/manifest.webmanifest':
            manifest = json.loads(data)
            assert manifest['display'] == 'standalone' and manifest['start_url'] == '/'
            for icon in manifest['icons']:
                with open_public('/' + icon['src'].lstrip('/'), 'image/png') as image:
                    assert image.status == 200 and 'image/png' in image.headers['Content-Type']
        if path == '/sw.js':
            assert 'no-store' in response.headers.get('Cache-Control', '')
        checks.append({'path': path, 'status': 200, 'mime': response.headers['Content-Type']})
Path('pwa-preview-checks.json').write_text(json.dumps({'preview': 'https://' + HOST, 'api': API,
    'public': True, 'checks': checks}, indent=2))
print('Verified public Preview, standalone manifest, PNG icons, and service worker. Project-wide protection unchanged.')
