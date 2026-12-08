import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import type { Plugin } from 'vite'

export function pwaBuild(): Plugin {
  return {
    name: 'riskdesk-static-shell',
    apply: 'build',
    enforce: 'post',
    generateBundle: {
      order: 'post',
      handler(_, bundle) {
      const assets = Object.keys(bundle).filter(file=>/\.(?:js|css|woff2?)$/.test(file)).sort()
      const version = createHash('sha256')
      for(const name of Object.keys(bundle).sort()) {
        const file=bundle[name]
        version.update(name).update(file.type==='chunk'?file.code:file.source)
      }
      for(const name of ['manifest.webmanifest','icons/apple-touch-icon.png','icons/icon-192.png','icons/icon-512.png','icons/icon-maskable-512.png']) {
        version.update(name).update(readFileSync(new URL('../../public/'+name,import.meta.url)))
      }
      version.update(readFileSync(new URL('./service-worker.js',import.meta.url)))
      const precache=['/index.html','/manifest.webmanifest','/icons/apple-touch-icon.png','/icons/icon-192.png','/icons/icon-512.png',...assets.map(file=>'/'+file)]
      const source=readFileSync(new URL('./service-worker.js',import.meta.url),'utf8')
        .replaceAll('__BUILD_VERSION__',version.digest('hex').slice(0,16))
        .replace('/*__PRECACHE__*/[]',JSON.stringify(precache))
      this.emitFile({type:'asset',fileName:'sw.js',source})
      },
    },
  }
}
