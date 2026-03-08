import { render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import { afterEach, describe, expect, test, vi } from 'vitest'
import RunDetailDrawer from './RunDetailDrawer'

const apiFetchMock = vi.fn()

vi.mock('../lib/api', () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
}))

vi.mock('@mantine/notifications', () => ({
  notifications: {
    show: vi.fn(),
  },
}))

afterEach(() => {
  apiFetchMock.mockReset()
})

function renderDrawer() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <RunDetailDrawer
          opened
          onClose={() => {}}
          runId="run-123"
          deviceId="device-123"
          onRetry={async () => {}}
        />
      </MantineProvider>
    </QueryClientProvider>
  )
}

describe('RunDetailDrawer', () => {
  test('renders drift and full-sweep metadata when present', async () => {
    apiFetchMock.mockResolvedValue({
      id: 'run-123',
      status: 'succeeded',
      kind: 'apply',
      started_at: '2026-03-06T01:00:00Z',
      ended_at: '2026-03-06T01:00:10Z',
      agent_version: '1.2.3',
      correlation_id: 'corr-123',
      effective_policy_hash: 'deadbeefdeadbeefdeadbeefdeadbeef',
      validation_mode: 'quick',
      drift_suspected: true,
      last_full_sweep_at: '2026-03-05T22:00:00Z',
      last_observed_state_hash: '0123456789abcdef0123456789abcdef',
      proof_records: [
        {
          proof_record_id: 'proof-1',
          framework: 'CIS-Controls-v8',
          control_id: '4.1',
          control_title: 'Secure configuration process',
          status: 'remediated',
          event_at: '2026-03-06T01:00:10Z',
          exposure_duration_seconds: 720,
        },
      ],
      items: [],
      logs: [],
      summary: {},
      policy_snapshot: {},
    })

    renderDrawer()

    await waitFor(() => {
      expect(screen.getByText('Validation mode')).toBeInTheDocument()
      expect(screen.getByText('quick')).toBeInTheDocument()
      expect(screen.getByText('Drift suspected')).toBeInTheDocument()
      expect(screen.getByText('Yes')).toBeInTheDocument()
      const lastFullSweepLabel = screen.getByText('Last full sweep')
      const lastFullSweepCard = lastFullSweepLabel.parentElement
      expect(lastFullSweepCard).not.toBeNull()
      expect(within(lastFullSweepCard as HTMLElement).getByText(/3\/5\/2026|2026/i)).toBeInTheDocument()
      expect(screen.getByText('State hash')).toBeInTheDocument()
      expect(screen.getByText(/01234567\.\.\.89abcdef/i)).toBeInTheDocument()
      expect(screen.getByText('Proof of Control')).toBeInTheDocument()
      expect(screen.getByText(/CIS-Controls-v8 4.1/)).toBeInTheDocument()
      expect(screen.getByText('12m')).toBeInTheDocument()
    })
  })
})
