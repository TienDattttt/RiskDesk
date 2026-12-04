import type { components } from './generated-api.ts'

export type Schema<K extends keyof components['schemas']> = components['schemas'][K]
export type User = Schema<'UserInfo'>
export type Session = { token: string; expiresAt: number; user: User }
export type RequestOptions = { method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'; body?: unknown; signal?: AbortSignal }
export type RequestData = <T>(path: string, options?: RequestOptions) => Promise<T>

const base = (import.meta.env?.VITE_API_URL ?? '').replace(/\/+$/, '')
const sessionKey = 'riskdesk-session'
export const DRAFT_STORAGE_PREFIX = 'riskdesk:draft:'

export class ApiError extends Error {
  status: number
  requestId: string | null

  constructor(message: string, status: number, requestId: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.requestId = requestId
  }
}

const errors: Record<number, string> = {
  401: 'Thông tin đăng nhập không hợp lệ hoặc phiên đã hết hạn.',
  403: 'Tài khoản hiện tại không có quyền thực hiện thao tác này.',
  404: 'Không tìm thấy dữ liệu yêu cầu.',
  409: 'Dữ liệu đã thay đổi hoặc thao tác bị trùng.',
  422: 'Dữ liệu nhập chưa hợp lệ.',
  429: 'Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.',
  503: 'Dịch vụ dữ liệu đang tạm thời gián đoạn. Hãy thử lại.',
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Đã xảy ra lỗi. Hãy thử lại.'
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
    return 'Mật khẩu phải có ít nhất 8 ký tự và không vượt quá 72 byte UTF-8.'
  }
  if (password.includes('\u0000')) {
    return 'Mật khẩu không được chứa ký tự null.'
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

function formatValidationIssue(item: unknown): string {
  if (typeof item === 'string') return item.trim()
  if (!item || typeof item !== 'object') return ''
  const record = item as {
    msg?: unknown
    message?: unknown
    location?: unknown
    loc?: unknown
    type?: unknown
  }
  if (typeof record.msg === 'string' && record.msg.trim()) return record.msg.trim()
  if (typeof record.message === 'string' && record.message.trim()) return record.message.trim()
  const rawLoc = Array.isArray(record.location) ? record.location : Array.isArray(record.loc) ? record.loc : []
  const fieldLoc = rawLoc
    .filter(seg => seg !== 'body' && seg !== 'query' && seg !== 'path')
    .map(String)
    .join('.')
  const typeText = typeof record.type === 'string' ? record.type.trim() : ''
  if (fieldLoc && typeText) return `${fieldLoc} (${typeText})`
  return fieldLoc || typeText
}

function formatRetryAfter(headerValue: string | null): string {
  if (!headerValue) return ''
  const trimmed = headerValue.trim()
  if (/^\d+$/.test(trimmed)) return `Vui lòng thử lại sau ${trimmed} giây.`
  return ''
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
    throw new ApiError('Không thể kết nối máy chủ. Kiểm tra kết nối rồi thử lại.', 0)
  }

  if (!result.ok) {
    const body = await result.json().catch(() => null)
    const baseMessage = errors[result.status] ?? 'Máy chủ không xử lý được yêu cầu.'
    let message = baseMessage
    if (result.status === 429) {
      const retryHint = formatRetryAfter(result.headers.get('Retry-After'))
      message = retryHint ? `Bạn thao tác quá nhanh. ${retryHint}` : baseMessage
    } else {
      const detail = typeof body?.detail === 'string' && result.status >= 400 && result.status < 500
        ? body.detail.trim()
        : Array.isArray(body?.detail)
          ? body.detail.slice(0, 3).map(formatValidationIssue).filter(Boolean).join(' · ')
          : ''
      if (detail && ![401, 403, 404].includes(result.status)) message = baseMessage + ' ' + detail
    }
    throw new ApiError(message, result.status, result.headers.get('X-Request-ID') ?? body?.request_id ?? null)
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
    if (typeof sessionStorage === 'undefined') return null
    const value = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null') as Session | null
    return value?.token && value.user && value.expiresAt > Date.now() ? value : null
  } catch {
    return null
  }
}

export function saveSession(session: Session | null) {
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
