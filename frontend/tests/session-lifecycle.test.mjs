import test from 'node:test'
import assert from 'node:assert/strict'
import { readSession, saveSession, clearUserStorage } from '../src/lib/api.ts'

function storage() {
  const values = new Map()
  return {
    get length() { return values.size },
    key(index) { return [...values.keys()][index] ?? null },
    getItem(key) { return values.get(key) ?? null },
    setItem(key, value) { values.set(key, String(value)) },
    removeItem(key) { values.delete(key) },
    clear() { values.clear() },
  }
}

function environment(run, { ios = false, displayMode = false, local } = {}) {
  const names = ['window', 'navigator', 'sessionStorage', 'localStorage']
  const descriptors = names.map(name => Object.getOwnPropertyDescriptor(globalThis, name))
  const values = [{ matchMedia: () => ({ matches: displayMode }) }, { standalone: ios }, storage(), local ?? storage()]
  names.forEach((name, index) => Object.defineProperty(globalThis, name, { value: values[index], writable: true, configurable: true }))
  try { run() } finally {
    names.forEach((name, index) => {
      if (descriptors[index]) Object.defineProperty(globalThis, name, descriptors[index])
      else delete globalThis[name]
    })
  }
}

const session = () => ({ token: 'synthetic-access', expiresAt: Date.now() + 300_000, user: { id: 60, role: 'analyst' } })

for (const mode of [{ ios: true }, { displayMode: true }]) {
  test(`installed session survives window destruction without extending expiry (${JSON.stringify(mode)})`, () => environment(() => {
    const original = session()
    saveSession(original)
    globalThis.sessionStorage = storage() // A newly opened application window.
    assert.deepEqual(readSession(), original)
    assert.equal(readSession().expiresAt, original.expiresAt)
    assert.equal(localStorage.getItem('riskdesk-pwa-session').includes('password'), false)
  }, mode))
}

test('ordinary browser tabs do not persist or inherit an installed-app token', () => environment(() => {
  localStorage.setItem('riskdesk-pwa-session', JSON.stringify(session()))
  assert.equal(readSession(), null)
  saveSession(session())
  globalThis.sessionStorage = storage()
  assert.equal(readSession(), null)
}))

test('expired durable token is removed and cannot resurrect a stale tab session', () => environment(() => {
  sessionStorage.setItem('riskdesk-session', JSON.stringify(session()))
  localStorage.setItem('riskdesk-pwa-session', JSON.stringify({ ...session(), expiresAt: Date.now() - 1 }))
  assert.equal(readSession(), null)
  assert.equal(localStorage.getItem('riskdesk-pwa-session'), null)
  assert.equal(sessionStorage.getItem('riskdesk-session'), null)
}, { ios: true }))

test('logout/revocation cleanup removes both session stores and drafts, preserving preferences', () => environment(() => {
  saveSession(session())
  sessionStorage.setItem('riskdesk:draft:ratios:60', '{}')
  localStorage.setItem('riskdesk-appearance', 'dark')
  clearUserStorage()
  assert.equal(readSession(), null)
  assert.equal(localStorage.getItem('riskdesk-pwa-session'), null)
  assert.equal(sessionStorage.getItem('riskdesk:draft:ratios:60'), null)
  assert.equal(localStorage.getItem('riskdesk-appearance'), 'dark')
}, { ios: true }))

test('corrupt persisted session fails closed and is cleaned', () => environment(() => {
  localStorage.setItem('riskdesk-pwa-session', '{broken')
  assert.equal(readSession(), null)
  assert.equal(localStorage.getItem('riskdesk-pwa-session'), null)
}, { ios: true }))

test('restricted persistent storage falls back to the active window without crashing', () => environment(() => {
  const original = session()
  saveSession(original)
  assert.deepEqual(readSession(), original)
  clearUserStorage()
  assert.equal(readSession(), null)
}, { ios: true, local: { getItem() { throw Error('denied') }, setItem() { throw Error('denied') }, removeItem() { throw Error('denied') } } }))
