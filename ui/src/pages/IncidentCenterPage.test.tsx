import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import IncidentCenterPage from './IncidentCenterPage'

const apiMocks = vi.hoisted(() => ({
  listIncidentCenterIncidents: vi.fn(),
  getIncidentCenterIncident: vi.fn(),
  getIncidentCenterTimeline: vi.fn(),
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
    getIncidentCenterIncident: apiMocks.getIncidentCenterIncident,
    getIncidentCenterTimeline: apiMocks.getIncidentCenterTimeline,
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

function renderPage(initialEntry = '/incident-center?tab=insights') {
  render(
    <MantineProvider>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path="/incident-center" element={<IncidentCenterPage />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>
  )
}

function mockEmptyPageData() {
  apiMocks.listIncidentCenterIncidents.mockResolvedValue({ items: [], summary: {} })
  apiMocks.getIncidentCenterIncident.mockResolvedValue({
    incident: null,
    evidence_packs: [],
    recommendations: [],
    action_history: [],
  })
  apiMocks.getIncidentCenterTimeline.mockResolvedValue({ items: [] })
  apiMocks.getIncidentCenterActionQueue.mockResolvedValue({ items: [] })
  apiMocks.listRemediationCatalog.mockResolvedValue({ items: [] })
  apiMocks.listScriptLibraryItems.mockResolvedValue({ items: [] })
  adminApiMocks.listAgentReleases.mockResolvedValue({ items: [] })
  adminApiMocks.listIntegrationInsights.mockResolvedValue({ items: [], total: 0, limit: 30, offset: 0 })
  adminApiMocks.listIntegrationInsightRecommendedPolicies.mockResolvedValue({
    insight_id: 'n/a',
    items: [],
  })
}

describe('IncidentCenterPage integration insights', () => {
  test('renders external signals and allows policy remediation from insights tab', async () => {
    apiMocks.listIncidentCenterIncidents.mockResolvedValue({ items: [], summary: {} })
    apiMocks.getIncidentCenterIncident.mockResolvedValue({
      incident: null,
      evidence_packs: [],
      recommendations: [],
      action_history: [],
    })
    apiMocks.getIncidentCenterTimeline.mockResolvedValue({ items: [] })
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

  test('renders exposure telemetry on incident detail', async () => {
    apiMocks.listIncidentCenterIncidents.mockResolvedValue({
      items: [
        {
          incident_id: 'incident-1',
          incident_key: 'device-health:1',
          incident_type: 'device_health',
          incident_class: 'device_health',
          state: 'new',
          severity: 'Warning',
          priority_score: 92,
          confidence_score: 77,
          title: 'BitLocker drift detected',
          detail: 'BitLocker was disabled on one managed endpoint.',
          entity: { device_id: 'device-1', run_id: 'run-1', hostname: 'DBCHECK-LT-01' },
          evidence: {
            event_ts: '2026-03-08T12:00:00.000Z',
            failed_runs_24h: 2,
            stale_minutes: 4,
            exposure_opened_at: '2026-03-08T12:00:00.000Z',
            exposure_duration_seconds: 720,
            latest_proof_record_id: 'proof-1',
            proof_record_count: 2,
          },
          workflow: { status: 'open' },
        },
      ],
      summary: { warning: 1, open: 1 },
    })
    apiMocks.getIncidentCenterIncident.mockResolvedValue({
      incident: {
        incident_id: 'incident-1',
      },
      evidence_packs: [],
      recommendations: [],
      action_history: [],
    })
    apiMocks.getIncidentCenterTimeline.mockResolvedValue({
      items: [
        {
          type: 'detection_signal',
          ts: '2026-03-08T12:04:00.000Z',
          message: 'Proof evidence refreshed',
          actor: 'system',
        },
      ],
    })
    apiMocks.getIncidentCenterActionQueue.mockResolvedValue({ items: [] })
    apiMocks.listRemediationCatalog.mockResolvedValue({ items: [] })
    apiMocks.listScriptLibraryItems.mockResolvedValue({ items: [] })
    adminApiMocks.listAgentReleases.mockResolvedValue({ items: [] })
    adminApiMocks.listIntegrationInsights.mockResolvedValue({ items: [], total: 0, limit: 30, offset: 0 })
    adminApiMocks.listIntegrationInsightRecommendedPolicies.mockResolvedValue({
      insight_id: 'n/a',
      items: [],
    })

    renderPage('/incident-center?tab=triage')

    expect((await screen.findAllByText('BitLocker drift detected')).length).toBeGreaterThan(0)
    expect(await screen.findByText('Exposure Duration')).toBeInTheDocument()
    expect(await screen.findByText('12m')).toBeInTheDocument()
    expect(await screen.findByText(/Latest proof record: proof-1/)).toBeInTheDocument()
    expect(await screen.findByText('Next Actions')).toBeInTheDocument()
    expect(await screen.findByText('Operator Utilities')).toBeInTheDocument()

    const timelineToggle = screen.getByRole('button', { name: /Correlated Timeline/i })
    expect(timelineToggle).toHaveAttribute('aria-expanded', 'false')

    await userEvent.click(timelineToggle)

    expect(timelineToggle).toHaveAttribute('aria-expanded', 'true')
    expect(await screen.findByText('Proof evidence refreshed')).toBeInTheDocument()
  })

  test('shows an empty incident stream without a page-level error banner', async () => {
    apiMocks.listIncidentCenterIncidents.mockResolvedValue({ items: [], summary: {} })
    apiMocks.getIncidentCenterActionQueue.mockResolvedValue({ items: [] })
    apiMocks.listRemediationCatalog.mockResolvedValue({ items: [] })
    apiMocks.listScriptLibraryItems.mockResolvedValue({ items: [] })
    adminApiMocks.listAgentReleases.mockResolvedValue({ items: [] })
    adminApiMocks.listIntegrationInsights.mockResolvedValue({ items: [], total: 0, limit: 30, offset: 0 })
    adminApiMocks.listIntegrationInsightRecommendedPolicies.mockResolvedValue({
      insight_id: 'n/a',
      items: [],
    })

    renderPage('/incident-center?tab=triage')

    expect(await screen.findByText(/No incidents for the current filters/i)).toBeInTheDocument()
    expect(screen.queryByText(/Incident Center loaded partially/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Unable to load the incident stream right now/i)).not.toBeInTheDocument()
  })

  test('keeps catalog and external signals when incident stream fails', async () => {
    apiMocks.listIncidentCenterIncidents.mockRejectedValue(new Error('incident stream timed out'))
    apiMocks.getIncidentCenterIncident.mockResolvedValue({
      incident: null,
      evidence_packs: [],
      recommendations: [],
      action_history: [],
    })
    apiMocks.getIncidentCenterTimeline.mockResolvedValue({ items: [] })
    apiMocks.getIncidentCenterActionQueue.mockResolvedValue({ items: [] })
    apiMocks.listRemediationCatalog.mockResolvedValue({
      items: [
        {
          remediation_id: 'rem-1',
          resource_type: 'winget.package',
          resource_id: 'google.chrome',
          title: 'winget.package:google.chrome',
          enabled: true,
          actions: [],
          executor_type: 'device_script',
          risk_level: 'medium',
          fix_script_id: null,
          fix_params_json: {},
          created_by: 'tester',
          created_at: '2026-03-08T12:00:00.000Z',
          updated_at: '2026-03-08T12:05:00.000Z',
        },
      ],
    })
    apiMocks.listScriptLibraryItems.mockResolvedValue({ items: [] })
    adminApiMocks.listAgentReleases.mockResolvedValue({ items: [] })
    adminApiMocks.listIntegrationInsights.mockResolvedValue({
      items: [
        {
          id: 'insight-2',
          tenant_id: 'tenant-1',
          connection_id: 'conn-1',
          provider: 'defender',
          insight_key: 'defender:edge',
          category: 'software_update',
          title: 'Microsoft Edge needs an update',
          summary: 'Edge is behind the recommended version on one device.',
          severity: 'high',
          priority_score: 100,
          status: 'open',
          affected_asset_count: 1,
          affected_finding_count: 1,
          affected_assets: [],
          software_vendor: 'Microsoft',
          software_name: 'Edge',
          software_version: '133.0.0',
          recommended_version: '134.0.0',
          recommended_action_type: 'assign_policy',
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
      insight_id: 'insight-2',
      items: [],
    })

    renderPage('/incident-center?tab=insights')

    expect((await screen.findAllByText('Microsoft Edge needs an update')).length).toBeGreaterThan(0)
    expect(screen.queryByText(/Incident Center loaded partially/i)).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('tab', { name: /Remediation Catalog/i }))

    expect(await screen.findByText('winget.package:google.chrome')).toBeInTheDocument()
  })

  test('keeps filters collapsed by default and opens them for non-default query state', async () => {
    mockEmptyPageData()

    renderPage('/incident-center?tab=triage')

    const defaultFiltersButton = await screen.findByRole('button', { name: 'Filters' })
    expect(defaultFiltersButton).toHaveAttribute('aria-expanded', 'false')

    cleanup()
    vi.clearAllMocks()
    mockEmptyPageData()

    renderPage('/incident-center?tab=triage&status=all')

    const expandedFiltersButton = await screen.findByRole('button', { name: 'Filters' })
    expect(expandedFiltersButton).toHaveAttribute('aria-expanded', 'true')
  })

  test('groups queue items into in-progress and dismissed states with status badges', async () => {
    mockEmptyPageData()
    apiMocks.getIncidentCenterActionQueue.mockResolvedValue({
      items: [
        {
          item_id: 'queue-running',
          item_type: 'approval',
          title: 'Deploy remediation run',
          severity: 'high',
          status: 'running',
          incident_id: 'incident-1',
          remediation_run_id: 'run-1',
          playbook_run_id: null,
          device_id: 'device-1',
          assignee: null,
          created_at: '2026-03-08T12:00:00.000Z',
          updated_at: '2026-03-08T12:10:00.000Z',
          reason: 'Awaiting run completion',
        },
        {
          item_id: 'queue-failed',
          item_type: 'human_action',
          title: 'Manual follow-up',
          severity: 'medium',
          status: 'failed',
          incident_id: 'incident-1',
          remediation_run_id: null,
          playbook_run_id: null,
          device_id: 'device-2',
          assignee: null,
          created_at: '2026-03-08T12:00:00.000Z',
          updated_at: '2026-03-08T12:15:00.000Z',
          reason: 'Operator action failed',
        },
        {
          item_id: 'queue-dismissed',
          item_type: 'critical_incident',
          title: 'Dismissed device issue',
          severity: 'low',
          status: 'dismissed',
          incident_id: 'incident-2',
          remediation_run_id: null,
          playbook_run_id: null,
          device_id: 'device-3',
          assignee: null,
          created_at: '2026-03-08T12:00:00.000Z',
          updated_at: '2026-03-08T12:20:00.000Z',
          reason: 'No action required',
        },
      ],
    })

    renderPage('/incident-center?tab=queue')

    expect(await screen.findByText('Active / Approved')).toBeInTheDocument()
    expect(await screen.findByText('Dismissed')).toBeInTheDocument()
    expect(await screen.findByText('RUNNING')).toBeInTheDocument()
    expect(await screen.findByText('FAILED')).toBeInTheDocument()
    expect(await screen.findByText('Dismissed device issue')).toBeInTheDocument()
  })
})
