import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ApiError,
  clearDraftStorage,
  clearUserStorage,
  fetchReport,
  readSession,
  request,
  saveSession,
  type RequestData,
  type RequestOptions,
  type Session,
  type User,
} from './api'
import { downloadBlob } from './format'

type SessionValue = {
  session: Session | null
  notice: string
  expiryWarning: string
  setSession: (session: Session | null) => void
  updateUser: (user: User) => void
  logout: (message?: string) => Promise<void>
  api: RequestData
  downloadReport: (id: number) => Promise<void>
}

const Context = createContext<SessionValue | null>(null)
const EXPIRY_WARNING_MS = 5 * 60 * 1000

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, updateSession] = useState(readSession)
  const [notice, updateNotice] = useState('')
  const [expiryWarning, setExpiryWarning] = useState('')
  const sessionRef = useRef(session)
  sessionRef.current = session

  const setSession = useCallback((next: Session | null) => {
    const previous = sessionRef.current
    if (next === null) {
      clearUserStorage()
    } else {
      if (previous && previous.user.id !== next.user.id) clearDraftStorage()
      saveSession(next)
    }
    sessionRef.current = next
    updateSession(next)
    updateNotice('')
    setExpiryWarning('')
  }, [])

  const updateUser = useCallback((user: User) => {
    updateSession(current => {
      if (!current) return null
      const next = { ...current, user }
      saveSession(next)
      sessionRef.current = next
      return next
    })
  }, [])

  const expire = useCallback((token: string) => {
    if (readSession()?.token === token) clearUserStorage()
    updateSession(active => active?.token === token ? null : active)
    setExpiryWarning('')
    updateNotice('Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại để tiếp tục sử dụng.')
  }, [])

  const logout = useCallback(async (message?: string) => {
    const activeToken = sessionRef.current?.token
    // Clear the installed app's durable token before the network request. iOS
    // may terminate this window while the revocation request is still in flight.
    // Reset the ref too, so an earlier /auth/me response cannot save it again.
    clearUserStorage()
    sessionRef.current = null
    updateSession(null)
    setExpiryWarning('')
    updateNotice(message ?? '')
    if (typeof location !== 'undefined') location.hash = '#/'
    try {
      if (activeToken) await request<void>('/api/v1/auth/logout', activeToken, { method: 'POST' })
    } catch {
      // The local session is already gone even if server revocation fails.
    }
  }, [])

  // Verify cached session on initial mount so revoked/changed-password/deactivated users do not linger.
  useEffect(() => {
    const cached = sessionRef.current
    if (!cached) return
    const controller = new AbortController()
    void request<User>('/api/v1/auth/me', cached.token, { signal: controller.signal })
      .then(user => {
        if (controller.signal.aborted) return
        if (sessionRef.current?.token !== cached.token) return
        updateUser(user)
      })
      .catch(error => {
        if (controller.signal.aborted) return
        if (error instanceof ApiError && error.status === 401) {
          expire(cached.token)
        }
      })
    return () => controller.abort()
  }, [expire, updateUser])

  useEffect(() => {
    if (!session) return
    const remaining = session.expiresAt - Date.now()
    const timer = window.setTimeout(() => expire(session.token), Math.max(0, remaining))
    const warningDelay = remaining - EXPIRY_WARNING_MS
    const warningTimer = remaining > 0
      ? window.setTimeout(
          () => setExpiryWarning('Phiên làm việc sắp hết hạn trong vài phút. Hãy lưu công việc đang nhập.'),
          Math.max(0, warningDelay),
        )
      : undefined
    return () => {
      window.clearTimeout(timer)
      if (warningTimer !== undefined) window.clearTimeout(warningTimer)
    }
  }, [expire, session])

  const api = useCallback(async <T,>(path: string, options?: RequestOptions) => {
    try {
      return await request<T>(path, session?.token, options)
    } catch (error) {
      if (session && error instanceof ApiError && error.status === 401 && !options?.signal?.aborted) expire(session.token)
      throw error
    }
  }, [expire, session])

  const downloadReport = useCallback(async (id: number) => {
    if (!session) return
    try {
      const { blob, filename } = await fetchReport(id, session.token)
      downloadBlob(blob, filename)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) expire(session.token)
      throw error
    }
  }, [expire, session])

  return (
    <Context.Provider value={{ session, notice, expiryWarning, setSession, updateUser, logout, api, downloadReport }}>
      {children}
    </Context.Provider>
  )
}

export function useSession() {
  const value = useContext(Context)
  if (!value) throw new Error('SessionProvider is required')
  return value
}
