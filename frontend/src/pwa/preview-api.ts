/** Fail the preview build rather than silently sending test writes to production. */
export function previewApi(value: string | undefined, production: string | undefined): string {
  if (!value) throw new Error('Set VITE_PWA_PREVIEW_API_URL to an isolated HTTPS backend before deploying the PWA preview.')
  const url=new URL(value)
  const official=production ? new URL(production) : undefined
  const hostname=(u:URL)=>u.hostname.toLowerCase().replace(/\.+$/, '')
  const sameOrigin=official && url.protocol===official.protocol && hostname(url)===hostname(official) && url.port===official.port
  if(url.protocol!=='https:'||url.username||url.password||url.search||url.hash||url.pathname!=='/' || sameOrigin) {
    throw new Error('PWA preview API must be an isolated HTTPS origin without credentials, query parameters or a path.')
  }
  return url.origin
}

/** Preview-only same-origin rewrites keep Staging CORS/configuration untouched. */
export function previewClientApi(environment:string|undefined, value:string|undefined, production:string|undefined, proxy:string|undefined):string|undefined {
  if (environment !== 'preview') return undefined
  const isolated = previewApi(value, production)
  return proxy === '1' ? '' : isolated
}
