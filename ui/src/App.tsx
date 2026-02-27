import { Navigate, Route, Routes } from 'react-router-dom'
import { loadSession } from './lib/auth'
import LoginPage from './pages/LoginPage'
import DevicesPage from './pages/DevicesPage'
import DeviceDetailPage from './pages/DeviceDetailPage'
import PolicyCenterPage from './pages/PolicyCenterPage'
import PolicyDetailPage from './pages/PolicyDetailPage'
import DashboardPage from './pages/DashboardPage'
import IncidentCenterPage from './pages/IncidentCenterPage'
import RunsPage from './pages/RunsPage'
import ReportsPage from './pages/ReportsPage'
import IncidentsPage from './pages/IncidentsPage'
import SettingsPage from './pages/SettingsPage'
import Shell from './layout/Shell'
import LibraryCenterPage from './pages/LibraryCenterPage'
import LogsPage from './pages/LogsPage'
import CompliancePage from './pages/CompliancePage'
import OpsLayout from './components/ops/OpsLayout'
import OpsOverviewPage from './pages/ops/OpsOverviewPage'
import OpsTenantsPage from './pages/ops/OpsTenantsPage'
import OpsIntegrationsPage from './pages/ops/OpsIntegrationsPage'
import OpsAccessPage from './pages/ops/OpsAccessPage'
import OpsEnrollmentPage from './pages/ops/OpsEnrollmentPage'
import OpsAuditPage from './pages/ops/OpsAuditPage'
import OpsMaintenancePage from './pages/ops/OpsMaintenancePage'
import OpsSettingsPage from './pages/ops/OpsSettingsPage'

function RequireAuth({ children }: { children: React.ReactNode }) {
  const session = loadSession()
  if (!session) return <Navigate to="/login" replace />
  return <>{children}</>
}

export default function App() {
  return (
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
          <Route path="maintenance" element={<OpsMaintenancePage />} />
          <Route path="settings" element={<OpsSettingsPage />} />
        </Route>
        <Route path="admin-dashboard" element={<Navigate to="/ops" replace />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
