import { Loader, Stack } from '@mantine/core'
import { Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { loadSession } from './lib/auth'
import Shell from './layout/Shell'
import {
  CompliancePage,
  DashboardPage,
  DeviceDetailPage,
  DevicesPage,
  IncidentCenterPage,
  IncidentsPage,
  LibraryCenterPage,
  LoginPage,
  LogsPage,
  OpsAccessPage,
  OpsAuditPage,
  OpsEnrollmentPage,
  OpsIntegrationsPage,
  OpsLayout,
  OpsOperationsPage,
  OpsOverviewPage,
  OpsSettingsPage,
  OpsTenantsPage,
  OpsWorkflowsPage,
  PolicyCenterPage,
  PolicyDetailPage,
  ReportsPage,
  RunsPage,
  SettingsPage,
} from './routes/lazyPages'

function RequireAuth({ children }: { children: React.ReactNode }) {
  const session = loadSession()
  if (!session) return <Navigate to="/login" replace />
  return <>{children}</>
}

export default function App() {
  const routeFallback = (
    <Stack align="center" justify="center" style={{ minHeight: '100vh' }}>
      <Loader color="olive" />
    </Stack>
  )

  return (
    <Suspense fallback={routeFallback}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          element={
            <RequireAuth>
              <Shell />
            </RequireAuth>
          }
        >
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="incident-center" element={<IncidentCenterPage />} />
          <Route path="devices" element={<DevicesPage />} />
          <Route path="devices/:deviceId" element={<DeviceDetailPage />} />
          <Route path="policies" element={<PolicyCenterPage />} />
          <Route path="policy-center" element={<Navigate to="/policies" replace />} />
          <Route path="policies/:policyId" element={<PolicyDetailPage />} />
          <Route path="runs" element={<RunsPage />} />
          <Route path="library" element={<LibraryCenterPage />} />
          <Route path="software-library" element={<Navigate to="/library?tab=software" replace />} />
          <Route path="script-library" element={<Navigate to="/library?tab=scripts" replace />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="incidents" element={<IncidentsPage />} />
          <Route path="logs" element={<LogsPage />} />
          <Route path="compliance" element={<CompliancePage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="ops" element={<OpsLayout />}>
            <Route index element={<OpsOverviewPage />} />
            <Route path="tenants" element={<OpsTenantsPage />} />
            <Route path="integrations" element={<OpsIntegrationsPage />} />
            <Route path="access" element={<OpsAccessPage />} />
            <Route path="onboarding" element={<Navigate to="/policies?tab=onboarding" replace />} />
          <Route path="enrollment" element={<OpsEnrollmentPage />} />
          <Route path="audit" element={<OpsAuditPage />} />
          <Route path="operations" element={<OpsOperationsPage />} />
          <Route path="workflows" element={<OpsWorkflowsPage />} />
          <Route path="maintenance" element={<Navigate to="/ops/operations" replace />} />
          <Route path="settings" element={<OpsSettingsPage />} />
        </Route>
          <Route path="admin-dashboard" element={<Navigate to="/ops" replace />} />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
