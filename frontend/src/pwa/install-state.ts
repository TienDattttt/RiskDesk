export type InstallBrowser = 'ios-safari' | 'chromium' | null

export function isStandalone(displayMode: boolean, navigatorStandalone?: boolean): boolean {
  return displayMode || navigatorStandalone === true
}

export function installBrowser(userAgent: string, platform: string, maxTouchPoints: number): InstallBrowser {
  const ios = /iPad|iPhone|iPod/.test(userAgent) || (platform === 'MacIntel' && maxTouchPoints > 1)
  const embedded = /FBAN|FBAV|Instagram|Line\/|MicroMessenger|GSA\/|DuckDuckGo/i.test(userAgent)
  if (embedded) return null
  if (ios) return /Version\/.*Safari\//.test(userAgent) && !/CriOS|FxiOS|EdgiOS|OPiOS/.test(userAgent) ? 'ios-safari' : null
  return /(?:Chrome|Chromium|Edg)\//.test(userAgent) ? 'chromium' : null
}
