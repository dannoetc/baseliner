// @vitest-environment jsdom

import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import WorkflowsPanel from './WorkflowsPanel'
import * as adminApi from '../../lib/adminApi'

vi.mock('../../lib/adminApi', async () => {
  const actual = await vi.importActual<typeof import('../../lib/adminApi')>('../../lib/adminApi')
  return {
    ...actual,
    getUpdatesSummary: vi.fn(),
    listUpdateApprovals: vi.fn(),
    putUpdateApproval: vi.fn(),
    listAutomationSchedules: vi.fn(),
    createAutomationSchedule: vi.fn(),
    updateAutomationSchedule: vi.fn(),
    deleteAutomationSchedule: vi.fn(),
  }
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function primeBaseMocks() {
  vi.mocked(adminApi.getUpdatesSummary).mockResolvedValue({
    total_available: 0,
    winget_available: 0,
    windows_update_available: 0,
    reboot_required_devices: 0,
    approved_scopes: 1,
    paused_scopes: 0,
    intune_open_insights: 0,
    stale_offer_count: 0,
    stale_device_count: 0,
    aging_offer_count: 0,
  })
  vi.mocked(adminApi.listUpdateApprovals).mockResolvedValue([])
  vi.mocked(adminApi.putUpdateApproval).mockResolvedValue({
    id: 'approval-1',
    tenant_id: 'tenant-1',
    scope_type: 'tenant',
    scope_id: null,
    status: 'approved',
    sources: ['winget'],
    windows_classifications: ['security'],
    reboot_policy: 'defer',
    approval_required: true,
    reason: null,
    created_by: 'tester',
    approved_at: '2026-04-02T12:00:00Z',
    paused_at: null,
    created_at: '2026-04-02T12:00:00Z',
    updated_at: '2026-04-02T12:00:00Z',
  })
}

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <MantineProvider>
        <WorkflowsPanel tenantId="tenant-1" />
      </MantineProvider>
    </QueryClientProvider>
  )
}

describe('WorkflowsPanel', () => {
  test(
    'updates an existing schedule from the workflows surface',
    async () => {
    primeBaseMocks()
    vi.mocked(adminApi.listAutomationSchedules).mockResolvedValue([
      {
        id: 'sched-1',
        tenant_id: 'tenant-1',
        name: 'Nightly scan',
        action_type: 'update_scan',
        scope_type: 'tenant',
        scope_id: null,
        interval_seconds: 3600,
        timezone: 'UTC',
        jitter_seconds: 0,
        enabled: true,
        payload_json: {
          sources: ['winget'],
          windows_classifications: ['security'],
          reboot_policy: 'defer',
        },
        next_run_at: '2026-04-02T13:00:00Z',
        last_run_at: null,
        created_at: '2026-04-02T12:00:00Z',
        updated_at: '2026-04-02T12:00:00Z',
      },
    ])
    vi.mocked(adminApi.updateAutomationSchedule).mockResolvedValue({
      id: 'sched-1',
      tenant_id: 'tenant-1',
      name: 'Nightly scan (updated)',
      action_type: 'update_scan',
      scope_type: 'tenant',
      scope_id: null,
      interval_seconds: 7200,
      timezone: 'UTC',
      jitter_seconds: 0,
      enabled: false,
      payload_json: {
        sources: ['windows_update'],
        windows_classifications: ['quality'],
        reboot_policy: 'allow',
      },
      next_run_at: '2026-04-02T14:00:00Z',
      last_run_at: null,
      created_at: '2026-04-02T12:00:00Z',
      updated_at: '2026-04-02T12:05:00Z',
    })

    renderPanel()

    await screen.findByText('Nightly scan')
      await userEvent.click(screen.getByRole('button', { name: 'Edit Nightly scan' }))
      await screen.findByText('Editing existing schedule')

      const nameInput = screen.getByLabelText('Name')
      await userEvent.clear(nameInput)
      await userEvent.type(nameInput, 'Nightly scan (updated)')

      const intervalInput = screen.getByLabelText('Interval (seconds)')
      await userEvent.clear(intervalInput)
      await userEvent.type(intervalInput, '7200')

      await userEvent.click(screen.getByLabelText('Schedule enabled'))
      await userEvent.click(screen.getAllByLabelText('winget')[1])
      await userEvent.click(screen.getAllByLabelText('Windows Update')[1])
      await userEvent.click(screen.getAllByLabelText('Security')[1])
      await userEvent.click(screen.getAllByLabelText('Quality')[1])
      await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))

      await waitFor(() => {
        expect(adminApi.updateAutomationSchedule).toHaveBeenCalledWith('tenant-1', 'sched-1', {
          name: 'Nightly scan (updated)',
          interval_seconds: 7200,
          enabled: false,
          payload_json: {
            sources: ['windows_update'],
            windows_classifications: ['quality'],
            reboot_policy: 'defer',
          },
        })
      })
    },
    10000
  )

  test('deletes a schedule from the workflows surface', async () => {
    primeBaseMocks()
    vi.mocked(adminApi.listAutomationSchedules).mockResolvedValue([
      {
        id: 'sched-delete',
        tenant_id: 'tenant-1',
        name: 'Old scan',
        action_type: 'update_scan',
        scope_type: 'tenant',
        scope_id: null,
        interval_seconds: 3600,
        timezone: 'UTC',
        jitter_seconds: 0,
        enabled: true,
        payload_json: {},
        next_run_at: null,
        last_run_at: null,
        created_at: '2026-04-02T12:00:00Z',
        updated_at: '2026-04-02T12:00:00Z',
      },
    ])
    vi.mocked(adminApi.deleteAutomationSchedule).mockResolvedValue({ ok: true })

    renderPanel()

    await screen.findByText('Old scan')
    await userEvent.click(screen.getByRole('button', { name: 'Delete Old scan' }))
    await screen.findByText('Delete automation schedule')
    await userEvent.type(screen.getByLabelText('Schedule name'), 'Old scan')
    await userEvent.click(screen.getByRole('button', { name: 'Delete schedule' }))

    await waitFor(() => {
      expect(adminApi.deleteAutomationSchedule).toHaveBeenCalledWith('tenant-1', 'sched-delete')
    })
  })
})
