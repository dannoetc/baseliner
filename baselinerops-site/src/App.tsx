import { Navigate, Route, Routes } from 'react-router-dom'
import ScrollManager from './components/ScrollManager'
import SiteLayout from './components/SiteLayout'
import HomePage from './pages/HomePage'
import IntegrationsPage from './pages/IntegrationsPage'
import PlatformPage from './pages/PlatformPage'
import ResourcesPage from './pages/ResourcesPage'
import SolutionsPage from './pages/SolutionsPage'

export default function App() {
  return (
    <>
      <ScrollManager />
      <Routes>
        <Route element={<SiteLayout />}>
          <Route index element={<HomePage />} />
          <Route path="solutions" element={<SolutionsPage />} />
          <Route path="platform" element={<PlatformPage />} />
          <Route path="integrations" element={<IntegrationsPage />} />
          <Route path="resources" element={<ResourcesPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  )
}
