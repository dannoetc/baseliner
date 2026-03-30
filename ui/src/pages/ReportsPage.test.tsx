import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import ReportsPage from './ReportsPage'

const mocks = vi.hoisted(() => ({
  listPolicies: vi.fn(),
  getReportsDashboardSummary: vi.fn(),
  listComplianceReportExports: vi.fn(),
  listReportPresets: vi.fn(),
  getOpsSoftwareFailuresReport: vi.fn(),
  getOpsDriftHotspotsReport: vi.fn(),
  getOpsEndpointInstabilityReport: vi.fn(),
  getEndpointsWithIssuesReport: vi.fn(),
  getComplianceReportExportDownloadPath: vi.fn(),
}))

vi.mock('../lib/api', () => ({
  api: {
    listPolicies: mocks.listPolicies,
    getReportsDashboardSummary: mocks.getReportsDashboardSummary,
    listComplianceReportExports: mocks.listComplianceReportExports,
    listReportPresets: mocks.listReportPresets,
    getOpsSoftwareFailuresReport: mocks.getOpsSoftwareFailuresReport,
    getOpsDriftHotspotsReport: mocks.getOpsDriftHotspotsReport,
    getOpsEndpointInstabilityReport: mocks.getOpsEndpointInstabilityReport,
    getEndpointsWithIssuesReport: mocks.getEndpointsWithIssuesReport,
    getComplianceReportExportDownloadPath: mocks.getComplianceReportExportDownloadPath,
  },
}))

vi.mock('../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' }),
}))

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <MemoryRouter initialEntries={['/reports']}>
          <Routes>
            <Route path="/reports" element={<ReportsPage />} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  Object.values(mocks).forEach((mock) => mock.mockReset())
})

describe('ReportsPage baseline selection', () => {
  test('keeps ops reports available when no baseline pack is selected', async () => {
    mocks.listPolicies.mockResolvedValue({ items: [] })
    mocks.getReportsDashboardSummary.mockResolvedValue({
      generated_at: '2026-03-27T00:00:00Z',
      data_as_of: '2026-03-27T00:00:00Z',
      freshness_state: 'fresh',
      snapshot_source: 'live_fallback',
      window_days: 30,
      software_failures: { total: 0, items: [] },
      drift_hotspots: { total: 0, items: [] },
      endpoint_instability: { total: 0, items: [] },
      inventory_coverage: {
        managed_devices: 5,
        stale_devices: 1,
        external_device_assets: 0,
        unmanaged_estimate: 0,
        by_os: [],
        by_agent_version: [],
      },
      endpoints_with_issues: { total: 0, items: [] },
      scorecard: null,
      device_posture_trend: null,
      waiver_aging: null,
      latest_export: null,
    })
    mocks.listComplianceReportExports.mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
    mocks.listReportPresets.mockResolvedValue({ items: [], total: 0 })
    mocks.getComplianceReportExportDownloadPath.mockReturnValue('/download')

    renderPage()

    expect(await screen.findByRole('heading', { name: 'Reports' })).toBeInTheDocument()
    expect(await screen.findByText('Top endpoints with repeated issues')).toBeInTheDocument()

    await waitFor(() =>
      expect(mocks.getReportsDashboardSummary).toHaveBeenCalledWith(
        'tenant-1',
        expect.objectContaining({
          baseline_pack_id: undefined,
          window_days: 30,
        }),
      ),
    )

    await userEvent.click(screen.getByRole('button', { name: /Compliance Posture/i }))
    expect(await screen.findByText('Select a baseline pack to view compliance posture')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: /Exports/i }))
    expect(await screen.findByText('Select a baseline pack to create compliance exports')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create export' })).toBeDisabled()
  })
})
