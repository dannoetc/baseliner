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
  const runtime = window.__BASELINER__?.API_BASE_URL
  const env = (import.meta as any).env?.VITE_API_BASE_URL
  const fallback = _defaultApiBaseUrlFromWindow()
  return (runtime || env || fallback).replace(/\/$/, '')
}

export const STORAGE_KEYS = {
  apiBaseUrl: 'baseliner.apiBaseUrl',
  adminKey: 'baseliner.adminKey',
  tenantId: 'baseliner.tenantId'
}
