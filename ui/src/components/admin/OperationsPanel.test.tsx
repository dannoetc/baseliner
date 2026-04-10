// @vitest-environment jsdom

import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import OperationsPanel from './OperationsPanel'
import * as adminApi from '../../lib/adminApi'
import { api } from '../../lib/api'

vi.mock('../../lib/adminApi', async () => {
  const actual = await vi.importActual<typeof import('../../lib/adminApi')>('../../lib/adminApi')
  return {
    ...actual,
    getUpdatesSummary: vi.fn(),
    listUpdateOffers: vi.fn(),
    listUpdateHistory: vi.fn(),
    listAutomationWindows: vi.fn(),
    queueUpdateScan: vi.fn(),
    queueUpdateInstall: vi.fn(),
    createAutomationWindow: vi.fn(),
    pruneTenant: vi.fn(),
    listPolicies: vi.fn(),
  }
})

vi.mock('../../lib/api', async () => {
  const actual = await vi.importActual<typeof import('../../lib/api')>('../../lib/api')
  return {
    ...actual,
    api: {
      ...(actual.api as Record<string, unknown>),
      listSoftwareLibraryV2: vi.fn(),
      createSoftwareLibraryItem: vi.fn(),
      getPolicy: vi.fn(),
      upsertPolicy: vi.fn(),
    },
  }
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

beforeEach(() => {
  vi.spyOn(Date, 'now').mockReturnValue(new Date('2026-03-28T12:00:00Z').getTime())
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  vi.restoreAllMocks()
  localStorage.clear()
})

function primeBaseMocks() {
  vi.mocked(adminApi.getUpdatesSummary).mockResolvedValue({
    total_available: 4,
    winget_available: 3,
    windows_update_available: 1,
    reboot_required_devices: 1,
    approved_scopes: 1,
    paused_scopes: 0,
    intune_open_insights: 0,
    stale_offer_count: 1,
    stale_device_count: 1,
    aging_offer_count: 0,
  })
  vi.mocked(adminApi.listUpdateHistory).mockResolvedValue([])
  vi.mocked(adminApi.listAutomationWindows).mockResolvedValue([])
  vi.mocked(adminApi.listPolicies).mockResolvedValue({ items: [] })
  vi.mocked(api.listSoftwareLibraryV2).mockResolvedValue({
    items: [
      {
        id: 'lib-firefox',
        name: 'Mozilla Firefox',
        scope: 'local',
        source_type: 'winget',
        winget_id: 'Mozilla.Firefox',
      },
    ],
  } as Awaited<ReturnType<typeof api.listSoftwareLibraryV2>>)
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
        <MemoryRouter>
          <OperationsPanel tenantId="tenant-1" />
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>
  )
}

describe('OperationsPanel', () => {
  test('groups winget offers into applications and preserves library drill-through', async () => {
    primeBaseMocks()
    vi.mocked(adminApi.listUpdateOffers).mockResolvedValue([
      {
        id: 'offer-firefox-1',
        tenant_id: 'tenant-1',
        device_id: 'device-1',
        device_hostname: 'alpha-host',
        source: 'winget',
        update_key: 'Mozilla.Firefox',
        title: 'Mozilla Firefox',
        classification: 'software',
        kb_ids: [],
        current_version: '126.0',
        available_version: '127.0',
        reboot_required: false,
        status: 'available',
        raw: {},
        detected_at: '2026-03-28T10:00:00Z',
        last_seen_at: '2026-03-28T10:00:00Z',
        freshness_state: 'fresh',
        freshness_age_hours: 0.2,
        ownership_state: 'managed_by_policy',
        ownership_library_item_id: 'lib-firefox',
        ownership_library_item_name: 'Mozilla Firefox',
      },
      {
        id: 'offer-firefox-2',
        tenant_id: 'tenant-1',
        device_id: 'device-2',
        device_hostname: 'bravo-host',
        source: 'winget',
        update_key: 'Mozilla.Firefox',
        title: 'Mozilla Firefox',
        classification: 'software',
        kb_ids: [],
        current_version: '126.0',
        available_version: '127.0',
        reboot_required: true,
        status: 'available',
        raw: {},
        detected_at: '2026-03-25T10:00:00Z',
        last_seen_at: '2026-03-25T10:00:00Z',
        freshness_state: 'stale',
        freshness_age_hours: 96,
        ownership_state: 'managed_by_policy',
        ownership_library_item_id: 'lib-firefox',
        ownership_library_item_name: 'Mozilla Firefox',
      },
      {
        id: 'offer-slack-1',
        tenant_id: 'tenant-1',
        device_id: 'device-3',
        device_hostname: 'slack-host',
        source: 'winget',
        update_key: 'SlackTechnologies.Slack',
        title: 'Slack',
        classification: 'software',
        kb_ids: [],
        current_version: '4.38',
        available_version: '4.39',
        reboot_required: false,
        status: 'available',
        raw: {},
        detected_at: '2026-03-28T11:00:00Z',
        last_seen_at: '2026-03-28T11:00:00Z',
        freshness_state: 'fresh',
        freshness_age_hours: 0.1,
        ownership_state: 'ad_hoc',
        ownership_library_item_id: null,
        ownership_library_item_name: null,
      },
      {
        id: 'offer-kb-1',
        tenant_id: 'tenant-1',
        device_id: 'device-4',
        device_hostname: 'patch-host',
        source: 'windows_update',
        update_key: 'KB5039999',
        title: '2026-03 Cumulative Update',
        classification: 'security',
        kb_ids: ['KB5039999'],
        current_version: null,
        available_version: null,
        reboot_required: true,
        status: 'available',
        raw: {},
        detected_at: '2026-03-28T09:00:00Z',
        last_seen_at: '2026-03-28T09:00:00Z',
        freshness_state: 'fresh',
        freshness_age_hours: 1,
        ownership_state: 'windows_update',
        ownership_library_item_id: null,
        ownership_library_item_name: null,
      },
    ])

    renderPanel()

    expect(await screen.findByText('Applications needing attention')).toBeInTheDocument()
    expect((await screen.findAllByText('Mozilla Firefox')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Slack').length).toBeGreaterThan(0)
    expect(screen.getByText('2 devices')).toBeInTheDocument()
    expect(screen.getByText('Coverage is improving, but ownership is still uneven')).toBeInTheDocument()
    expect(screen.getByText('Onboarding suggestions')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Capture and govern' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'Open Software Library' })).toHaveAttribute(
      'href',
      '/library?tab=software'
    )
    expect(
      screen.getByText('Capture recurring software into Software Library and attach it to policy without leaving Operations.')
    ).toBeInTheDocument()

    const libraryLinks = screen.getAllByRole('link', { name: 'Library item' })
    expect(libraryLinks[0]).toHaveAttribute(
      'href',
      '/library?tab=software&softwareId=lib-firefox&softwareScope=local'
    )

    expect(screen.getByText('Detected update offers')).toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Show raw offers (4)' }))
    expect(screen.getByRole('link', { name: 'patch-host' })).toHaveAttribute('href', '/devices/device-4')
    expect(screen.getByText('2026-03 Cumulative Update')).toBeInTheDocument()
    expect(screen.getAllByText('Windows Update').length).toBeGreaterThan(0)
    await user.type(screen.getByRole('textbox', { name: 'Hostname' }), 'alpha-host')
    expect(screen.getByRole('link', { name: 'alpha-host' })).toHaveAttribute('href', '/devices/device-1')
    expect(screen.queryByRole('link', { name: 'patch-host' })).not.toBeInTheDocument()
  })

  test('uses bounded disclosure when application groups overflow', async () => {
    primeBaseMocks()
    vi.mocked(adminApi.getUpdatesSummary).mockResolvedValue({
      total_available: 13,
      winget_available: 13,
      windows_update_available: 0,
      reboot_required_devices: 0,
      approved_scopes: 1,
      paused_scopes: 0,
      intune_open_insights: 0,
      stale_offer_count: 0,
      stale_device_count: 0,
      aging_offer_count: 0,
    })
    vi.mocked(adminApi.listUpdateOffers).mockResolvedValue(
      Array.from({ length: 13 }, (_, index) => ({
        id: `offer-${index + 1}`,
        tenant_id: 'tenant-1',
        device_id: `device-${index + 1}`,
        source: 'winget',
        update_key: `Vendor.App${index + 1}`,
        title: `App ${index + 1}`,
        classification: 'software',
        kb_ids: [],
        current_version: '1.0',
        available_version: '1.1',
        reboot_required: false,
        status: 'available',
        raw: {},
        detected_at: '2026-03-28T10:00:00Z',
        last_seen_at: '2026-03-28T10:00:00Z',
        freshness_state: 'fresh',
        freshness_age_hours: 0.1,
        ownership_state: 'ad_hoc',
        ownership_library_item_id: null,
        ownership_library_item_name: null,
      }))
    )

    renderPanel()

    expect(
      await screen.findByText(
        'Showing 12 of 13 applications based on the current loaded offers.'
      )
    ).toBeInTheDocument()

    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Show all 13' }))

    expect(screen.getByRole('button', { name: 'Show fewer' })).toBeInTheDocument()
    expect(screen.getAllByText('App 13').length).toBeGreaterThan(0)
  })

  test('captures an ad hoc offer into Software Library and creates a policy from Operations', async () => {
    primeBaseMocks()
    vi.mocked(adminApi.listUpdateOffers).mockResolvedValue([
      {
        id: 'offer-slack-1',
        tenant_id: 'tenant-1',
        device_id: 'device-3',
        device_hostname: 'slack-host',
        source: 'winget',
        update_key: 'SlackTechnologies.Slack',
        title: 'Slack',
        classification: 'software',
        kb_ids: [],
        current_version: '4.38',
        available_version: '4.39',
        reboot_required: false,
        status: 'available',
        raw: {},
        detected_at: '2026-03-28T11:00:00Z',
        last_seen_at: '2026-03-28T11:00:00Z',
        freshness_state: 'fresh',
        freshness_age_hours: 0.1,
        ownership_state: 'ad_hoc',
        ownership_library_item_id: null,
        ownership_library_item_name: null,
      },
    ])
    vi.mocked(api.createSoftwareLibraryItem).mockResolvedValue({
      item: {
        id: 'lib-slack',
        name: 'Slack',
      },
    } as Awaited<ReturnType<typeof api.createSoftwareLibraryItem>>)
    vi.mocked(api.upsertPolicy).mockResolvedValue({
      policy_id: 'policy-slack',
    })

    renderPanel()

    const user = userEvent.setup()
    const captureButtons = await screen.findAllByRole('button', { name: 'Capture and govern' })
    await user.click(captureButtons[0])

    expect(await screen.findByText('Manage Slack')).toBeInTheDocument()
    expect(screen.getByDisplayValue('Slack')).toBeInTheDocument()
    expect(screen.getByDisplayValue('SlackTechnologies.Slack')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Save ownership' }))

    expect(api.createSoftwareLibraryItem).toHaveBeenCalledWith({
      scope: 'local',
      tenantId: 'tenant-1',
      body: {
        name: 'Slack',
        publisher: null,
        source_type: 'winget',
        winget_id: 'SlackTechnologies.Slack',
        active: true,
      },
    })
    expect(api.upsertPolicy).toHaveBeenCalledWith(
      expect.objectContaining({
        name: 'Slack Standard',
        document: {
          resources: [
            {
              type: 'software.library_item',
              id: 'lib-slack',
              ensure: 'present',
            },
          ],
        },
      })
    )
  })

  test('attaches a library-backed application to an existing policy from Operations', async () => {
    primeBaseMocks()
    vi.mocked(adminApi.listUpdateOffers).mockResolvedValue([
      {
        id: 'offer-firefox-1',
        tenant_id: 'tenant-1',
        device_id: 'device-1',
        device_hostname: 'alpha-host',
        source: 'winget',
        update_key: 'Mozilla.Firefox',
        title: 'Mozilla Firefox',
        classification: 'software',
        kb_ids: [],
        current_version: '126.0',
        available_version: '127.0',
        reboot_required: false,
        status: 'available',
        raw: {},
        detected_at: '2026-03-28T10:00:00Z',
        last_seen_at: '2026-03-28T10:00:00Z',
        freshness_state: 'fresh',
        freshness_age_hours: 0.2,
        ownership_state: 'library_managed',
        ownership_library_item_id: 'lib-firefox',
        ownership_library_item_name: 'Mozilla Firefox',
      },
    ])
    vi.mocked(adminApi.listPolicies).mockResolvedValue({
      items: [
        {
          id: 'policy-1',
          name: 'Baseline Apps',
        },
      ],
    })
    vi.mocked(api.getPolicy).mockResolvedValue({
      id: 'policy-1',
      name: 'Baseline Apps',
      description: 'Existing policy',
      schema_version: '1.0',
      is_active: true,
      document: {
        resources: [],
      },
    })
    vi.mocked(api.upsertPolicy).mockResolvedValue({
      policy_id: 'policy-1',
    })

    renderPanel()

    const user = userEvent.setup()
    const attachButtons = await screen.findAllByRole('button', { name: 'Attach to policy' })
    await user.click(attachButtons[0])

    expect(await screen.findByText('Manage Mozilla Firefox')).toBeInTheDocument()
    await user.click(screen.getByRole('textbox', { name: 'Existing policy' }))
    await user.click(await screen.findByText('Baseline Apps (policy-1)'))
    await user.click(screen.getByRole('button', { name: 'Save ownership' }))

    expect(api.getPolicy).toHaveBeenCalledWith('policy-1')
    expect(api.upsertPolicy).toHaveBeenCalledWith(
      expect.objectContaining({
        name: 'Baseline Apps',
        document: {
          resources: [
            {
              type: 'software.library_item',
              id: 'lib-firefox',
              ensure: 'present',
            },
          ],
        },
      })
    )
  })
})
