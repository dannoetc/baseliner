import { lazy } from 'react'

const dashboardPageLoader = () => import('../pages/DashboardPage')
const instancesPageLoader = () => import('../pages/InstancesPage')
const instanceDetailPageLoader = () => import('../pages/InstanceDetailPage')
const libraryPageLoader = () => import('../pages/LibraryPage')
const librarySoftwareDetailPageLoader = () => import('../pages/LibrarySoftwareDetailPage')
const libraryScriptDetailPageLoader = () => import('../pages/LibraryScriptDetailPage')
const feedPublisherPageLoader = () => import('../pages/FeedPublisherPage')
const feedRevisionDetailPageLoader = () => import('../pages/FeedRevisionDetailPage')
const auditPageLoader = () => import('../pages/AuditPage')
const usersPageLoader = () => import('../pages/UsersPage')
const settingsPageLoader = () => import('../pages/SettingsPage')
const nodesPageLoader = () => import('../pages/NodesPage')
const databasePageLoader = () => import('../pages/DatabasePage')
const reportsPageLoader = () => import('../pages/ReportsPage')
const integrationsPageLoader = () => import('../pages/IntegrationsPage')
const loginPageLoader = () => import('../pages/LoginPage')

export const DashboardPage = lazy(dashboardPageLoader)
export const InstancesPage = lazy(instancesPageLoader)
export const InstanceDetailPage = lazy(instanceDetailPageLoader)
export const LibraryPage = lazy(libraryPageLoader)
export const LibrarySoftwareDetailPage = lazy(librarySoftwareDetailPageLoader)
export const LibraryScriptDetailPage = lazy(libraryScriptDetailPageLoader)
export const FeedPublisherPage = lazy(feedPublisherPageLoader)
export const FeedRevisionDetailPage = lazy(feedRevisionDetailPageLoader)
export const AuditPage = lazy(auditPageLoader)
export const UsersPage = lazy(usersPageLoader)
export const SettingsPage = lazy(settingsPageLoader)
export const NodesPage = lazy(nodesPageLoader)
export const DatabasePage = lazy(databasePageLoader)
export const ReportsPage = lazy(reportsPageLoader)
export const IntegrationsPage = lazy(integrationsPageLoader)
export const LoginPage = lazy(loginPageLoader)

const controlRoutePrefetchLoaders: Record<string, () => Promise<unknown>> = {
  '/dashboard': dashboardPageLoader,
  '/instances': instancesPageLoader,
  '/library': libraryPageLoader,
  '/feed': feedPublisherPageLoader,
  '/audit': auditPageLoader,
  '/users': usersPageLoader,
  '/nodes': nodesPageLoader,
  '/database': databasePageLoader,
  '/reports': reportsPageLoader,
  '/integrations': integrationsPageLoader,
  '/settings': settingsPageLoader,
}

const prefetchedControlRoutes = new Set<string>()

export function prefetchControlRoute(route: string) {
  const normalizedRoute = route.split('?')[0]
  const loader = controlRoutePrefetchLoaders[normalizedRoute]
  if (!loader || prefetchedControlRoutes.has(normalizedRoute)) return
  prefetchedControlRoutes.add(normalizedRoute)
  void loader()
}
