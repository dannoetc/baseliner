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
import SettingsPage from './pages/SettingsPage'
import SoftwareLibraryPage from './pages/SoftwareLibraryPage'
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
        path="/"
        element={
          <RequireAuth>
            <Shell>
              <Navigate to="/dashboard" replace />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/dashboard"
        element={
          <RequireAuth>
            <Shell title="Dashboard">
              <DashboardPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/devices"
        element={
          <RequireAuth>
            <Shell title="Devices">
              <DevicesPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/devices/:deviceId"
        element={
          <RequireAuth>
            <Shell title="Devices">
              <DeviceDetailPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/policies"
        element={
          <RequireAuth>
            <Shell title="Policies">
              <PoliciesPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/policies/:policyId"
        element={
          <RequireAuth>
            <Shell title="Policies">
              <PolicyDetailPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/runs"
        element={
          <RequireAuth>
            <Shell title="Runs">
            <RunsPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/software-library"
        element={
          <RequireAuth>
            <Shell title="Software Library">
              <SoftwareLibraryPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/reports"
        element={
          <RequireAuth>
            <Shell title="Reports">
              <ReportsPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route
        path="/settings"
        element={
          <RequireAuth>
            <Shell title="Settings">
              <SettingsPage />
            </Shell>
          </RequireAuth>
        }
      />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
