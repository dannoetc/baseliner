function _isLocalhost(hostname: string): boolean {
  return hostname === 'localhost' || hostname === '127.0.0.1'
}

function _defaultApiBaseUrlFromWindow(): string {
  // Local dev typically uses a Vite proxy at /api.
  const { protocol, hostname, port } = window.location
  if (_isLocalhost(hostname)) return '/api'

  const baseHost = hostname.replace(/^www\./, '')
  const apiHost = baseHost.startsWith('api.') ? baseHost : `api.${baseHost}`
  const portPart = port ? `:${port}` : ''
  return `${protocol}//${apiHost}${portPart}`
}

export function apiBaseUrl(): string {
  const runtime = window.__BASELINER__?.API_BASE_URL?.trim()
  const env = import.meta.env.VITE_API_BASE_URL?.trim()

  // If you explicitly set runtime or env, always respect it.
  const chosen = runtime || env || _defaultApiBaseUrlFromWindow()
  return chosen.replace(/\/$/, '')
}

export function defaultTenantId(): string {
  const runtime = window.__BASELINER__?.DEFAULT_TENANT_ID?.trim()
  const env = import.meta.env.VITE_DEFAULT_TENANT_ID?.trim()
  return (runtime || env || '').trim()
}

export const STORAGE_KEYS = {
  apiBaseUrl: 'baseliner.apiBaseUrl',
  adminKey: 'baseliner.adminKey',
  tenantId: 'baseliner.tenantId',
  authMode: 'baseliner.authMode'
}
