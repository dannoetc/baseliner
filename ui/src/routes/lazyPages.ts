import { lazy } from 'react'

const loginPageLoader = () => import('../pages/LoginPage')
const dashboardPageLoader = () => import('../pages/DashboardPage')
const incidentCenterPageLoader = () => import('../pages/IncidentCenterPage')
const devicesPageLoader = () => import('../pages/DevicesPage')
const deviceDetailPageLoader = () => import('../pages/DeviceDetailPage')
const policyCenterPageLoader = () => import('../pages/PolicyCenterPage')
const policyDetailPageLoader = () => import('../pages/PolicyDetailPage')
const runsPageLoader = () => import('../pages/RunsPage')
const libraryCenterPageLoader = () => import('../pages/LibraryCenterPage')
const reportsPageLoader = () => import('../pages/ReportsPage')
const incidentsPageLoader = () => import('../pages/IncidentsPage')
const logsPageLoader = () => import('../pages/LogsPage')
const compliancePageLoader = () => import('../pages/CompliancePage')
const settingsPageLoader = () => import('../pages/SettingsPage')
const opsLayoutLoader = () => import('../components/ops/OpsLayout')
const opsOverviewPageLoader = () => import('../pages/ops/OpsOverviewPage')
const opsTenantsPageLoader = () => import('../pages/ops/OpsTenantsPage')
const opsIntegrationsPageLoader = () => import('../pages/ops/OpsIntegrationsPage')
const opsAccessPageLoader = () => import('../pages/ops/OpsAccessPage')
const opsEnrollmentPageLoader = () => import('../pages/ops/OpsEnrollmentPage')
const opsAuditPageLoader = () => import('../pages/ops/OpsAuditPage')
const opsOperationsPageLoader = () => import('../pages/ops/OpsOperationsPage')
const opsSettingsPageLoader = () => import('../pages/ops/OpsSettingsPage')
const opsWorkflowsPageLoader = () => import('../pages/ops/OpsWorkflowsPage')

export const LoginPage = lazy(loginPageLoader)
export const DashboardPage = lazy(dashboardPageLoader)
export const IncidentCenterPage = lazy(incidentCenterPageLoader)
export const DevicesPage = lazy(devicesPageLoader)
export const DeviceDetailPage = lazy(deviceDetailPageLoader)
export const PolicyCenterPage = lazy(policyCenterPageLoader)
export const PolicyDetailPage = lazy(policyDetailPageLoader)
export const RunsPage = lazy(runsPageLoader)
export const LibraryCenterPage = lazy(libraryCenterPageLoader)
export const ReportsPage = lazy(reportsPageLoader)
export const IncidentsPage = lazy(incidentsPageLoader)
export const LogsPage = lazy(logsPageLoader)
export const CompliancePage = lazy(compliancePageLoader)
export const SettingsPage = lazy(settingsPageLoader)
export const OpsLayout = lazy(opsLayoutLoader)
export const OpsOverviewPage = lazy(opsOverviewPageLoader)
export const OpsTenantsPage = lazy(opsTenantsPageLoader)
export const OpsIntegrationsPage = lazy(opsIntegrationsPageLoader)
export const OpsAccessPage = lazy(opsAccessPageLoader)
export const OpsEnrollmentPage = lazy(opsEnrollmentPageLoader)
export const OpsAuditPage = lazy(opsAuditPageLoader)
export const OpsOperationsPage = lazy(opsOperationsPageLoader)
export const OpsSettingsPage = lazy(opsSettingsPageLoader)
export const OpsWorkflowsPage = lazy(opsWorkflowsPageLoader)

const uiRoutePrefetchLoaders: Record<string, () => Promise<unknown>> = {
  '/login': loginPageLoader,
  '/dashboard': dashboardPageLoader,
  '/incident-center': incidentCenterPageLoader,
  '/devices': devicesPageLoader,
  '/policies': policyCenterPageLoader,
  '/runs': runsPageLoader,
  '/library': libraryCenterPageLoader,
  '/reports': reportsPageLoader,
  '/incidents': incidentsPageLoader,
  '/logs': logsPageLoader,
  '/compliance': compliancePageLoader,
  '/settings': settingsPageLoader,
  '/ops': opsOverviewPageLoader,
  '/ops/tenants': opsTenantsPageLoader,
  '/ops/integrations': opsIntegrationsPageLoader,
  '/ops/access': opsAccessPageLoader,
  '/ops/enrollment': opsEnrollmentPageLoader,
  '/ops/audit': opsAuditPageLoader,
  '/ops/operations': opsOperationsPageLoader,
  '/ops/settings': opsSettingsPageLoader,
  '/ops/workflows': opsWorkflowsPageLoader,
}

const prefetchedUiRoutes = new Set<string>()

export function prefetchUiRoute(route: string) {
  const normalizedRoute = route.split('?')[0]
  const loader = uiRoutePrefetchLoaders[normalizedRoute]
  if (!loader || prefetchedUiRoutes.has(normalizedRoute)) return
  prefetchedUiRoutes.add(normalizedRoute)
  void loader()
}
