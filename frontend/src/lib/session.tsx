import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, fetchReport, readSession, request, saveSession, type RequestData, type RequestOptions, type Session } from './api'
import { downloadBlob } from './format'

type SessionValue = {
  session: Session | null
  notice: string
  setSession: (session: Session | null) => void
  api: RequestData
  downloadReport: (id: number) => Promise<void>
}

const Context = createContext<SessionValue | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, updateSession] = useState(readSession)
  const [notice, updateNotice] = useState('')

  const setSession = useCallback((next: Session | null) => {
    saveSession(next)
    updateSession(next)
    updateNotice('')
  }, [])

  const expire = useCallback((token: string) => {
    if (readSession()?.token === token) saveSession(null)
    updateSession(active => active?.token === token ? null : active)
    updateNotice('Phiên đăng nhập đã hết hạn. Đăng nhập lại để mở dữ liệu thật.')
  }, [])

  useEffect(() => {
    if (!session) return
    const timer = window.setTimeout(() => expire(session.token), Math.max(0, session.expiresAt - Date.now()))
    return () => window.clearTimeout(timer)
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

  return <Context.Provider value={{ session, notice, setSession, api, downloadReport }}>{children}</Context.Provider>
}

export function useSession() {
  const value = useContext(Context)
  if (!value) throw new Error('SessionProvider is required')
  return value
}
