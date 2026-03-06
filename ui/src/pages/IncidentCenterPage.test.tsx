import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import IncidentCenterPage from './IncidentCenterPage'

const apiMocks = vi.hoisted(() => ({
  listIncidentCenterIncidents: vi.fn(),
  getIncidentCenterActionQueue: vi.fn(),
  listRemediationCatalog: vi.fn(),
  listScriptLibraryItems: vi.fn(),
}))

const adminApiMocks = vi.hoisted(() => ({
  listAgentReleases: vi.fn(),
  listIntegrationInsights: vi.fn(),
  listIntegrationInsightRecommendedPolicies: vi.fn(),
  remediateIntegrationInsight: vi.fn(),
  acceptIntegrationInsight: vi.fn(),
  dismissIntegrationInsight: vi.fn(),
}))

vi.mock('../lib/api', () => ({
  api: {
    listIncidentCenterIncidents: apiMocks.listIncidentCenterIncidents,
    getIncidentCenterActionQueue: apiMocks.getIncidentCenterActionQueue,
    listRemediationCatalog: apiMocks.listRemediationCatalog,
    listScriptLibraryItems: apiMocks.listScriptLibraryItems,
  },
}))

vi.mock('../lib/adminApi', () => ({
  listAgentReleases: adminApiMocks.listAgentReleases,
  listIntegrationInsights: adminApiMocks.listIntegrationInsights,
  listIntegrationInsightRecommendedPolicies:
    adminApiMocks.listIntegrationInsightRecommendedPolicies,
  remediateIntegrationInsight: adminApiMocks.remediateIntegrationInsight,
  acceptIntegrationInsight: adminApiMocks.acceptIntegrationInsight,
  dismissIntegrationInsight: adminApiMocks.dismissIntegrationInsight,
}))

vi.mock('../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' }),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function renderPage() {
  render(
    <MantineProvider>
      <MemoryRouter initialEntries={['/incident-center?tab=insights']}>
        <Routes>
          <Route path="/incident-center" element={<IncidentCenterPage />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>
  )
}

describe('IncidentCenterPage integration insights', () => {
  test('renders external signals and allows policy remediation from insights tab', async () => {
    apiMocks.listIncidentCenterIncidents.mockResolvedValue({ items: [], summary: {} })
    apiMocks.getIncidentCenterActionQueue.mockResolvedValue({ items: [] })
    apiMocks.listRemediationCatalog.mockResolvedValue({ items: [] })
    apiMocks.listScriptLibraryItems.mockResolvedValue({ items: [] })
    adminApiMocks.listAgentReleases.mockResolvedValue({ items: [] })
    adminApiMocks.listIntegrationInsights.mockResolvedValue({
      items: [
        {
          id: 'insight-1',
          tenant_id: 'tenant-1',
          connection_id: 'conn-1',
          provider: 'defender',
          insight_key: 'defender:chrome',
          category: 'software_update',
          title: 'Chrome is out of date',
          summary: 'Google Chrome 134.0.0 is behind the recommended build.',
          severity: 'high',
          priority_score: 132,
          status: 'open',
          affected_asset_count: 4,
          affected_finding_count: 12,
          affected_assets: [
            {
              device_id: 'device-1',
              asset_external_id: 'defender-machine-1',
              display_name: 'DBCHECK-LT-01',
            },
            {
              device_id: 'device-2',
              asset_external_id: 'defender-machine-2',
              display_name: 'DBCHECK-LT-02',
            },
          ],
          software_vendor: 'Google',
          software_name: 'Chrome',
          software_version: '134.0.0',
          recommended_version: '135.0.1',
          recommended_action_type: 'policy_assignment',
          recommended_action_payload: {},
          evidence: {},
          first_seen_at: '2026-03-06T22:00:00.000Z',
          last_seen_at: '2026-03-06T22:30:00.000Z',
          resolved_at: null,
        },
      ],
      total: 1,
      limit: 30,
      offset: 0,
    })
    adminApiMocks.listIntegrationInsightRecommendedPolicies.mockResolvedValue({
      insight_id: 'insight-1',
      items: [
        {
          policy_id: 'policy-1',
          policy_name: 'Chrome Stable Update Ring',
          score: 97,
          rationale: 'Matches the mapped winget package for Google Chrome.',
        },
      ],
    })
    adminApiMocks.remediateIntegrationInsight.mockResolvedValue({
      insight_id: 'insight-1',
      policy_id: 'policy-1',
      mode: 'enforce',
      priority: 132,
      targeted_device_count: 4,
      assigned_count: 4,
      updated_count: 0,
      skipped_unsupported_count: 0,
      skipped_not_found_count: 0,
      affected_device_ids: [],
      skipped_unsupported_device_ids: [],
      skipped_not_found_device_ids: [],
    })

    renderPage()

    expect(await screen.findByText('External Signal Feed')).toBeInTheDocument()
    expect((await screen.findAllByText('Chrome is out of date')).length).toBeGreaterThan(0)
    expect(await screen.findByText('Chrome Stable Update Ring')).toBeInTheDocument()
    expect((await screen.findAllByText('DBCHECK-LT-01')).length).toBeGreaterThan(0)
    expect((await screen.findAllByText('DBCHECK-LT-02')).length).toBeGreaterThan(0)
    expect(await screen.findByText('+2 more')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Apply policy' }))

    await waitFor(() => {
      expect(adminApiMocks.remediateIntegrationInsight).toHaveBeenCalledWith(
        'tenant-1',
        'insight-1',
        expect.objectContaining({
          policy_id: 'policy-1',
          mode: 'enforce',
          reason: 'incident_center_external_signal_remediation',
        })
      )
    })
  })
})
