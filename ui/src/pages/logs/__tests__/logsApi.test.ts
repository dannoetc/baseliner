import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { getLogs, tailLogs } from '../../../api/logs'

const apiFetchMock = vi.hoisted(() => vi.fn())
const fetchMock = vi.hoisted(() => vi.fn())

vi.mock('../../../lib/api', () => ({
  apiFetch: apiFetchMock
}))

vi.mock('../../../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' })
}))

describe('logs api', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    apiFetchMock.mockReset()
    fetchMock.mockReset()
    vi.unstubAllGlobals()
  })

  test('builds query string for getLogs', async () => {
    apiFetchMock.mockResolvedValue({ items: [], limit: 50 })

    await getLogs({
      level: ['info', 'error'],
      limit: 50,
      q: 'failure',
      run_id: 'run-1'
    })

    expect(apiFetchMock).toHaveBeenCalledTimes(1)
    const calledWith = apiFetchMock.mock.calls[0][0] as string
    expect(calledWith).toContain('/api/v1/admin/logs')
    expect(calledWith).toContain('level=info')
    expect(calledWith).toContain('level=error')
    expect(calledWith).toContain('limit=50')
    expect(calledWith).toContain('q=failure')
    expect(calledWith).toContain('run_id=run-1')
  })

  test('tailLogs streams events over authenticated fetch', async () => {
    const encoder = new TextEncoder()
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            'id: evt-1\ndata: {"id":"evt-1","run_id":"run-1","run_item_id":null,"ts":"2026-03-06T03:00:00Z","level":"error","message":"boom","data":{},"device_id":"device-1","correlation_id":"corr-1"}\n\n'
          )
        )
        controller.close()
      }
    })

    fetchMock.mockResolvedValue(
      new Response(stream, {
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' }
      })
    )

    const onEvent = vi.fn()
    const stop = tailLogs({ run_id: 'run-1', pollIntervalMs: 250 }, onEvent)

    await vi.waitFor(() => {
      expect(onEvent).toHaveBeenCalledWith([
        expect.objectContaining({
          id: 'evt-1',
          run_id: 'run-1',
          message: 'boom'
        })
      ])
    })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [calledUrl, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(calledUrl).toContain('/api/v1/admin/logs/tail')
    expect(calledUrl).toContain('run_id=run-1')
    const headers = new Headers(init.headers)
    expect(headers.get('X-Admin-Key')).toBe('key')
    expect(headers.get('X-Tenant-ID')).toBe('tenant-1')
    stop()
  })

  test('tailLogs falls back to polling when stream transport is unavailable', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 200 }))
    apiFetchMock.mockResolvedValue({ items: [], limit: 200 })

    const stop = tailLogs({ pollIntervalMs: 250 }, vi.fn())

    await vi.waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/v1/admin/logs'))
    })

    stop()
  })
})
