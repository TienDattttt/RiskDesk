/** Routing policy only; the API remains the authority for permissions and ownership. */
export function routeAccess(role: unknown, path: string): 'account' | 'public' | 'login' | 'allowed' | 'forbidden' {
  if (['/login', '/register', '/activate', '/reset-password', '/forgot-password'].includes(path)) return 'account'
  if (role !== 'viewer' && role !== 'analyst' && role !== 'admin') {
    return path === '/' || path === '/install' ? 'public' : 'login'
  }
  if ((path === '/admin' || path.startsWith('/admin/')) && role !== 'admin') return 'forbidden'
  return 'allowed'
}
