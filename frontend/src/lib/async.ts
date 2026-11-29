import { useEffect, useRef, useState } from 'react'
import { errorMessage } from './api'

type LoadState<T> = { data: T | null; loading: boolean; error: unknown }

export function useLoad<T>(key: string, load: (signal: AbortSignal) => Promise<T>) {
  const loadRef = useRef(load)
  loadRef.current = load
  const [revision, setRevision] = useState(0)
  const [state, setState] = useState<LoadState<T> & { key: string }>({ key, data: null, loading: true, error: null })

  useEffect(() => {
    const controller = new AbortController()
    setState(old => ({ key, data: old.key === key ? old.data : null, loading: true, error: null }))
    Promise.resolve().then(() => {
      if (controller.signal.aborted) return undefined
      return loadRef.current(controller.signal)
    }).then(
      data => { if (!controller.signal.aborted) setState({ key, data: data as T, loading: false, error: null }) },
      error => { if (!controller.signal.aborted) setState({ key, data: null, loading: false, error }) },
    )
    return () => controller.abort()
  }, [key, revision])

  return {
    data: state.key === key ? state.data : null,
    error: state.key === key ? state.error : null,
    loading: state.key !== key || state.loading,
    reload: () => setRevision(value => value + 1),
    update: (transform: (data: T) => T) => setState(current => current.key === key && current.data !== null
      ? { ...current, data: transform(current.data) } : current),
  }
}

export function useTask() {
  const running = useRef(false)
  const [state, setState] = useState({ busy: false, error: '', success: '' })

  async function run(task: () => Promise<void>, success = '') {
    if (running.current) return
    running.current = true
    setState({ busy: true, error: '', success: '' })
    try {
      await task()
      setState({ busy: false, error: '', success })
    } catch (error) {
      setState({ busy: false, error: errorMessage(error), success: '' })
    } finally {
      running.current = false
    }
  }

  return { ...state, run }
}
