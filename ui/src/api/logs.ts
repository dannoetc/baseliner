import { apiFetch } from '../lib/api'
import { loadSession } from '../lib/auth'

export type LogLevel = 'debug' | 'info' | 'warning' | 'error'

export type LogEvent = {
  id: string
  tenant_id?: string
  run_id: string
  run_item_id: string | null
  ts: string
  level: LogLevel
  message: string
  data: Record<string, unknown>
  device_id?: string | null
  correlation_id?: string | null
}

export type LogEventDetail = LogEvent

export type LogsListResponse = {
  items: LogEvent[]
  limit: number
  next_cursor?: string
}

export type LogsListParams = {
  run_id?: string
  run_item_id?: string
  device_id?: string
  level?: LogLevel[]
  q?: string
  start_ts?: string
  end_ts?: string
  correlation_id?: string
  limit?: number
  cursor?: string
}

export type TailLogsParams = Omit<LogsListParams, 'cursor'> & {
  pollIntervalMs?: number
}

const buildQueryString = (params: Record<string, unknown> = {}) => {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue
    if (Array.isArray(v)) {
      v.forEach((entry) => {
        if (entry !== undefined && entry !== null && entry !== '') {
          qs.append(k, String(entry))
        }
      })
      continue
    }
    qs.set(k, String(v))
  }
  const queryString = qs.toString()
  return queryString ? `?${queryString}` : ''
}

export async function getLogs(params: LogsListParams = {}): Promise<LogsListResponse> {
  return apiFetch<LogsListResponse>(`/api/v1/admin/logs${buildQueryString(params)}`)
}

export async function getLog(id: string): Promise<LogEventDetail> {
  return apiFetch<LogEventDetail>(`/api/v1/admin/logs/${id}`)
}

export function tailLogs(params: TailLogsParams, onEvent: (event: LogEvent[]) => void) {
  let active = true
  let lastSeenTs: string | undefined
  const intervalMs = params.pollIntervalMs ?? 2000

  const poll = async () => {
    if (!active) return
    const resp = await getLogs({
      ...params,
      start_ts: lastSeenTs ?? params.start_ts,
      limit: params.limit ?? 200
    })

    if (resp.items.length) {
      const sorted = [...resp.items].sort((a, b) => (a.ts < b.ts ? -1 : a.ts > b.ts ? 1 : 0))
      const latest = sorted[sorted.length - 1]
      lastSeenTs = latest.ts
      onEvent(sorted)
    }
  }

  poll()
  const handle = window.setInterval(poll, intervalMs)

  return () => {
    active = false
    window.clearInterval(handle)
  }
}

export async function exportLogs(params: LogsListParams = {}): Promise<Blob> {
  const s = loadSession()
  if (!s) throw new Error('Not logged in')
  if (!s.adminKey) throw new Error('Admin key required to export logs')

  const headers = new Headers()
  headers.set('X-Admin-Key', s.adminKey)
  if (s.tenantId) headers.set('X-Tenant-ID', s.tenantId)
  headers.set('Accept', 'application/json')

  const url = `${s.apiBaseUrl.replace(/\/$/, '')}/api/v1/admin/logs/export${buildQueryString(params)}`
  const resp = await fetch(url, { headers, credentials: 'include' })
  if (!resp.ok) {
    throw new Error(`Failed to export logs: ${resp.status}`)
  }
  return resp.blob()
}
