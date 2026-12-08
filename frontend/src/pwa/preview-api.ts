/** Fail the preview build rather than silently sending test writes to production. */
export function previewApi(value: string | undefined, production: string | undefined): string {
  if (!value) throw new Error('Set VITE_PWA_PREVIEW_API_URL to an isolated HTTPS backend before deploying the PWA preview.')
  const url=new URL(value)
  if(url.protocol!=='https:'||url.username||url.password||url.search||url.hash||url.pathname!=='/' || (production && url.origin===new URL(production).origin)) {
    throw new Error('PWA preview API must be an isolated HTTPS origin without credentials, query parameters or a path.')
  }
  return url.origin
}
