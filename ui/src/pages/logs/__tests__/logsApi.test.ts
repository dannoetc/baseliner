import { afterEach, describe, expect, test, vi } from 'vitest'
import { getLogs } from '../../../api/logs'

const apiFetchMock = vi.hoisted(() => vi.fn())

vi.mock('../../../lib/api', () => ({
  apiFetch: apiFetchMock
}))

vi.mock('../../../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' })
}))

describe('logs api', () => {
  afterEach(() => {
    apiFetchMock.mockReset()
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
})
