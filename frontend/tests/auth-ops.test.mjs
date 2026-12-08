import assert from 'node:assert/strict'
import test from 'node:test'
import {
  ApiError,
  clearUserStorage,
  login,
  request,
  validatePasswordInput,
} from '../src/lib/api.ts'
import {
  AUDIT_ACTION_OPTIONS,
  formatAuditAction,
  formatRuleCondition,
} from '../src/components/ops/helpers.ts'
import { parseRatioInputValue } from '../src/lib/number-input.ts'

test('validatePasswordInput enforces Unicode length, UTF-8 byte cap, non-blank, no NUL, and >= 2 distinct chars', () => {
  assert.equal(validatePasswordInput('StrongPass1'), null)
  assert.equal(validatePasswordInput('😀😀😀😀abcd'), null)
  assert.equal(validatePasswordInput('a'.repeat(71) + 'b'), null)

  assert.ok(validatePasswordInput('short1'))
  assert.ok(validatePasswordInput('😀😀😀😀abc')) // 7 Unicode codepoints
  assert.ok(validatePasswordInput('a'.repeat(73))) // 73 bytes
  assert.ok(validatePasswordInput('á'.repeat(37))) // 74 UTF-8 bytes
  assert.ok(validatePasswordInput('        ')) // blank
  assert.ok(validatePasswordInput('aaaaaaaa')) // single distinct char
  assert.ok(validatePasswordInput('abcd\u0000efg')) // NUL byte
})

test('clearUserStorage removes riskdesk-session and all riskdesk:draft:* keys only', () => {
  const store = new Map([
    ['riskdesk-session', '{"token":"t"}'],
    ['riskdesk:draft:ratios:1', '{}'],
    ['riskdesk:draft:statements:1', '{}'],
    ['riskdesk:draft:ratios', '{}'],
    ['unrelated-key', 'keep-me'],
  ])
  const prevStorage = globalThis.sessionStorage
  globalThis.sessionStorage = {
    get length() { return store.size },
    key(index) { return [...store.keys()][index] ?? null },
    getItem(key) { return store.get(key) ?? null },
    setItem(key, value) { store.set(key, value) },
    removeItem(key) { store.delete(key) },
    clear() { store.clear() },
  }
  try {
    clearUserStorage()
    assert.equal(store.has('riskdesk-session'), false)
    assert.equal(store.has('riskdesk:draft:ratios:1'), false)
    assert.equal(store.has('riskdesk:draft:statements:1'), false)
    assert.equal(store.has('riskdesk:draft:ratios'), false)
    assert.equal(store.get('unrelated-key'), 'keep-me')
  } finally {
    globalThis.sessionStorage = prevStorage
  }
})

test('API error parsing handles 429 Retry-After, 422 location/type/string details, and clean login 401', async () => {
  const prevFetch = globalThis.fetch
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Too many requests' }), {
      status: 429,
      headers: { 'Content-Type': 'application/json', 'Retry-After': '45' },
    })
    await assert.rejects(
      () => request('/api/v1/auth/login', undefined, { method: 'POST', body: {} }),
      err => err instanceof ApiError && err.status === 429 && /45/.test(err.message),
    )

    globalThis.fetch = async () => new Response(
      JSON.stringify({ detail: [{ location: ['body', 'new_password'], type: 'value_error' }] }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )
    await assert.rejects(
      () => request('/api/v1/auth/change-password', 'tok', { method: 'POST', body: {} }),
      err => err instanceof ApiError && err.status === 422 && /Mật khẩu mới/.test(err.message) && !/new_password|value_error/.test(err.message),
    )

    globalThis.fetch = async () => new Response(
      JSON.stringify({ detail: ['Email không hợp lệ'] }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )
    await assert.rejects(
      () => request('/api/v1/admin/users', 'tok', { method: 'POST', body: {} }),
      err => err instanceof ApiError && err.status === 422 && /Email không hợp lệ/.test(err.message),
    )

    globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Invalid credentials' }), {
      status: 401,
      headers: { 'Content-Type': 'application/json' },
    })
    await assert.rejects(
      () => login('user@example.com', 'wrongpass'),
      err => err instanceof ApiError && err.status === 401 && !/phiên đã hết hạn/i.test(err.message),
    )
  } finally {
    globalThis.fetch = prevFetch
  }
})

test('formatRuleCondition uses strict > operator matching backend evaluator', () => {
  assert.equal(
    formatRuleCondition({ rule_type: 'score_threshold', config: { threshold: 0.2 } }),
    'Điểm > 0,200',
  )
  assert.equal(
    formatRuleCondition({ rule_type: 'score_change', config: { threshold: 0.1, direction: 'increase' } }),
    'Tăng > 0,100',
  )
  assert.equal(
    formatRuleCondition({ rule_type: 'risk_level_change', config: { transitions: ['low->high', 'low->medium'] } }),
    'Chuyển bậc (Thấp → Cao, Thấp → TB)',
  )
})

test('AUDIT_ACTION_LABELS covers all canonical backend audit codes', () => {
  const canonical = [
    'admin.audit_log.list',
    'admin.model_version.list',
    'admin.model_version.promote',
    'admin.model_version.rollback',
    'admin.user.list',
    'admin.user.create',
    'admin.user.reissue_invite',
    'admin.user.reset_link',
    'admin.user.update',
    'admin.user.delete',
    'admin.user.reactivate',
    'admin.user.provision',
    'admin.job.batch_scoring',
    'admin.job.status',
    'auth.logout',
    'auth.change_password',
    'auth.activate_invite',
    'auth.forgot_password',
    'auth.reset_password',
    'user.update_profile',
    'watchlist.create',
    'watchlist.update',
    'watchlist.delete',
    'watchlist_item.create',
    'watchlist_item.update',
    'watchlist_item.delete',
    'rule.create',
    'rule.update',
    'rule.delete',
    'alert.read',
    'alert.ack',
    'alert.assign',
    'view.create',
    'view.update',
    'view.delete',
    'report.create',
    'report.download',
    'report.delete',
    'bankruptcy.predict',
    'bankruptcy.predict_batch',
    'bankruptcy.delete_assessment',
  ]
  for (const code of canonical) {
    assert.notEqual(formatAuditAction(code), code, `Missing Vietnamese label for ${code}`)
  }
  assert.ok(AUDIT_ACTION_OPTIONS.some(opt => opt.value === 'admin.audit_log.list'))
})

test('parseRatioInputValue uses strict vi-VN parsing and scales percentage metrics accurately', () => {
  assert.equal(parseRatioInputValue('debt_to_assets', '45,5', '%'), 0.455)
  assert.equal(parseRatioInputValue('roa', '-5,25', '%'), -0.0525)
  assert.equal(parseRatioInputValue('current_ratio', '1,5', 'lần'), 1.5)
  assert.equal(parseRatioInputValue('current_ratio', '1.500', 'lần'), 1500)
  // Reject ambiguous English dot decimals
  assert.equal(parseRatioInputValue('current_ratio', '1.50', 'lần'), null)
  assert.equal(parseRatioInputValue('debt_to_assets', '0.500', '%'), null)
  assert.equal(parseRatioInputValue('roa', '', '%'), null)
})
