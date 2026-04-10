// @vitest-environment jsdom

import { afterEach, beforeAll, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ComponentProps } from 'react'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import CommandExecutionModal from '../CommandExecutionModal'
import {
  getDeviceCommand,
  listDeviceCommandEvents,
  type DeviceCommandRecord,
  type DeviceCommandEventRecord,
} from '../../../lib/adminApi'

vi.mock('../../../lib/adminApi', async () => {
  const actual = await vi.importActual('../../../lib/adminApi')
  return {
    ...actual,
    getDeviceCommand: vi.fn(),
    listDeviceCommandEvents: vi.fn(),
  }
})

const commandBase: DeviceCommandRecord = {
  id: 'cmd-1',
  tenant_id: 'tenant-1',
  device_id: 'device-1',
  type: 'run_library_script',
  payload: { script_id: 's1' },
  status: 'failed',
  created_at: '2026-03-05T12:00:00Z',
  expires_at: null,
  leased_at: '2026-03-05T12:00:05Z',
  lease_expires_at: '2026-03-05T12:15:05Z',
  leased_by_device_id: 'device-1',
  completed_at: '2026-03-05T12:00:30Z',
  started_at: '2026-03-05T12:00:06Z',
  finished_at: '2026-03-05T12:00:30Z',
  last_progress_at: '2026-03-05T12:00:20Z',
  last_progress_message: 'Script execution failed.',
  progress_state: 'stalled',
  output: JSON.stringify({
    exit_code: 1,
    engine: 'pwsh',
    stdout: 'starting',
    stderr: 'access denied',
  }),
  error: 'run_library_script exit_code=1',
}

const timelineEvents: DeviceCommandEventRecord[] = [
  {
    id: 'evt-1',
    tenant_id: 'tenant-1',
    command_id: 'cmd-1',
    device_id: 'device-1',
    sequence: 1,
    phase: 'lease',
    level: 'info',
    message: 'Command leased by endpoint.',
    data: { lease_seconds: 900 },
    created_at: '2026-03-05T12:00:05Z',
  },
  {
    id: 'evt-2',
    tenant_id: 'tenant-1',
    command_id: 'cmd-1',
    device_id: 'device-1',
    sequence: 2,
    phase: 'execute',
    level: 'error',
    message: 'PowerShell parser error.',
    data: { line: 6, token: '[CmdletBinding()]' },
    created_at: '2026-03-05T12:00:20Z',
  },
]

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  })

  class ResizeObserverMock {
    observe() {}
    unobserve() {}
    disconnect() {}
  }

  vi.stubGlobal('ResizeObserver', ResizeObserverMock)
})

function renderModal(props: Partial<ComponentProps<typeof CommandExecutionModal>> = {}) {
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
        <CommandExecutionModal
          opened={true}
          onClose={vi.fn()}
          tenantId="tenant-1"
          commandId="cmd-1"
          deviceLabel={null}
          sourceLabel={null}
          onRetry={vi.fn().mockResolvedValue(undefined)}
          onCancel={vi.fn().mockResolvedValue(undefined)}
          {...props}
        />
      </MantineProvider>
    </QueryClientProvider>,
  )
}

describe('CommandExecutionModal', () => {
  test('renders horizontal phase progress and failure actions', async () => {
    vi.mocked(getDeviceCommand).mockResolvedValue(commandBase)
    vi.mocked(listDeviceCommandEvents).mockResolvedValue({
      items: timelineEvents,
      limit: 500,
      total: timelineEvents.length,
    })

    renderModal()

    expect(await screen.findByText('Execution progress')).toBeTruthy()
    expect(screen.getByText('Recent checkpoints')).toBeTruthy()
    expect(screen.getByText('Step details')).toBeTruthy()
    expect(screen.getAllByText('Claimed').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Execute').length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Copy evidence' })).toBeTruthy()
    expect(screen.getByText(/Command FAILED/i)).toBeTruthy()

    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /PowerShell parser error\./i }))

    expect(screen.getAllByText('PowerShell parser error.').length).toBeGreaterThan(0)
    expect(screen.getByRole('tab', { name: 'Endpoint output' })).toBeTruthy()
    expect(screen.queryByRole('tab', { name: 'Transport diagnostics' })).toBeNull()
    expect(screen.getAllByText('stalled'.toUpperCase()).length).toBeGreaterThan(0)
  })

  test('shows cancel action and live-follow controls for active commands', async () => {
    vi.mocked(getDeviceCommand).mockResolvedValue({
      ...commandBase,
      status: 'leased',
      progress_state: 'executing',
      completed_at: null,
      finished_at: null,
      output: null,
      error: null,
    })
    vi.mocked(listDeviceCommandEvents).mockResolvedValue({
      items: [],
      limit: 500,
      total: 0,
    })

    renderModal()

    expect(await screen.findByRole('button', { name: 'Cancel' })).toBeTruthy()
    expect(screen.getByText('Auto-follow live events')).toBeTruthy()
    expect(vi.mocked(listDeviceCommandEvents)).toHaveBeenCalled()
  })

  test('renders optional device launch context', async () => {
    vi.mocked(getDeviceCommand).mockResolvedValue(commandBase)
    vi.mocked(listDeviceCommandEvents).mockResolvedValue({
      items: timelineEvents,
      limit: 500,
      total: timelineEvents.length,
    })

    renderModal({
      deviceLabel: 'HQ-LAPTOP-22',
      sourceLabel: 'Recent activity',
    })

    expect(await screen.findByText('Device HQ-LAPTOP-22')).toBeTruthy()
    expect(screen.getByText('Recent activity')).toBeTruthy()
  })

  test('renders readable upgrade evidence for agent updates', async () => {
    vi.mocked(getDeviceCommand).mockResolvedValue({
      ...commandBase,
      type: 'agent_update',
      output: JSON.stringify({
        exit_code: 1,
        engine: 'pwsh',
        download_url: 'https://feed.baseliner.online/agent/releases/0.19.1/Update-BaselinerAgent.ps1',
        sha256: 'abc123',
        cached_path: 'C:\\ProgramData\\Baseliner\\updates\\agent-update.ps1',
        install_args: ['-ServerUrl', 'https://api-dbcheck.baseliner.online', '-SkipEnroll'],
        stderr_truncated: true,
        update_transcript_path: 'C:\\ProgramData\\Baseliner\\logs\\update-20260402-134153.log',
        stderr_tail:
          '[FAIL] EnrollToken or BulkTokenId/BulkSecret is required for initial enrollment (or ReEnroll).',
        stderr:
          '#< CLIXML\n<Objs><S>[INFO] Update transcript: C:\\ProgramData\\Baseliner\\logs\\update-20260402-134153.log</S><S>[FAIL] EnrollToken or BulkTokenId/BulkSecret is required for initial enrollment (or ReEnroll).</S></Objs>',
      }),
      error: 'agent_update exit_code=1',
    })
    vi.mocked(listDeviceCommandEvents).mockResolvedValue({
      items: timelineEvents,
      limit: 500,
      total: timelineEvents.length,
    })

    renderModal()

    expect(await screen.findByRole('tab', { name: 'Upgrade run' })).toBeTruthy()
    expect(screen.getByText('Stored endpoint output was truncated.')).toBeTruthy()
    expect(screen.getByText('Upgrade only')).toBeTruthy()
    expect(screen.getByText('C:\\ProgramData\\Baseliner\\logs\\update-20260402-134153.log')).toBeTruthy()
    expect(
      screen.getAllByText(
        /EnrollToken or BulkTokenId\/BulkSecret is required for initial enrollment/i,
      ).length,
    ).toBeGreaterThan(0)
  })

  test('strips winget spinner noise from update stdout and stderr panels', async () => {
    vi.mocked(getDeviceCommand).mockResolvedValue({
      ...commandBase,
      type: 'one_off',
      payload: { source: 'updates', op: 'update_install', trigger: 'manual_api' },
      output: JSON.stringify({
        exit_code: 124,
        engine: 'powershell',
        stdout: 'winget stdout line 1\n|\n/\nwinget stdout line 2',
        stderr: 'timeout before cleanup\n|\n/\n-\n\\\ntimeout after 1800s',
      }),
      error: 'update_install source=winget exit_code=124',
    })
    vi.mocked(listDeviceCommandEvents).mockResolvedValue({
      items: timelineEvents,
      limit: 500,
      total: timelineEvents.length,
    })

    renderModal()

    await screen.findByText('Execution progress')
    expect(
      screen.getAllByText((_, node) => node?.textContent === 'winget stdout line 1\nwinget stdout line 2')
        .length,
    ).toBeGreaterThan(0)
    expect(
      screen.getAllByText((_, node) => node?.textContent === 'timeout before cleanup\ntimeout after 1800s')
        .length,
    ).toBeGreaterThan(0)
  })
})
