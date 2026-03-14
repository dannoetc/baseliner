// @vitest-environment jsdom

import { afterEach, beforeAll, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import TenantIntegrationsPanel from './TenantIntegrationsPanel'
import {
  getIntegrationWorkerStatus,
  listDevices,
  listIntegrationAssets,
  listIntegrationConnections,
  listIntegrationDirectoryGroups,
  listIntegrationFindings,
  listIntegrationInsightRecommendedPolicies,
  listIntegrationInsights,
  listIntegrationMappings,
  listIntegrationProviders,
  listIntegrationSyncRuns,
  listPolicies,
} from '../../lib/adminApi'

vi.mock('../../lib/adminApi', async () => {
  const actual = await vi.importActual('../../lib/adminApi')
  return {
    ...actual,
    listIntegrationProviders: vi.fn(),
    listIntegrationConnections: vi.fn(),
    listIntegrationSyncRuns: vi.fn(),
    listIntegrationAssets: vi.fn(),
    listIntegrationFindings: vi.fn(),
    listIntegrationInsights: vi.fn(),
    listIntegrationDirectoryGroups: vi.fn(),
    listIntegrationMappings: vi.fn(),
    listIntegrationInsightRecommendedPolicies: vi.fn(),
    getIntegrationWorkerStatus: vi.fn(),
    listPolicies: vi.fn(),
    listDevices: vi.fn(),
  }
})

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

function primeBaseMocks() {
  vi.mocked(listIntegrationProviders).mockResolvedValue([
    {
      provider: 'defender',
      name: 'Microsoft Defender',
      category: 'security',
      description: 'Security signals for managed devices.',
      auth_type: 'oauth',
      fields: [],
    },
  ])
  vi.mocked(listIntegrationConnections).mockResolvedValue([])
  vi.mocked(listIntegrationSyncRuns).mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 })
  vi.mocked(listIntegrationAssets).mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 })
  vi.mocked(listIntegrationFindings).mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 })
  vi.mocked(listIntegrationInsights).mockResolvedValue({
    items: [
      {
        id: 'insight-1',
        tenant_id: 'tenant-1',
        connection_id: 'conn-1',
        provider: 'defender',
        insight_key: 'defender:webex-uninstall',
        category: 'software_update',
        title: 'Webex uninstall failed',
        summary: 'Cisco Webex could not be removed from the endpoint.',
        severity: 'high',
        priority_score: 88,
        status: 'open',
        affected_asset_count: 1,
        affected_finding_count: 1,
        affected_assets: [
          {
            device_id: 'device-1',
            asset_external_id: 'asset-1',
            display_name: 'DBCHECK-LT-01',
          },
        ],
        software_vendor: 'Cisco',
        software_name: 'Webex',
        software_version: '44.1',
        recommended_version: null,
        recommended_action_type: 'assign_policy',
        recommended_action_payload: {
          package_id: 'Cisco.Webex',
        },
        evidence: {},
        first_seen_at: '2026-03-14T00:00:00Z',
        last_seen_at: '2026-03-14T00:10:00Z',
        resolved_at: null,
      },
    ],
    total: 1,
    limit: 20,
    offset: 0,
  })
  vi.mocked(listIntegrationDirectoryGroups).mockResolvedValue({
    items: [],
    total: 0,
    limit: 100,
    offset: 0,
  })
  vi.mocked(listIntegrationMappings).mockResolvedValue({ items: [] })
  vi.mocked(listIntegrationInsightRecommendedPolicies).mockResolvedValue({
    insight_id: 'insight-1',
    items: [],
  })
  vi.mocked(getIntegrationWorkerStatus).mockResolvedValue({
    pending: 0,
    running: 0,
    stale_running: 0,
    schedule_enabled: true,
    schedule_interval_seconds: 300,
    retry_schedule_seconds: [60, 300],
    max_attempts: 5,
  })
  vi.mocked(listPolicies).mockResolvedValue({
    items: [{ id: 'policy-firefox', name: 'Firefox Update Ring' }],
    total: 1,
  })
  vi.mocked(listDevices).mockResolvedValue({
    items: [{ id: 'device-1', hostname: 'DBCHECK-LT-01' }],
    total: 1,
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
        <MemoryRouter>
          <TenantIntegrationsPanel tenantId="tenant-1" />
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>,
  )
}

describe('TenantIntegrationsPanel remediation modal', () => {
  test('shows an explicit no-match message before manual policy selection', async () => {
    primeBaseMocks()
    const user = userEvent.setup()

    renderPanel()

    await screen.findByText('Tenant integrations')
    await user.click(await screen.findByRole('tab', { name: 'Insights' }))
    await user.click(await screen.findByRole('button', { name: 'Remediate' }))

    expect(await screen.findByText('No direct policy match found')).toBeInTheDocument()
    expect(
      screen.getByText(
        'No direct policy match was found for this insight. Select a policy manually if remediation is still appropriate.'
      )
    ).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Select policy')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply remediation' })).toBeDisabled()
  })
})
