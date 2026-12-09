import type { components } from './generated-api.ts'
import { httpErrorText, userErrorText } from './user-messages.ts'

export type Schema<K extends keyof components['schemas']> = components['schemas'][K]
export type User = Schema<'UserInfo'>
export type Session = { token: string; expiresAt: number; user: User }
export type RequestOptions = { method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'; body?: unknown; signal?: AbortSignal }
export type RequestData = <T>(path: string, options?: RequestOptions) => Promise<T>

const base = (import.meta.env?.VITE_API_URL ?? '').replace(/\/+$/, '')
const sessionKey = 'riskdesk-session'
const pwaSessionKey = 'riskdesk-pwa-session'
export const DRAFT_STORAGE_PREFIX = 'riskdesk:draft:'

// Installed applications can be terminated by iOS between visits. Keep their
// existing, bounded access token across launches; ordinary browser tabs remain
// session-scoped. No password or refresh credential is stored here.
function isInstalledApp(): boolean {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return false
  return (navigator as Navigator & { standalone?: boolean }).standalone === true
    || window.matchMedia?.('(display-mode: standalone)').matches === true
}

function clearPwaSession() {
  try {
    if (typeof localStorage !== 'undefined') localStorage.removeItem(pwaSessionKey)
  } catch { /* Storage can be unavailable in restricted contexts. */ }
}

export class ApiError extends Error {
  status: number
  requestId: string | null
  /** Kept for internal diagnosis, never included in rendered copy. */
  diagnostic: unknown

  constructor(message: string, status: number, requestId: string | null = null, diagnostic: unknown = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.requestId = requestId
    this.diagnostic = diagnostic
  }
}

export function errorMessage(error: unknown) {
  return userErrorText(error instanceof Error ? error.message : null)
}

export function validatePasswordInput(password: string): string | null {
  const codepoints = [...password]
  let utf8Bytes: number
  try {
    utf8Bytes = new TextEncoder().encode(password).length
  } catch {
    return 'Mật khẩu chứa ký tự không hợp lệ.'
  }
  if (codepoints.length < 8 || utf8Bytes < 8 || utf8Bytes > 72) {
    return codepoints.length < 8 ? 'Mật khẩu cần ít nhất 8 ký tự.' : 'Mật khẩu quá dài. Hãy rút ngắn, đặc biệt khi dùng ký tự có dấu hoặc biểu tượng.'
  }
  if (password.includes('\u0000')) {
    return 'Mật khẩu chứa ký tự không được hỗ trợ. Hãy nhập lại.'
  }
  if (!password.trim()) {
    return 'Mật khẩu không được chỉ gồm khoảng trắng.'
  }
  if (new Set(codepoints).size < 2) {
    return 'Mật khẩu phải có ít nhất 2 ký tự khác nhau.'
  }
  return null
}

export function clearDraftStorage() {
  try {
    if (typeof sessionStorage === 'undefined') return
    const keys: string[] = []
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const key = sessionStorage.key(i)
      if (key && key.startsWith(DRAFT_STORAGE_PREFIX)) keys.push(key)
    }
    for (const key of keys) sessionStorage.removeItem(key)
  } catch {
    // Storage access can fail in restricted contexts.
  }
}

export function clearUserStorage() {
  clearPwaSession()
  try {
    if (typeof sessionStorage !== 'undefined') sessionStorage.removeItem(sessionKey)
  } catch {
    // Storage access can fail in restricted contexts.
  }
  clearDraftStorage()
}

export function query(values: Record<string, string | number | boolean | undefined | null>) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value != null && value !== '') params.set(key, String(value))
  return params.size ? '?' + params : ''
}

async function response(path: string, token?: string, options: RequestOptions = {}) {
  const headers = new Headers()
  if (token) headers.set('Authorization', 'Bearer ' + token)
  if (options.body !== undefined) headers.set('Content-Type', 'application/json')

  let result: Response
  try {
    result = await fetch(base + path, {
      method: options.method ?? 'GET', headers, signal: options.signal,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new ApiError(httpErrorText(0, null), 0)
  }

  if (!result.ok) {
    const body = await result.json().catch(() => null)
    const message = httpErrorText(result.status, body?.detail, result.headers.get('Retry-After'))
    throw new ApiError(message, result.status, result.headers.get('X-Request-ID') ?? body?.request_id ?? null, body?.detail)
  }
  return result
}

export async function request<T>(path: string, token?: string, options?: RequestOptions): Promise<T> {
  const result = await response(path, token, options)
  if (result.status === 204) return undefined as T
  return result.json() as Promise<T>
}

export async function login(email: string, password: string, signal?: AbortSignal): Promise<Session> {
  try {
    return await authenticate('login', { email, password }, signal)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      throw new ApiError(
        'Email hoặc mật khẩu không đúng, hoặc tài khoản chưa được kích hoạt.',
        error.status,
        error.requestId,
      )
    }
    throw error
  }
}

export async function register(body: Schema<'RegistrationRequest'>, signal?: AbortSignal): Promise<Session> {
  try {
    return await authenticate('register', body, signal)
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      throw new Error('Email này đã được dùng. Hãy đăng nhập hoặc sử dụng email khác.')
    }
    if (error instanceof ApiError && error.status === 403) {
      throw new Error('Tính năng đăng ký hiện đã tắt. Liên hệ quản trị viên để được cấp tài khoản.')
    }
    throw error
  }
}

export function sessionFromTokenResponse(result: Schema<'TokenResponse'>): Session {
  return { token: result.access_token, expiresAt: Date.now() + result.expires_in * 1000, user: result.user_info }
}

async function authenticate(path: 'login' | 'register', body: Schema<'LoginRequest'>, signal?: AbortSignal): Promise<Session> {
  const result = await request<Schema<'TokenResponse'>>('/api/v1/auth/' + path, undefined, { method: 'POST', body, signal })
  return sessionFromTokenResponse(result)
}

export function readSession(): Session | null {
  try {
    let stored: string | null = null
    if (isInstalledApp()) {
      try {
        if (typeof localStorage !== 'undefined') stored = localStorage.getItem(pwaSessionKey)
      } catch { /* Fall back to the current window's session storage. */ }
    }
    if (stored === null && typeof sessionStorage !== 'undefined') stored = sessionStorage.getItem(sessionKey)
    const value = JSON.parse(stored ?? 'null') as Session | null
    if (value?.token && value.user && Number.isFinite(value.expiresAt) && value.expiresAt > Date.now()) return value
    if (stored !== null) clearUserStorage()
    return null
  } catch {
    clearUserStorage()
    return null
  }
}

export function saveSession(session: Session | null) {
  if (!session) clearPwaSession()
  else if (isInstalledApp()) {
    try {
      if (typeof localStorage !== 'undefined') localStorage.setItem(pwaSessionKey, JSON.stringify(session))
    } catch { /* The current window can still retain its session. */ }
  }
  try {
    if (typeof sessionStorage === 'undefined') return
    if (session) sessionStorage.setItem(sessionKey, JSON.stringify(session))
    else sessionStorage.removeItem(sessionKey)
  } catch {
    // The active tab can still use the in-memory session.
  }
}

export async function fetchReport(id: number, token: string) {
  const result = await response('/api/v1/reports/' + id + '/download', token)
  const header = result.headers.get('content-disposition') ?? ''
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)?.[1]
  const plain = /filename="?([^";]+)"?/i.exec(header)?.[1]
  const extension = result.headers.get('content-type')?.includes('pdf') ? 'pdf' : 'xlsx'
  let filename = plain ?? 'bao-cao-' + id + '.' + extension
  if (encoded) {
    try { filename = decodeURIComponent(encoded) } catch { /* Keep the fallback name. */ }
  }
  return { blob: await result.blob(), filename: filename.replace(/[\\/]/g, '_') }
}
