/* Legacy rollback cleanup runs after assets load; preserves sessions and drafts. */
window.addEventListener('load', () => {
  void (async () => {
    if ('serviceWorker' in navigator) {
      for (const registration of await navigator.serviceWorker.getRegistrations()) {
        if (registration.scope === location.origin + '/') await registration.unregister()
      }
    }
    if ('caches' in window) {
      for (const name of await caches.keys()) if (name.startsWith('riskdesk-shell-')) await caches.delete(name)
    }
    window.riskdeskRollbackCleanupComplete = true
  })()
}, {once:true})
