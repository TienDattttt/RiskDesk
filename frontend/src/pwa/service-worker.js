/* Static shell only. User/API data is never cached by this worker. */
const CACHE_PREFIX = 'riskdesk-shell-'
const CACHE = CACHE_PREFIX + '__BUILD_VERSION__'
const PRECACHE = /*__PRECACHE__*/[]
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(PRECACHE)))
})
self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting()
})
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key.startsWith(CACHE_PREFIX) && key !== CACHE) await caches.delete(key)
    await self.clients.claim()
  })())
})
self.addEventListener('fetch', event => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin || request.headers.has('Authorization') || /^\/(api(?:\/|$)|health(?:\/|$)|ready(?:\/|$))/.test(url.pathname)) return
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).catch(async () => {
      const cache = await caches.open(CACHE)
      return await cache.match('/index.html') || Response.error()
    }))
  } else if (PRECACHE.includes(url.pathname) && !url.search) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE)
      return await cache.match(url.pathname) || fetch(request)
    })())
  }
})
