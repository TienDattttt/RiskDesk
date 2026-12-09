import { useEffect, useState } from 'react'
import { installBrowser, isStandalone } from './install-state'

function readState() {
  const standalone = isStandalone(window.matchMedia('(display-mode: standalone)').matches,
    (navigator as Navigator & {standalone?:boolean}).standalone)
  const browser = installBrowser(navigator.userAgent, navigator.platform, navigator.maxTouchPoints)
  return {standalone, browser, canInstall: !standalone && browser !== null}
}

export function useInstallAvailability() {
  const [state, setState] = useState(readState)
  useEffect(() => {
    const media = window.matchMedia('(display-mode: standalone)')
    const update = () => setState(readState())
    media.addEventListener('change', update)
    window.addEventListener('pageshow', update)
    document.addEventListener('visibilitychange', update)
    update()
    return () => {
      media.removeEventListener('change', update)
      window.removeEventListener('pageshow', update)
      document.removeEventListener('visibilitychange', update)
    }
  }, [])
  return state
}
