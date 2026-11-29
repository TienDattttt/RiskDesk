import { useEffect, useState } from 'react'

export function readRoute() {
  const [path, search = ''] = (location.hash.slice(1) || '/').split('?')
  return { path, params: new URLSearchParams(search) }
}

export function useRoute() {
  const [route, setRoute] = useState(readRoute)
  useEffect(() => {
    const update = () => setRoute(readRoute())
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return route
}

export function getFiscalYear(value: string | null) {
  const year = Number(value)
  return Number.isInteger(year) && year >= 1 && year <= 9999 ? year : undefined
}

export function decodeSegment(value: string) {
  try { return decodeURIComponent(value) } catch { return value }
}
