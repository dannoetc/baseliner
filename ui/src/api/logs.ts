import { apiFetch } from '../lib/api'
import { clearSession, loadSession } from '../lib/auth'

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
  streamReconnectMs?: number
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

function buildAuthenticatedRequest(path: string, accept: string) {
  const s = loadSession()
  if (!s) throw new Error('Not logged in')

  const headers = new Headers()
  if (s.adminKey) headers.set('X-Admin-Key', s.adminKey)
  if (s.tenantId) headers.set('X-Tenant-ID', s.tenantId)
  headers.set('Accept', accept)

  return {
    headers,
    url: `${s.apiBaseUrl.replace(/\/$/, '')}${path}`
  }
}

function handleUnauthorized() {
  clearSession()
  if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
    window.location.assign('/login')
  }
}

function compareEvents(a: LogEvent, b: LogEvent) {
  if (a.ts !== b.ts) return a.ts < b.ts ? -1 : 1
  return a.id < b.id ? -1 : a.id > b.id ? 1 : 0
}

function parseSseChunk(chunk: string): LogEvent[] {
  const lines = chunk.split(/\r?\n/)
  const dataLines: string[] = []
  for (const line of lines) {
    if (!line || line.startsWith(':')) continue
    if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart())
    }
  }
  if (!dataLines.length) return []
  try {
    const parsed = JSON.parse(dataLines.join('\n')) as LogEvent
    return [parsed]
  } catch {
    return []
  }
}

function drainSseBuffer(buffer: string): { events: LogEvent[]; remainder: string } {
  const chunks = buffer.split(/\r?\n\r?\n/)
  const remainder = chunks.pop() ?? ''
  const events = chunks.flatMap(parseSseChunk)
  return { events, remainder }
}

export function tailLogs(
  params: TailLogsParams,
  onEvent: (event: LogEvent[]) => void,
  onError?: (message: string) => void
) {
  let active = true
  let lastSeenTs: string | undefined
  let lastSeenId: string | undefined
  const intervalMs = params.pollIntervalMs ?? 2000
  const reconnectMs = params.streamReconnectMs ?? 1000
  const controller = new AbortController()
  let pollingHandle: ReturnType<typeof globalThis.setInterval> | null = null
  const baseFilters = {
    run_id: params.run_id,
    run_item_id: params.run_item_id,
    device_id: params.device_id,
    level: params.level,
    q: params.q,
    start_ts: params.start_ts,
    end_ts: params.end_ts,
    correlation_id: params.correlation_id,
    limit: params.limit
  }

  const poll = async () => {
    if (!active) return
    try {
      const resp = await getLogs({
        ...baseFilters,
        start_ts: lastSeenTs ?? params.start_ts,
        limit: params.limit ?? 200
      })

      if (resp.items.length) {
        const sorted = [...resp.items].sort(compareEvents)
        const latest = sorted[sorted.length - 1]
        lastSeenTs = latest.ts
        lastSeenId = latest.id
        onEvent(sorted)
      }
    } catch {
      onError?.('Unable to load live logs.')
    }
  }

  const startPollingFallback = () => {
    if (!active || pollingHandle !== null) return
    poll()
    pollingHandle = globalThis.setInterval(poll, intervalMs)
  }

  const startStreaming = async () => {
    while (active) {
      try {
        const queryString = buildQueryString({
          ...baseFilters,
          start_ts: lastSeenTs ?? params.start_ts,
          after_id: lastSeenId,
          interval_ms: intervalMs,
          limit: undefined
        })
        const { headers, url } = buildAuthenticatedRequest(
          `/api/v1/admin/logs/tail${queryString}`,
          'text/event-stream'
        )
        const resp = await fetch(url, {
          method: 'GET',
          headers,
          credentials: 'include',
          signal: controller.signal
        })

        if (resp.status === 401) {
          handleUnauthorized()
          return
        }
        if (resp.status === 429) {
          onError?.('Live log stream limit reached. Close another stream and retry.')
          return
        }
        if (!resp.ok) {
          throw new Error(`Live log stream failed: ${resp.status}`)
        }
        if (!resp.body) {
          throw new Error('Streaming response body unavailable')
        }

        const reader = resp.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''

        while (active) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          const drained = drainSseBuffer(buffer)
          buffer = drained.remainder
          if (!drained.events.length) continue

          const sorted = [...drained.events].sort(compareEvents)
          const latest = sorted[sorted.length - 1]
          lastSeenTs = latest.ts
          lastSeenId = latest.id
          onEvent(sorted)
        }

        reader.releaseLock()
        if (!active || controller.signal.aborted) return
        await new Promise((resolve) => globalThis.setTimeout(resolve, reconnectMs))
      } catch {
        if (!active || controller.signal.aborted) return
        startPollingFallback()
        return
      }
    }
  }

  void startStreaming()

  return () => {
    active = false
    controller.abort()
    if (pollingHandle !== null) {
      globalThis.clearInterval(pollingHandle)
    }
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
