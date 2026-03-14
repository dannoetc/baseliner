import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import CompliancePage from './CompliancePage'

const mocks = vi.hoisted(() => ({
  listPolicies: vi.fn(),
  getPolicy: vi.fn(),
  getComplianceSnapshot: vi.fn(),
  listRuns: vi.fn(),
  listComplianceExceptions: vi.fn(),
  listProofExposureWindows: vi.fn(),
  createComplianceException: vi.fn(),
  approveComplianceException: vi.fn(),
  revokeComplianceException: vi.fn(),
  createProofExport: vi.fn(),
  getProofExportDownloadPath: vi.fn(),
  fetchAllDevicesPaged: vi.fn(),
  listAuditEvents: vi.fn(),
  enqueueDeviceCommand: vi.fn(),
  getLogs: vi.fn(),
}))

vi.mock('../lib/api', () => ({
  api: {
    listPolicies: mocks.listPolicies,
    getPolicy: mocks.getPolicy,
    getComplianceSnapshot: mocks.getComplianceSnapshot,
    listRuns: mocks.listRuns,
    listComplianceExceptions: mocks.listComplianceExceptions,
    listProofExposureWindows: mocks.listProofExposureWindows,
    createComplianceException: mocks.createComplianceException,
    approveComplianceException: mocks.approveComplianceException,
    revokeComplianceException: mocks.revokeComplianceException,
    createProofExport: mocks.createProofExport,
    getProofExportDownloadPath: mocks.getProofExportDownloadPath,
  },
  fetchAllDevicesPaged: mocks.fetchAllDevicesPaged,
}))

vi.mock('../lib/adminApi', () => ({
  enqueueDeviceCommand: mocks.enqueueDeviceCommand,
  listAuditEvents: mocks.listAuditEvents,
}))

vi.mock('../api/logs', () => ({
  getLogs: mocks.getLogs,
}))

vi.mock('../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' }),
}))

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <MemoryRouter initialEntries={['/compliance']}>
          <Routes>
            <Route path="/compliance" element={<CompliancePage />} />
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

describe('CompliancePage drilldown', () => {
  test('links drilldown to baseline pack and mapped resource policy detail', async () => {
    mocks.listPolicies.mockResolvedValue({
      items: [{ id: 'pack-1', name: 'Windows Baseline', schema_version: '1' }],
    })
    mocks.getPolicy.mockResolvedValue({
      id: 'pack-1',
      name: 'Windows Baseline',
      document: {
        resources: [
          {
            type: 'winget.package',
            resource_id: 'pkg-webex',
            resource_name: 'Webex policy package',
            package_id: 'Cisco.Webex',
            ensure: 'present',
            controls: [{ framework: 'CIS', control_id: '1.1' }],
          },
        ],
      },
    })
    mocks.getComplianceSnapshot.mockResolvedValue({
      control_summary: [
        {
          framework: 'CIS',
          control_id: '1.1',
          title: 'Ensure baseline mapping exists',
          severity: 'high',
          last_evidence_at: '2026-03-10T00:00:00Z',
          compliant: 1,
          noncompliant: 1,
          unknown: 0,
          exceptions: 0,
          total_devices: 2,
          closure_stage: 'targeted',
          closure_counts: {
            detected: 0,
            policy_mapped: 1,
            targeted: 1,
            enforced: 0,
            validated: 0,
            evidenced: 0,
          },
        },
      ],
      device_summary: [
        {
          device_id: 'dev-1',
          controls: [
            {
              framework: 'CIS',
              control_id: '1.1',
              status: 'noncompliant',
              last_evidence_at: '2026-03-10T00:00:00Z',
              evidence_id: 'evidence-1',
              closure_stage: 'targeted',
              closure_blockers: ['Pending apply run'],
            },
          ],
        },
      ],
    })
    mocks.listRuns.mockResolvedValue({ items: [] })
    mocks.listComplianceExceptions.mockResolvedValue({ items: [] })
    mocks.listProofExposureWindows.mockResolvedValue({ summary: { open: 0, remediated: 0 }, items: [] })
    mocks.fetchAllDevicesPaged.mockResolvedValue([{ id: 'dev-1', hostname: 'HOST-1' }])
    mocks.listAuditEvents.mockResolvedValue({ items: [], next_cursor: null })
    mocks.getProofExportDownloadPath.mockReturnValue('/proof/export')

    renderPage()

    await screen.findByText('Control posture')
    await userEvent.click(await screen.findByRole('button', { name: /drilldown/i }))

    await screen.findByText('Control dossier')
    await userEvent.click(screen.getByRole('tab', { name: /policy linkage/i }))

    const baselineLinks = await screen.findAllByRole('link', { name: /^open baseline pack$/i })
    expect(baselineLinks[0]).toHaveAttribute('href', '/policies/pack-1')

    const resourceLink = await screen.findByRole('link', { name: /open in policy/i })
    expect(resourceLink).toHaveAttribute('href', '/policies/pack-1?resourceId=pkg-webex')
  })
})
