import type {
  DashboardWindow,
  IncidentCenterFilterStatus,
  IncidentSeverity,
} from '../lib/api'

export type IncidentCenterTab = 'triage' | 'queue' | 'catalog' | 'insights'

export type IncidentCenterQueryState = {
  window: DashboardWindow
  status: IncidentCenterFilterStatus
  severity: IncidentSeverity
  search: string
  incidentId: string | null
  tab: IncidentCenterTab
  source: string | null
}

export const INCIDENT_CENTER_DEFAULT_QUERY_STATE: IncidentCenterQueryState = {
  window: '24h',
  status: 'active',
  severity: 'all',
  search: '',
  incidentId: null,
  tab: 'triage',
  source: null,
}

const WINDOW_VALUES: DashboardWindow[] = ['24h', '7d']
const STATUS_VALUES: IncidentCenterFilterStatus[] = [
  'active',
  'all',
  'open',
  'acknowledged',
  'silenced',
  'resolved',
]
const SEVERITY_VALUES: IncidentSeverity[] = ['all', 'critical', 'warning', 'info']
const TAB_VALUES: IncidentCenterTab[] = ['triage', 'queue', 'catalog', 'insights']

const isWindow = (value: string): value is DashboardWindow =>
  WINDOW_VALUES.includes(value as DashboardWindow)

const isStatus = (value: string): value is IncidentCenterFilterStatus =>
  STATUS_VALUES.includes(value as IncidentCenterFilterStatus)

const isSeverity = (value: string): value is IncidentSeverity =>
  SEVERITY_VALUES.includes(value as IncidentSeverity)

const isTab = (value: string): value is IncidentCenterTab =>
  TAB_VALUES.includes(value as IncidentCenterTab)

const normalizeNullableText = (value: string | null) => {
  const normalized = String(value || '').trim()
  return normalized.length ? normalized : null
}

export function parseIncidentCenterQueryState(
  params: URLSearchParams,
): IncidentCenterQueryState {
  const windowParam = String(params.get('window') || '').trim()
  const statusParam = String(params.get('status') || '').trim().toLowerCase()
  const severityParam = String(params.get('severity') || '').trim().toLowerCase()
  const tabParam = String(params.get('tab') || '').trim().toLowerCase()
  const searchParam = String(params.get('search') || '').trim()

  return {
    window: isWindow(windowParam) ? windowParam : INCIDENT_CENTER_DEFAULT_QUERY_STATE.window,
    status: isStatus(statusParam)
      ? statusParam
      : INCIDENT_CENTER_DEFAULT_QUERY_STATE.status,
    severity: isSeverity(severityParam)
      ? severityParam
      : INCIDENT_CENTER_DEFAULT_QUERY_STATE.severity,
    search: searchParam,
    incidentId: normalizeNullableText(params.get('incidentId')),
    tab: isTab(tabParam) ? tabParam : INCIDENT_CENTER_DEFAULT_QUERY_STATE.tab,
    source: normalizeNullableText(params.get('source')),
  }
}

export function buildIncidentCenterQueryStateParams(
  input: Partial<IncidentCenterQueryState>,
): URLSearchParams {
  const params = new URLSearchParams()
  const state = { ...INCIDENT_CENTER_DEFAULT_QUERY_STATE, ...input }

  if (state.window !== INCIDENT_CENTER_DEFAULT_QUERY_STATE.window) {
    params.set('window', state.window)
  }
  if (state.status !== INCIDENT_CENTER_DEFAULT_QUERY_STATE.status) {
    params.set('status', state.status)
  }
  if (state.severity !== INCIDENT_CENTER_DEFAULT_QUERY_STATE.severity) {
    params.set('severity', state.severity)
  }
  if (state.search.trim()) {
    params.set('search', state.search.trim())
  }
  if (state.incidentId) {
    params.set('incidentId', state.incidentId)
  }
  if (state.tab !== INCIDENT_CENTER_DEFAULT_QUERY_STATE.tab) {
    params.set('tab', state.tab)
  }
  if (state.source) {
    params.set('source', state.source)
  }

  return params
}

export function buildIncidentCenterHref(
  input: Partial<IncidentCenterQueryState> = {},
): string {
  const query = buildIncidentCenterQueryStateParams(input).toString()
  return query ? `/incident-center?${query}` : '/incident-center'
}
