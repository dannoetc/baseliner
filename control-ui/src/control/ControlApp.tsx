import { Navigate, Route, Routes } from 'react-router-dom'
import { Loader, Stack } from '@mantine/core'
import { Suspense, useEffect, useState } from 'react'
import { ApiError, controlApi } from './lib/api'
import ControlShell from './layout/ControlShell'
import {
  AuditPage,
  DashboardPage,
  DatabasePage,
  FeedPublisherPage,
  FeedRevisionDetailPage,
  InstanceDetailPage,
  InstancesPage,
  IntegrationsPage,
  LibraryPage,
  LibraryScriptDetailPage,
  LibrarySoftwareDetailPage,
  LoginPage,
  NodesPage,
  ReportsPage,
  SettingsPage,
  UsersPage,
} from './routes/lazyPages'

export default function ControlApp() {
  const [authState, setAuthState] = useState<'loading' | 'ready' | 'unauthorized'>('loading')

  useEffect(() => {
    let active = true
    const run = async () => {
      try {
        await controlApi.me()
        if (active) setAuthState('ready')
      } catch (error) {
        if (active) {
          if (error instanceof ApiError && error.status === 401) {
            setAuthState('unauthorized')
          } else {
            setAuthState('unauthorized')
          }
        }
      }
    }
    void run()
    return () => {
      active = false
    }
  }, [])

  if (authState === 'loading') {
    return (
      <Stack align="center" justify="center" style={{ minHeight: '100vh' }}>
        <Loader />
      </Stack>
    )
  }

  if (authState === 'unauthorized') {
    return <LoginPage onAuthenticated={() => setAuthState('ready')} />
  }

  return (
    <Suspense
      fallback={
        <Stack align="center" justify="center" style={{ minHeight: '100vh' }}>
          <Loader color="olive" />
        </Stack>
      }
    >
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
          <Route path="reports" element={<ReportsPage />} />
          <Route path="integrations" element={<IntegrationsPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </Suspense>
  )
}
