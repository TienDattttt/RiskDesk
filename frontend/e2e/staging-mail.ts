import { spawnSync } from 'node:child_process'
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'

const ownRecipient = /^(?:e2e-audit-(?:analyst|admin)-[a-f0-9]{8}|e2e-admin-users-[a-f0-9-]{36})@example\.test$/
const pinnedPreview = 'https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app'

export function capturedMailAvailable() {
  return Boolean(process.env.MAIL_CAPTURE_ROOT || process.env.RISKDESK_MAIL_CAPTURE_CONTAINER || process.env.RISKDESK_STAGING_SSH_KEY)
}

function privateMailSecret(address: string, purpose: 'invite' | 'password_reset' | 'password_change', after = 0): string {
  assert(ownRecipient.test(address), 'Captured mail is restricted to this suite’s synthetic recipients')
  const base = new URL(process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:8080')
  let result
  const parameters = JSON.stringify({ address, purpose, after: after / 1000 })
  if (process.env.RISKDESK_STAGING_SSH_KEY) {
    const approvedOrigin = process.env.RISKDESK_STAGING_PREVIEW_ORIGIN || pinnedPreview
    const approved = new URL(approvedOrigin)
    assert(approved.protocol === 'https:' && /^[a-z0-9-]+\.vercel\.app$/.test(approved.hostname) && approved.origin === approvedOrigin)
    assert.equal(base.origin, approvedOrigin, 'Staging capture requires the explicitly approved Preview origin')
    // This SSH capability is the existing approved isolated Staging host only.
    // Only a matching synthetic recipient/purpose is read; output stays in memory.
    const code = `
import email,json,re,time
from email import policy
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
params=json.loads(${JSON.stringify(parameters)})
root=Path('/app/storage/mail')
assert not root.is_symlink()
deadline=time.monotonic()+15
while time.monotonic()<deadline:
 for path in sorted(root.glob('*.json'),reverse=True):
  if path.is_symlink() or path.stat().st_mtime<params['after']:continue
  try:item=json.loads(path.read_text(encoding='utf-8'))
  except (OSError,ValueError):continue
  if item.get('recipients') != [params['address']]:continue
  message=email.message_from_string(item['message'],policy=policy.default)
  part=message.get_body(preferencelist=('plain',))
  body=part.get_content() if part else message.get_content()
  if params['purpose']=='invite':
   for link in re.findall(r'https?://[^\\s]+',body):
    parsed=urlsplit(link)
    if parsed.scheme+'://'+parsed.netloc != ${JSON.stringify(approvedOrigin)}:continue
    fragment=urlsplit(parsed.fragment)
    if fragment.path!='/activate':continue
    token=parse_qs(fragment.query).get('token')
    if token:print(token[0]);raise SystemExit(0)
  elif message.get('X-RiskDesk-Purpose')==params['purpose']:
   matches=re.findall(r'(?<![0-9])[0-9]{6}(?![0-9])',body)
   if len(matches)==1:print(matches[0]);raise SystemExit(0)
 time.sleep(.1)
raise SystemExit(2)
`
    result = spawnSync('ssh', ['-o', 'BatchMode=yes', '-i', process.env.RISKDESK_STAGING_SSH_KEY, 'ubuntu@52.77.1.54', 'docker exec -i riskdesk-pwa-stage-smtp-1 python -'], { input: code, encoding: 'utf8', timeout: 25000, maxBuffer: 4096 })
  } else {
    assert(base.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]', 'web'].includes(base.hostname), 'CI capture requires the disposable local stack')
    assert.equal(process.env.MAIL_CAPTURE_ROOT, '/tmp/riskdesk-mail', 'CI capture requires the private test volume')
    const container = process.env.RISKDESK_MAIL_CAPTURE_CONTAINER
    const helperRoot = container ? '/workspace/backend/tests' : fileURLToPath(new URL('../../backend/tests', import.meta.url))
    const code = `
import json,os,sys
from pathlib import Path
params=json.loads(sys.stdin.read())
root=Path(os.environ['MAIL_CAPTURE_ROOT'])
assert os.environ.get('ENV')=='test' and root==Path('/tmp/riskdesk-mail') and not root.is_symlink()
sys.path.insert(0,${JSON.stringify(helperRoot)})
from otp_mail_capture import captured_invite,captured_otp
if params['purpose']=='invite':
 secret=captured_invite({},params['address'],after=params['after'])
else:
 secret=captured_otp(params['address'],after=params['after'],purpose=params['purpose'])
print(secret)
`
    if (container) {
      assert(/^[a-f0-9]{12,64}$/.test(container), 'Expected the disposable runner container ID')
      result = spawnSync('docker', ['exec', '-i', container, 'python', '-c', code], { input: parameters, encoding: 'utf8', timeout: 25000, maxBuffer: 4096 })
    } else {
      result = spawnSync(process.env.PYTHON || 'python', ['-c', code], { input: parameters, encoding: 'utf8', timeout: 25000, maxBuffer: 4096 })
    }
  }
  assert(result.status === 0, 'Private synthetic message lookup failed; message and process output suppressed')
  const secret = result.stdout.trim()
  assert(purpose === 'invite' ? /^[A-Za-z0-9_-]{20,255}$/.test(secret) : /^[0-9]{6}$/.test(secret), 'Invalid private captured credential')
  return secret
}

export function stagingAccountToken(address: string, purpose: 'invite'): string {
  return privateMailSecret(address, purpose)
}

export async function stagingPasswordOtp(address: string, purpose: 'password_reset' | 'password_change', after: number): Promise<string> {
  return privateMailSecret(address, purpose, after)
}
