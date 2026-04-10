// @ts-nocheck
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import DashboardPage from './DashboardPage'

vi.mock('react-chartjs-2', () => ({
  Chart: () => <div data-testid="chart-mock" />,
  Line: () => <div data-testid="line-chart-mock" />,
  Doughnut: () => <div data-testid="doughnut-chart-mock" />,
}))

const apiMocks = vi.hoisted(() => ({
  listRuns: vi.fn(),
  listIncidentCenterIncidents: vi.fn(),
  getDashboardPulse: vi.fn(),
  fetchDevicesWithFallback: vi.fn(),
}))

vi.mock('../lib/api', () => ({
  DEFAULT_DEVICE_LIMIT: 50,
  fetchDevicesWithFallback: apiMocks.fetchDevicesWithFallback,
  api: {
    listRuns: apiMocks.listRuns,
    listIncidentCenterIncidents: apiMocks.listIncidentCenterIncidents,
    getDashboardPulse: apiMocks.getDashboardPulse,
  },
}))

vi.mock('./logs/RunDetailModal', () => ({
  default: () => null,
}))

vi.mock('../components/dashboard/PulseTrendChart', () => ({
  default: ({ title = 'Pulse pattern' }: { title?: string }) => <div>{title}</div>,
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function renderPage() {
  render(
    <MantineProvider>
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    </MantineProvider>,
  )
}

describe('DashboardPage', () => {
  test('keeps the stylized gradient rim for dashboard cards', () => {
    const stylesheet = readFileSync(resolve(process.cwd(), 'src/pages/DashboardPage.module.css'), 'utf8')

    expect(stylesheet).toContain('.glassCard::before')
    expect(stylesheet).toContain('linear-gradient(135deg')
    expect(stylesheet).toContain('-webkit-mask-composite: xor')
    expect(stylesheet).toContain('mask-composite: exclude')
  })

  test('uses one Incident Center CTA and a graph-led pulse summary', async () => {
    apiMocks.fetchDevicesWithFallback.mockResolvedValue({
      items: [
        {
          id: 'device-1',
          hostname: 'DBCHECK-LT-01',
          last_seen_at: '2026-03-10T01:00:00.000Z',
          health: { status: 'warning', stale: true, reason: 'Awaiting sweep' },
        },
      ],
    })
    apiMocks.listRuns.mockResolvedValue({
      items: [
        {
          id: 'run-1',
          device_id: 'device-1',
          device_hostname: 'DBCHECK-LT-01',
          status: 'failed',
          started_at: '2026-03-10T00:10:00.000Z',
          ended_at: '2026-03-10T00:15:00.000Z',
          kind: 'one_off',
        },
      ],
    })
    apiMocks.listIncidentCenterIncidents.mockResolvedValue({
      items: [
        {
          incident_id: 'incident-1',
          incident_key: 'device-health:1',
          incident_type: 'device_health',
          incident_class: 'device_health',
          state: 'new',
          severity: 'Critical',
          priority_score: 128,
          confidence_score: 86,
          title: 'Command runner stalled',
          detail: 'One endpoint has not completed a required run.',
          entity: { device_id: 'device-1', hostname: 'DBCHECK-LT-01' },
          evidence: { event_ts: '2026-03-10T00:10:00.000Z', failed_runs_24h: 2 },
          workflow: { status: 'open' },
        },
      ],
      summary: { critical: 1, open: 1 },
    })
    apiMocks.getDashboardPulse.mockResolvedValue({
      window: '24h',
      generated_at: '2026-03-10T01:10:00.000Z',
      bands: [
        {
          key: 'failure-rate',
          label: 'Failure rate',
          current: 14.2,
          previous: 8.4,
          delta: 5.8,
          unit: '%',
          route: '/logs?tab=runs&run_status=failed',
        },
      ],
      points: [
        { bucket: '2026-03-10T00:00:00.000Z', runs_total: 21, runs_failed: 2, devices_seen: 17 },
        { bucket: '2026-03-10T04:00:00.000Z', runs_total: 25, runs_failed: 4, devices_seen: 18 },
        { bucket: '2026-03-10T08:00:00.000Z', runs_total: 19, runs_failed: 1, devices_seen: 16 },
      ],
    })

    renderPage()

    expect(await screen.findByText('Triage Stream')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /^Console$/i })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /^Incidents$/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Open incident center/i })).not.toBeInTheDocument()
    expect(screen.getByText('Operational Pulse')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Command runner stalled/i })).toBeInTheDocument()
  })
})
