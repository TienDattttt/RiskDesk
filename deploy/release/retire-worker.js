/* Emergency rollback to legacy frontend. Never touches sessions/drafts or reloads unsaved work. */
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()))
self.addEventListener('activate', event => event.waitUntil((async () => {
  await self.clients.claim()
  for (const name of await caches.keys()) if (name.startsWith('riskdesk-shell-')) await caches.delete(name)
  await self.registration.unregister()
  for (const client of await self.clients.matchAll({type:'window'})) client.postMessage({type:'RISKDESK_WORKER_RETIRED'})
})()))
