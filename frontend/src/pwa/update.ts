/** CSV imports and other in-memory edits can exist outside HTML forms. */
export function confirmUpdate(worker: Pick<ServiceWorker, 'postMessage'>, consent: () => boolean, armReload: () => void) {
  if (!consent()) return
  armReload()
  worker.postMessage({type:'SKIP_WAITING'})
}
