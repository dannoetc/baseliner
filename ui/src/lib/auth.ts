import { STORAGE_KEYS, apiBaseUrl } from './config'

export type Session = {
  apiBaseUrl: string
  adminKey?: string
  tenantId?: string
  /** @deprecated Use tenantId (camelCase). Kept for backward compatibility. */
  tenant_id?: string
  authMode?: 'admin' | 'oidc'
}

function _maybeMigrateApiBaseUrl(stored: string): string {
  const host = window.location.hostname
  const isLocal = host === 'localhost' || host === '127.0.0.1'
  if (isLocal) return stored

  const derived = apiBaseUrl()
  // If derived is still a relative path, don't try to be clever.
  if (!derived.startsWith('http://') && !derived.startsWith('https://')) return stored

  const trimmed = (stored || '').trim()
  if (!trimmed) return trimmed

  // Common legacy values that point at the UI origin (or a /api proxy) instead of the API subdomain.
  if (trimmed === '/api') return derived

  try {
    const curHost = window.location.hostname.replace(/^www\./, '')
    const u = new URL(trimmed, window.location.origin)
    const storedHost = u.hostname.replace(/^www\./, '')

    // If the stored host matches the UI host (non-api), migrate to the api.<host> convention.
    if (storedHost === curHost && !storedHost.startsWith('api.')) {
      return derived
    }
  } catch {
    // ignore
  }

  return trimmed
}

export function loadSession(): Session | null {
  let apiBase = localStorage.getItem(STORAGE_KEYS.apiBaseUrl) || ''
  const adminKey = localStorage.getItem(STORAGE_KEYS.adminKey) || ''
  const tenantId = localStorage.getItem(STORAGE_KEYS.tenantId) || ''
  const authMode = (localStorage.getItem(STORAGE_KEYS.authMode) || '').trim()

  if (apiBase) {
    const migrated = _maybeMigrateApiBaseUrl(apiBase)
    if (migrated && migrated !== apiBase) {
      localStorage.setItem(STORAGE_KEYS.apiBaseUrl, migrated)
      apiBase = migrated
    }
  }

  if (!apiBase) return null
  if (!adminKey && authMode !== 'oidc') return null
  return {
    apiBaseUrl: apiBase,
    adminKey: adminKey || undefined,
    tenantId: tenantId || undefined,
    tenant_id: tenantId || undefined,
    authMode: authMode === 'oidc' ? 'oidc' : 'admin'
  }
}

export function saveSession(s: Session) {
  localStorage.setItem(STORAGE_KEYS.apiBaseUrl, s.apiBaseUrl)
  if (s.adminKey) localStorage.setItem(STORAGE_KEYS.adminKey, s.adminKey)
  else localStorage.removeItem(STORAGE_KEYS.adminKey)
  const tid = s.tenantId ?? s.tenant_id
  if (tid) localStorage.setItem(STORAGE_KEYS.tenantId, tid)
  else localStorage.removeItem(STORAGE_KEYS.tenantId)
  if (s.authMode) localStorage.setItem(STORAGE_KEYS.authMode, s.authMode)
  else localStorage.removeItem(STORAGE_KEYS.authMode)
}

export function clearSession() {
  localStorage.removeItem(STORAGE_KEYS.apiBaseUrl)
  localStorage.removeItem(STORAGE_KEYS.adminKey)
  localStorage.removeItem(STORAGE_KEYS.tenantId)
  localStorage.removeItem(STORAGE_KEYS.authMode)
}
