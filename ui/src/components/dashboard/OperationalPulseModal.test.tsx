import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import type { ComponentProps } from 'react'
import OperationalPulseModal from './OperationalPulseModal'
import type { DashboardPulseResponse } from '../../lib/api'

vi.mock('react-chartjs-2', () => ({
  Chart: () => <div data-testid="chart-mock" />,
  Line: () => <div data-testid="line-chart-mock" />,
  Doughnut: () => <div data-testid="doughnut-chart-mock" />,
}))

vi.mock('./PulseTrendChart', () => ({
  default: ({ title = 'Trend canvas' }: { title?: string }) => <div>{title}</div>,
}))

afterEach(() => {
  cleanup()
})

const samplePulse: DashboardPulseResponse = {
  window: '24h',
  generated_at: '2026-02-27T18:40:00.000Z',
  bands: [
    {
      key: 'failed_rate',
      label: 'Failed Runs',
      current: 14.2,
      previous: 8.5,
      delta: 5.7,
      unit: '%',
      route: '/logs?tab=runs&run_status=failed',
    },
    {
      key: 'coverage',
      label: 'Coverage',
      current: 91.4,
      previous: 88.1,
      delta: -3.3,
      unit: '%',
      route: '/reports',
    },
  ],
  points: [
    { bucket: '00:00', runs_total: 32, runs_failed: 5, devices_seen: 48 },
    { bucket: '06:00', runs_total: 28, runs_failed: 4, devices_seen: 46 },
    { bucket: '12:00', runs_total: 36, runs_failed: 3, devices_seen: 51 },
  ],
}

const samplePulseNeutralBand: DashboardPulseResponse = {
  ...samplePulse,
  bands: [
    {
      key: 'steady',
      label: 'Steady Signal',
      current: 50,
      previous: 50,
      delta: 0,
      unit: '%',
      route: '/reports',
    },
  ],
}

const renderModal = (overrides: Partial<ComponentProps<typeof OperationalPulseModal>> = {}) => {
  const onClose = vi.fn()
  const onRefresh = vi.fn()
  const onOpenTriage = vi.fn()
  const onWindowChange = vi.fn()

  render(
    <MantineProvider>
      <MemoryRouter>
        <OperationalPulseModal
          opened={true}
          pulseWindow="24h"
          pulseData={samplePulse}
          onClose={onClose}
          onRefresh={onRefresh}
          onOpenTriage={onOpenTriage}
          onWindowChange={onWindowChange}
          {...overrides}
        />
      </MemoryRouter>
    </MantineProvider>,
  )

  return { onClose, onRefresh, onOpenTriage, onWindowChange }
}

describe('OperationalPulseModal', () => {
  test('renders command center sections for pulse data', async () => {
    renderModal()

    expect(await screen.findByText('Command Center')).toBeInTheDocument()
    expect(screen.getByText('Pulse Snapshot')).toBeInTheDocument()
    expect(screen.getByText('Trend canvas')).toBeInTheDocument()
    expect(screen.getByText('Drivers')).toBeInTheDocument()
    expect(screen.getByText('Hotspots')).toBeInTheDocument()
    expect(screen.getByText('Recommended Actions')).toBeInTheDocument()
  })

  test('fires refresh and triage callbacks from footer actions', async () => {
    const user = userEvent.setup()
    const { onRefresh, onOpenTriage } = renderModal()

    await user.click(screen.getByRole('button', { name: 'Refresh pulse' }))
    await user.click(screen.getByRole('button', { name: 'Open Incident Center' }))

    expect(onRefresh).toHaveBeenCalledTimes(1)
    expect(onOpenTriage).toHaveBeenCalledTimes(1)
  })

  test('uses the selected pulse window for failed-run recommended action links', async () => {
    renderModal({
      pulseWindow: '7d',
      pulseData: {
        ...samplePulse,
        window: '7d',
      },
    })

    const failedRunsAction = await screen.findByRole('link', { name: 'Review failed runs' })
    expect(failedRunsAction).toHaveAttribute(
      'href',
      '/logs?tab=runs&run_status=failed&run_time_range=7d',
    )
  })

  test('renders neutral delta without positive sign for unchanged driver bands', async () => {
    renderModal({ pulseData: samplePulseNeutralBand })
    expect(await screen.findByText('0.0%')).toBeInTheDocument()
  })

  test('shows loading state when pulse telemetry is still loading', async () => {
    renderModal({ pulseData: null, loading: true })
    expect(await screen.findByText('Loading pulse telemetry...')).toBeInTheDocument()
  })
})
