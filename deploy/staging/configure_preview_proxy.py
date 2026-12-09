"""Configure only the prebuilt Preview frontend, without touching backend/CORS."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json
import os
from pathlib import Path

UPSTREAM = 'https://idol-convicted-define-blogs.trycloudflare.com'


def configure(config, upstream):
    assert upstream == UPSTREAM, 'Refuse any upstream other than the audited Staging origin'
    assert config['version'] == 3
    headers = {'Cache-Control': 'private, no-store', 'CDN-Cache-Control': 'no-store',
               'Vercel-CDN-Cache-Control': 'no-store', 'x-vercel-enable-rewrite-caching': '0'}
    routes = [
        {'src': '^/api/v1/(.*)$', 'dest': upstream + '/api/v1/$1', 'headers': headers},
        {'src': '^/ready$', 'dest': upstream + '/ready', 'headers': headers},
    ]
    return {**config, 'routes': routes + config.get('routes', [])}


if __name__ == '__main__':
    assert os.environ.get('VERCEL_ENV') == 'preview'
    assert os.environ.get('VITE_PREVIEW_API_PROXY') == '1'
    path = Path('.vercel/output/config.json')
    config = configure(json.loads(path.read_text()), os.environ['VITE_PWA_PREVIEW_API_URL'])
    path.write_text(json.dumps(config, indent=2))
    print('Configured uncached Preview-only rewrites to the existing isolated Staging API.')
