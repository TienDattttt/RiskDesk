import { spawnSync } from 'node:child_process'
import assert from 'node:assert/strict'

// Optional real Staging path: consume only this test's private captured message.
// The disposable CI environment instead retains its existing test-only token flow.
export function stagingAccountToken(address: string, purpose: 'invite' | 'password_reset'): string {
  assert.equal(process.env.PLAYWRIGHT_BASE_URL, 'https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app')
  assert.match(address, /^(?:e2e-audit-(?:analyst|admin)-[a-f0-9]{8}|e2e-admin-users-[a-f0-9-]{36})@example\.test$/)
  const key = process.env.RISKDESK_STAGING_SSH_KEY
  assert(key)
  const code = `
import email,json,re
from pathlib import Path
address=${JSON.stringify(address)}
route=${JSON.stringify(purpose === 'invite' ? '/activate' : '/reset-password')}
for path in sorted(Path('/app/storage/mail').glob('*.json'),reverse=True):
 item=json.loads(path.read_text())
 if address not in item['recipients']:continue
 message=email.message_from_string(item['message'])
 body=message.get_payload(decode=True).decode(message.get_content_charset() or 'utf-8')
 assert 'https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app' in body
 if route not in body:continue
 print(re.search(r'token=([A-Za-z0-9_-]+)',body).group(1))
 break
else:raise RuntimeError('Own Staging message missing')
`
  const result = spawnSync('ssh', ['-i', key, 'ubuntu@52.77.1.54', 'docker exec -i riskdesk-pwa-stage-smtp-1 python -'], { input: code, encoding: 'utf8', timeout: 30000 })
  assert.equal(result.status, 0, 'Private captured-message lookup failed; output suppressed')
  const token = result.stdout.trim()
  assert(/^[A-Za-z0-9_-]{20,}$/.test(token), 'Invalid captured token')
  return token
}

export function stagingResetToken(address: string): string {
  return stagingAccountToken(address, 'password_reset')
}
