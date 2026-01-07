import { Navigate, Route, Routes } from 'react-router-dom'
import { loadSession } from './lib/auth'
import LoginPage from './pages/LoginPage'
import DevicesPage from './pages/DevicesPage'
import DeviceDetailPage from './pages/DeviceDetailPage'
import PoliciesPage from './pages/PoliciesPage'
import PolicyDetailPage from './pages/PolicyDetailPage'
import DashboardPage from './pages/DashboardPage'
import RunsPage from './pages/RunsPage'
import ReportsPage from './pages/ReportsPage'
import ScriptLibraryPage from './pages/ScriptLibraryPage'
import SettingsPage from './pages/SettingsPage'
import SoftwareLibraryPage from './pages/SoftwareLibraryPage'
import AdminDashboardPage from './pages/AdminDashboardPage'
import Shell from './layout/Shell'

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
        <Route path="devices" element={<DevicesPage />} />
        <Route path="devices/:deviceId" element={<DeviceDetailPage />} />
        <Route path="policies" element={<PoliciesPage />} />
        <Route path="policies/:policyId" element={<PolicyDetailPage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="software-library" element={<SoftwareLibraryPage />} />
        <Route path="script-library" element={<ScriptLibraryPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        {/* Not in navbar yet: visit /admin-dashboard */}
        <Route path="admin-dashboard" element={<AdminDashboardPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
