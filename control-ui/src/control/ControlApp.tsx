import { Navigate, Route, Routes } from 'react-router-dom'
import ControlShell from './layout/ControlShell'
import DashboardPage from './pages/DashboardPage'
import InstancesPage from './pages/InstancesPage'
import InstanceDetailPage from './pages/InstanceDetailPage'
import LibraryPage from './pages/LibraryPage'
import LibrarySoftwareDetailPage from './pages/LibrarySoftwareDetailPage'
import LibraryScriptDetailPage from './pages/LibraryScriptDetailPage'
import FeedPublisherPage from './pages/FeedPublisherPage'
import FeedRevisionDetailPage from './pages/FeedRevisionDetailPage'
import AuditPage from './pages/AuditPage'
import UsersPage from './pages/UsersPage'
import SettingsPage from './pages/SettingsPage'
import NodesPage from './pages/NodesPage'
import DatabasePage from './pages/DatabasePage'

export default function ControlApp() {
  return (
    <Routes>
      <Route element={<ControlShell />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="instances" element={<InstancesPage />} />
        <Route path="instances/:instanceId" element={<InstanceDetailPage />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="library/software/:softwareId" element={<LibrarySoftwareDetailPage />} />
        <Route path="library/scripts/:scriptId" element={<LibraryScriptDetailPage />} />
        <Route path="feed" element={<FeedPublisherPage />} />
        <Route path="feed/revisions/:channel/:revision" element={<FeedRevisionDetailPage />} />
        <Route path="audit" element={<AuditPage />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="nodes" element={<NodesPage />} />
        <Route path="database" element={<DatabasePage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}
