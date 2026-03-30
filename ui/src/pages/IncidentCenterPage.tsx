import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Collapse,
  Divider,
  Grid,
  Group,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
  UnstyledButton,
} from '@mantine/core'
import {
  IconArrowUpRight,
  IconBolt,
  IconCheck,
  IconChecks,
  IconChevronDown,
  IconChevronUp,
  IconClock,
  IconDeviceDesktop,
  IconEdit,
  IconFilter,
  IconPlayerPlay,
  IconRefresh,
  IconSend,
  IconShield,
} from '@tabler/icons-react'
import {
  api,
  type DashboardWindow,
  type IncidentCenterActionQueueItem,
  type IncidentCenterFilterStatus,
  type IncidentCenterIncident,
  type IncidentCenterIncidentDetailResponse,
  type IncidentCenterTimelineEvent,
  type IncidentSeverity,
  type RemediationActionSpec,
  type RemediationCatalogItem,
  type ScriptLibraryListItem,
} from '../lib/api'
import * as adminApi from '../lib/adminApi'
import { loadSession } from '../lib/auth'
import {
  getIntegrationInsightAffectedAssetLabels,
  getIntegrationInsightAffectedAssets,
} from '../lib/integrationInsights'
import RemediationActionBuilderModal from '../components/remediation/RemediationActionBuilderModal'
import {
  buildIncidentCenterHref,
  parseIncidentCenterQueryState,
} from './incidentCenterQueryState'
import classes from './IncidentCenterPage.module.css'

const LIMIT = 200
const LOAD_TIMEOUT_MS = 12000
const ACTION_STATE_SAMPLE_LIMIT = 3

async function withLoadTimeout<T>(label: string, promise: Promise<T>, timeoutMs = LOAD_TIMEOUT_MS): Promise<T> {
  return await Promise.race([
    promise,
    new Promise<T>((_, reject) => {
      window.setTimeout(() => reject(new Error(`${label} timed out`)), timeoutMs)
    }),
  ])
}

const severityColor = (severity: string) => {
  if (severity === 'Critical') return 'red'
  if (severity === 'Warning') return 'orange'
  return 'gray'
}

const scoreColor = (score: number) => {
  if (score >= 130) return 'red'
  if (score >= 85) return 'orange'
  return 'olive'
}

const stateColor = (state: string) => {
  const value = String(state || '').toLowerCase()
  if (value === 'resolved' || value === 'closed') return 'green'
  if (value === 'suppressed' || value === 'silenced') return 'blue'
  if (value === 'acknowledged' || value === 'monitoring') return 'yellow'
  if (value === 'new' || value === 'triaging' || value === 'in_progress' || value === 'open') return 'red'
  return 'gray'
}

const normalizedWorkflowStatus = (value: string) => {
  const status = String(value || '').toLowerCase()
  if (status === 'snoozed') return 'silenced'
  return status
}

const isActiveWorkflowStatus = (value: string) => {
  const status = normalizedWorkflowStatus(value)
  return ['open', 'acknowledged', 'new', 'triaging', 'in_progress', 'monitoring'].includes(status)
}

const timelineLaneForEvent = (event: IncidentCenterTimelineEvent) => {
  const type = String(event.type || '').toLowerCase()
  if (type === 'remediation_run') return 'remediation' as const
  if (type.startsWith('detection') || type.includes('signal') || type.includes('finding')) {
    return 'detection' as const
  }
  return 'human' as const
}

const formatDateTime = (value?: string | null) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: '2-digit',
    hour: 'numeric',
    minute: '2-digit',
  }).format(dt)
}

const formatRelativeTime = (value?: string | null) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  const mins = Math.round((Date.now() - dt.getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.round(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.round(hrs / 24)
  return `${days}d ago`
}

const formatExposureDuration = (seconds?: number | null) => {
  if (!seconds || seconds <= 0) return '—'
  if (seconds < 60) return `${seconds}s`
  const mins = Math.floor(seconds / 60)
  if (mins < 60) return `${mins}m`
  const hours = Math.floor(mins / 60)
  return `${hours}h ${mins % 60}m`
}

const confidenceTone = (score: number) => {
  if (score >= 85) return 'green'
  if (score >= 60) return 'yellow'
  return 'orange'
}

const integrationSeverityColor = (severity: string) => {
  const value = String(severity || '').toLowerCase()
  if (value === 'critical' || value === 'high') return 'red'
  if (value === 'medium' || value === 'warning') return 'orange'
  if (value === 'low' || value === 'accepted') return 'yellow'
  return 'blue'
}

const integrationStatusColor = (status: string) => {
  const value = String(status || '').toLowerCase()
  if (value === 'resolved') return 'green'
  if (value === 'dismissed') return 'gray'
  if (value === 'accepted' || value === 'remediating' || value === 'in_progress') return 'yellow'
  return 'red'
}

const providerLabel = (provider: string) => {
  const value = String(provider || '').toLowerCase()
  if (value === 'defender') return 'Microsoft Defender'
  if (value === 'microsoft365') return 'Microsoft 365'
  return value ? `${value.charAt(0).toUpperCase()}${value.slice(1)}` : 'Integration'
}

const formatSoftwareLabel = (insight: adminApi.IntegrationInsightSummary) => {
  const vendor = String(insight.software_vendor || '').trim()
  const name = String(insight.software_name || '').trim()
  if (vendor && name) return `${vendor} ${name}`
  return name || vendor || insight.title
}

const formatRecommendationLabel = (insight: adminApi.IntegrationInsightSummary) => {
  const currentVersion = String(insight.software_version || '').trim()
  const targetVersion = String(insight.recommended_version || '').trim()
  if (currentVersion && targetVersion) {
    return `Update ${formatSoftwareLabel(insight)} from ${currentVersion} to ${targetVersion}`
  }
  if (targetVersion) return `Move ${formatSoftwareLabel(insight)} to ${targetVersion}`
  return insight.summary || 'Review and remediate this signal.'
}

const formatAffectedAssetLabel = (asset: adminApi.IntegrationInsightAffectedAsset) =>
  asset.display_name || asset.device_id || asset.asset_external_id || 'Unnamed device'

const defaultScriptAction = (): RemediationActionSpec[] => [
  {
    action_type: 'command',
    title: 'Collect preflight',
    enabled: true,
    command_type: 'one_off',
    command_payload: {
      op: 'preflight_summary',
    },
  },
]

const actionLabel = (action: RemediationActionSpec, idx: number) => {
  const title = String(action.title || '').trim()
  if (title) return title
  if (action.action_type === 'script') return `Script action ${idx + 1}`
  if (action.action_type === 'api') return `API action ${idx + 1}`
  return `Command action ${idx + 1}`
}

const titleCaseToken = (value?: string | null) =>
  String(value || '')
    .trim()
    .split(/[\s._:-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')

const formatResourceTypeLabel = (value?: string | null) => {
  const normalized = titleCaseToken(value)
  return normalized.replace(/\bId\b/g, 'ID') || 'Resource'
}

const formatWorkflowLabel = (value?: string | null) => {
  const normalized = String(value || '').toLowerCase()
  if (normalized === 'in_progress') return 'In Progress'
  if (normalized === 'human_action') return 'Needs Operator Action'
  return titleCaseToken(value) || 'Unknown'
}

const parseQueueResourceReference = (value?: string | null) => {
  const text = String(value || '').trim()
  const match = text.match(/:\s*([a-z0-9_.-]+):(.*)$/i)
  if (!match) return null
  const resourceType = String(match[1] || '').trim()
  const resourceId = String(match[2] || '').trim()
  if (!resourceType || !resourceId) return null
  return { resourceType, resourceId }
}

const queueHeadline = (row: IncidentCenterActionQueueItem) => {
  const title = String(row.title || '').trim()
  if (row.item_type === 'approval') return 'Awaiting operator approval'
  if (title.toLowerCase().startsWith('remediation failed')) return 'Remediation failed'
  if (title.toLowerCase().startsWith('remediation paused')) return 'Remediation paused'
  if (row.item_type === 'critical_incident') return 'Critical incident needs action'
  return title.split(':')[0] || 'Operator action required'
}

const queueActionLabel = (row: IncidentCenterActionQueueItem) => {
  const title = String(row.title || '').trim()
  if (row.item_type === 'approval') return 'Approve queued remediation'
  if (title.toLowerCase().startsWith('remediation failed')) return 'Review failed remediation'
  if (title.toLowerCase().startsWith('remediation paused')) return 'Resume or redirect remediation'
  if (row.item_type === 'critical_incident') return 'Review critical incident workflow'
  return title.split(':')[0] || 'Review action'
}

const queueResourceSummary = (row: IncidentCenterActionQueueItem) => {
  const parsed = parseQueueResourceReference(row.title)
  if (!parsed) return null
  return {
    resourceTypeLabel: formatResourceTypeLabel(parsed.resourceType),
    resourceId: parsed.resourceId,
  }
}

const classifyQueueStage = (
  row: IncidentCenterActionQueueItem,
): 'awaitingApproval' | 'needsOperatorAction' | 'inFlight' | 'closed' => {
  const statusLower = String(row.status || '').toLowerCase()
  if (statusLower === 'pending' && row.item_type === 'approval') return 'awaitingApproval'
  if (['rejected', 'dismissed', 'completed'].includes(statusLower)) return 'closed'
  if (statusLower === 'pending' && row.item_type !== 'approval') return 'needsOperatorAction'
  return 'inFlight'
}

export default function IncidentCenterPage() {
  const tenantId = loadSession()?.tenantId ?? ''
  const [searchParams] = useSearchParams()
  const queryState = useMemo(
    () => parseIncidentCenterQueryState(searchParams),
    [searchParams]
  )
  const [windowValue, setWindowValue] = useState<DashboardWindow>(queryState.window)
  const [status, setStatus] = useState<IncidentCenterFilterStatus>(queryState.status)
  const [severity, setSeverity] = useState<IncidentSeverity>(queryState.severity)
  const [search, setSearch] = useState(queryState.search)
  const [items, setItems] = useState<IncidentCenterIncident[]>([])
  const [summary, setSummary] = useState<Record<string, number>>({})
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(
    queryState.incidentId
  )
  const [selectedIncidentIds, setSelectedIncidentIds] = useState<string[]>([])
  const [detail, setDetail] = useState<IncidentCenterIncidentDetailResponse | null>(null)
  const [timeline, setTimeline] = useState<IncidentCenterTimelineEvent[]>([])
  const [queueItems, setQueueItems] = useState<IncidentCenterActionQueueItem[]>([])
  const [catalogItems, setCatalogItems] = useState<RemediationCatalogItem[]>([])
  const [activeTab, setActiveTab] = useState<string>(queryState.tab)
  const [assigneeInput, setAssigneeInput] = useState('')
  const [memberOptions, setMemberOptions] = useState<Array<{ value: string; label: string }>>([])
  const [noteInput, setNoteInput] = useState('')
  const [suppressHours, setSuppressHours] = useState('4')
  const [creatingResourceType, setCreatingResourceType] = useState('device.health')
  const [creatingResourceId, setCreatingResourceId] = useState('')
  const [builderOpen, setBuilderOpen] = useState(false)
  const [builderMode, setBuilderMode] = useState<'create' | 'edit'>('create')
  const [builderTarget, setBuilderTarget] = useState<RemediationCatalogItem | null>(null)
  const [builderInitialActions, setBuilderInitialActions] = useState<RemediationActionSpec[]>(
    defaultScriptAction()
  )
  const [scriptOptions, setScriptOptions] = useState<Array<{ value: string; label: string }>>([])
  const [agentReleaseOptions, setAgentReleaseOptions] = useState<
    Array<{
      id: string
      version: string
      channel: string
      installer_kind: string
      artifact_storage_key: string
      sha256: string
    }>
  >([])
  const [integrationSignals, setIntegrationSignals] = useState<adminApi.IntegrationInsightSummary[]>(
    []
  )
  const [integrationSignalTotal, setIntegrationSignalTotal] = useState(0)
  const [selectedIntegrationSignalId, setSelectedIntegrationSignalId] = useState<string | null>(
    null
  )
  const [integrationPolicies, setIntegrationPolicies] = useState<
    adminApi.IntegrationRemediationPolicySummary[]
  >([])
  const [incidentStreamError, setIncidentStreamError] = useState('')
  const [catalogError, setCatalogError] = useState('')
  const [integrationSignalsError, setIntegrationSignalsError] = useState('')
  const [integrationPoliciesError, setIntegrationPoliciesError] = useState('')
  const [integrationPoliciesLoading, setIntegrationPoliciesLoading] = useState(false)
  const [expandedActionStateGroups, setExpandedActionStateGroups] = useState<Record<string, boolean>>({})
  const [loading, setLoading] = useState(true)
  const [mutating, setMutating] = useState(false)
  const [error, setError] = useState('')
  const [filtersOpen, setFiltersOpen] = useState(
    () =>
      queryState.window !== '24h' ||
      queryState.status !== 'active' ||
      queryState.severity !== 'all' ||
      queryState.search !== ''
  )
  const [evidencePacksOpen, setEvidencePacksOpen] = useState(false)
  const [recentActionsOpen, setRecentActionsOpen] = useState(false)
  const [timelinePanelOpen, setTimelinePanelOpen] = useState(false)

  useEffect(() => {
    setWindowValue(queryState.window)
    setStatus(queryState.status)
    setSeverity(queryState.severity)
    setSearch(queryState.search)
    setActiveTab(queryState.tab)
    if (queryState.incidentId) {
      setSelectedIncidentId(queryState.incidentId)
    }
  }, [
    queryState.incidentId,
    queryState.search,
    queryState.severity,
    queryState.status,
    queryState.tab,
    queryState.window,
  ])

  const loadCore = useCallback(async () => {
    setLoading(true)
    setError('')
    setIncidentStreamError('')
    setCatalogError('')
    setIntegrationSignalsError('')
    try {
      const [
        incidentsResult,
        queueResult,
        catalogResult,
        scriptsResult,
        releasesResult,
        integrationSignalsResult,
      ] = await Promise.allSettled([
        withLoadTimeout(
          'Incident stream',
          api.listIncidentCenterIncidents({
            window: windowValue,
            status,
            severity,
            search: search.trim(),
            limit: LIMIT,
            offset: 0,
          })
        ),
        withLoadTimeout('Action queue', api.getIncidentCenterActionQueue({ limit: 120 })),
        withLoadTimeout('Remediation catalog', api.listRemediationCatalog()),
        withLoadTimeout(
          'Script library',
          api.listScriptLibraryItems({
            limit: 400,
            offset: 0,
            include_inactive: false,
          })
        ),
        withLoadTimeout(
          'Agent releases',
          adminApi.listAgentReleases(tenantId, { limit: 200, offset: 0 })
        ),
        withLoadTimeout(
          'External signals',
          adminApi.listIntegrationInsights(tenantId, { limit: 30, offset: 0 })
        ),
      ])

      if (incidentsResult.status === 'fulfilled') {
        const incidentsResp = incidentsResult.value
        setItems(incidentsResp.items || [])
        setSummary(incidentsResp.summary || {})
        if ((incidentsResp.items || []).length) {
          setSelectedIncidentId((current) =>
            incidentsResp.items.some((row) => row.incident_id === current)
              ? current
              : incidentsResp.items[0].incident_id
          )
        } else {
          setSelectedIncidentId(null)
        }
      } else {
        console.error('Failed to load Incident Center incidents', incidentsResult.reason)
        setItems([])
        setSummary({})
        setSelectedIncidentId(null)
        setIncidentStreamError('Unable to load the incident stream right now.')
      }

      if (queueResult.status === 'fulfilled') {
        setQueueItems(queueResult.value.items || [])
      } else {
        console.error('Failed to load Incident Center action queue', queueResult.reason)
        setQueueItems([])
      }

      if (catalogResult.status === 'fulfilled') {
        setCatalogItems(catalogResult.value.items || [])
      } else {
        console.error('Failed to load remediation catalog', catalogResult.reason)
        setCatalogItems([])
        setCatalogError('Unable to load the remediation catalog right now.')
      }

      const scriptsResp =
        scriptsResult.status === 'fulfilled' ? scriptsResult.value : { items: [] as ScriptLibraryListItem[] }
      if (scriptsResult.status !== 'fulfilled') {
        console.error('Failed to load script library options for Incident Center', scriptsResult.reason)
      }
      const nextScriptOptions = ((scriptsResp.items || []) as ScriptLibraryListItem[])
        .filter((item) => !!item.active && String(item.language || '').toLowerCase() === 'powershell')
        .map((item) => ({
          value: item.id,
          label: `${item.name}${item.scope ? ` (${item.scope})` : ''}`,
        }))
        .sort((a, b) => a.label.localeCompare(b.label))
      setScriptOptions(nextScriptOptions)

      const releasesResp =
        releasesResult.status === 'fulfilled'
          ? releasesResult.value
          : { items: [] as adminApi.AgentReleaseSummary[] }
      if (releasesResult.status !== 'fulfilled') {
        console.error('Failed to load agent releases for Incident Center', releasesResult.reason)
      }
      setAgentReleaseOptions(
        ((releasesResp.items || []) as adminApi.AgentReleaseSummary[])
          .filter((row) => !!row.active)
          .map((row) => ({
            id: row.id,
            version: row.version,
            channel: row.channel,
            installer_kind: row.installer_kind,
            artifact_storage_key: row.artifact_storage_key,
            sha256: row.sha256,
          }))
      )

      if (integrationSignalsResult.status === 'fulfilled') {
        const integrationSignalsResp = integrationSignalsResult.value
        setIntegrationSignals(integrationSignalsResp.items || [])
        setIntegrationSignalTotal(integrationSignalsResp.total || 0)
      } else {
        console.error(
          'Failed to load integration insights for Incident Center',
          integrationSignalsResult.reason
        )
        setIntegrationSignals([])
        setIntegrationSignalTotal(0)
        setIntegrationSignalsError('Unable to load external integration signals.')
      }
    } finally {
      setLoading(false)
    }
  }, [windowValue, status, severity, search, tenantId])

  useEffect(() => {
    loadCore()
  }, [loadCore])

  useEffect(() => {
    if (!tenantId) {
      setMemberOptions([])
      return
    }
    let cancelled = false
    adminApi
      .listTenantMembers(tenantId)
      .then((members) => {
        if (cancelled) return
        setMemberOptions(
          members.map((member) => ({
            value: member.user_id,
            label:
              member.display_name?.trim() ||
              member.email ||
              member.user_id,
          }))
        )
      })
      .catch((err) => {
        console.error('Failed to load tenant members for incident assignment', err)
        if (!cancelled) setMemberOptions([])
      })
    return () => {
      cancelled = true
    }
  }, [tenantId])

  useEffect(() => {
    setSelectedIncidentIds((current) =>
      current.filter((incidentId) => items.some((item) => item.incident_id === incidentId))
    )
  }, [items])

  const selectedIncident = useMemo(
    () => items.find((item) => item.incident_id === selectedIncidentId) || items[0] || null,
    [items, selectedIncidentId]
  )

  const selectedIncidentSelection = useMemo(
    () => items.filter((item) => selectedIncidentIds.includes(item.incident_id)),
    [items, selectedIncidentIds]
  )

  const selectedIncidentScope = useMemo(() => {
    if (selectedIncidentIds.length > 0) return selectedIncidentIds
    if (selectedIncident?.incident_id) return [selectedIncident.incident_id]
    return []
  }, [selectedIncident?.incident_id, selectedIncidentIds])

  const selectedDeviceScope = useMemo(
    () =>
      items
        .filter((item) => selectedIncidentScope.includes(item.incident_id))
        .map((item) => item.entity.device_id)
        .filter((value): value is string => !!value),
    [items, selectedIncidentScope]
  )

  const selectedIntegrationSignal = useMemo(
    () =>
      integrationSignals.find((item) => item.id === selectedIntegrationSignalId) ||
      integrationSignals[0] ||
      null,
    [integrationSignals, selectedIntegrationSignalId]
  )

  useEffect(() => {
    if (!integrationSignals.length) {
      setSelectedIntegrationSignalId(null)
      return
    }
    setSelectedIntegrationSignalId((current) =>
      integrationSignals.some((item) => item.id === current) ? current : integrationSignals[0].id
    )
  }, [integrationSignals])

  useEffect(() => {
    if (!selectedIncident) {
      setDetail(null)
      setTimeline([])
      setAssigneeInput('')
      setNoteInput('')
      return
    }
    setAssigneeInput(selectedIncident.workflow.assignee_user_id || '')
    setNoteInput(selectedIncident.workflow.note || '')
    ;(async () => {
      try {
        const [detailResp, timelineResp] = await Promise.all([
          api.getIncidentCenterIncident(selectedIncident.incident_id, { window: windowValue }),
          api.getIncidentCenterTimeline(selectedIncident.incident_id, { window: windowValue }),
        ])
        setDetail(detailResp)
        setTimeline(timelineResp.items || [])
      } catch (err) {
        console.error('Failed to load selected incident detail', err)
        setDetail(null)
        setTimeline([])
      }
    })()
  }, [selectedIncident?.incident_id, windowValue])

  useEffect(() => {
    if (!tenantId || !selectedIntegrationSignal) {
      setIntegrationPolicies([])
      setIntegrationPoliciesError('')
      setIntegrationPoliciesLoading(false)
      return
    }
    let cancelled = false
    setIntegrationPoliciesLoading(true)
    setIntegrationPoliciesError('')
    adminApi
      .listIntegrationInsightRecommendedPolicies(tenantId, selectedIntegrationSignal.id)
      .then((resp) => {
        if (cancelled) return
        setIntegrationPolicies(resp.items || [])
      })
      .catch((err) => {
        console.error('Failed to load integration insight remediation policies', err)
        if (cancelled) return
        setIntegrationPolicies([])
        setIntegrationPoliciesError('Unable to load recommended policies for this signal.')
      })
      .finally(() => {
        if (cancelled) return
        setIntegrationPoliciesLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [tenantId, selectedIntegrationSignal?.id])

  const toggleIncidentSelection = useCallback((incidentId: string) => {
    setSelectedIncidentIds((current) =>
      current.includes(incidentId)
        ? current.filter((value) => value !== incidentId)
        : [...current, incidentId]
    )
  }, [])

  const clearIncidentSelection = useCallback(() => {
    setSelectedIncidentIds([])
  }, [])

  const selectAllVisibleIncidents = useCallback(() => {
    setSelectedIncidentIds(items.map((item) => item.incident_id))
  }, [items])

  const applyIncidentAction = useCallback(
    async (
      actionType:
        | 'acknowledge'
        | 'assign'
        | 'suppress'
        | 'resolve'
        | 'reopen'
        | 'add_note'
        | 'execute_remediation',
      extra: Record<string, unknown> = {}
    ) => {
      if (!selectedIncident) return
      if (actionType === 'assign' && !String(extra.assignee_user_id || '').trim()) {
        setError('Assignee is required.')
        return
      }
      setMutating(true)
      setError('')
      try {
        await api.postIncidentCenterAction(
          selectedIncident.incident_id,
          {
            action_type: actionType,
            note: noteInput || undefined,
            ...extra,
          },
          { window: windowValue }
        )
        await loadCore()
      } catch (err) {
        console.error('Incident action failed', err)
        setError('Incident action failed.')
      } finally {
        setMutating(false)
      }
    },
    [selectedIncident, noteInput, windowValue, loadCore]
  )

  const applyBulkIncidentAction = useCallback(
    async (
      actionType:
        | 'acknowledge'
        | 'assign'
        | 'suppress'
        | 'resolve'
        | 'reopen'
        | 'add_note',
      extra: Record<string, unknown> = {}
    ) => {
      const incidentIds =
        selectedIncidentIds.length > 0
          ? selectedIncidentIds
          : selectedIncident?.incident_id
            ? [selectedIncident.incident_id]
            : []
      if (!incidentIds.length) return
      if (actionType === 'assign' && !String(extra.assignee_user_id || '').trim()) {
        setError('Assignee is required.')
        return
      }
      setMutating(true)
      setError('')
      try {
        const results = await Promise.allSettled(
          incidentIds.map((incidentId) =>
            api.postIncidentCenterAction(
              incidentId,
              {
                action_type: actionType,
                note: noteInput || undefined,
                ...extra,
              },
              { window: windowValue }
            )
          )
        )
        const failures = results.filter((result) => result.status === 'rejected')
        if (failures.length) {
          throw new Error(`Bulk action failed for ${failures.length} incident(s).`)
        }
        await loadCore()
      } catch (err) {
        console.error('Bulk incident action failed', err)
        setError('Bulk incident action failed.')
      } finally {
        setMutating(false)
      }
    },
    [loadCore, noteInput, selectedIncident?.incident_id, selectedIncidentIds, windowValue]
  )

  const applyQueueDecision = useCallback(
    async (row: IncidentCenterActionQueueItem, decision: 'approve' | 'reject' | 'dismiss') => {
      setMutating(true)
      setError('')
      try {
        if (decision === 'approve') {
          await api.approveIncidentCenterQueueItem(row.item_id, { note: noteInput || undefined })
        } else if (decision === 'reject') {
          await api.rejectIncidentCenterQueueItem(row.item_id, { note: noteInput || undefined })
        } else {
          await api.dismissIncidentCenterQueueItem(row.item_id, { note: noteInput || undefined })
        }
        await loadCore()
      } catch (err) {
        console.error('Queue decision failed', err)
        setError('Failed to apply queue decision.')
      } finally {
        setMutating(false)
      }
    },
    [loadCore, noteInput]
  )

  const openCreateBuilder = useCallback(() => {
    if (!creatingResourceType.trim() || !creatingResourceId.trim()) {
      setError('Resource type and resource ID are required.')
      return
    }
    setBuilderMode('create')
    setBuilderTarget(null)
    setBuilderInitialActions(defaultScriptAction())
    setBuilderOpen(true)
  }, [creatingResourceId, creatingResourceType])

  const toggleCatalogEnabled = useCallback(async (row: RemediationCatalogItem) => {
    setMutating(true)
    setError('')
    try {
      await api.patchRemediationCatalogItem(row.remediation_id, {
        enabled: !row.enabled,
      })
      await loadCore()
    } catch (err) {
      console.error('Failed to update remediation catalog item', err)
      setError('Failed to update remediation catalog item.')
    } finally {
      setMutating(false)
    }
  }, [loadCore])

  const cloneCatalogItem = useCallback(async (row: RemediationCatalogItem) => {
    setMutating(true)
    setError('')
    try {
      await api.cloneRemediationCatalogItem(row.remediation_id)
      await loadCore()
    } catch (err) {
      console.error('Failed to clone remediation item', err)
      setError('Failed to clone remediation item.')
    } finally {
      setMutating(false)
    }
  }, [loadCore])

  const openCatalogEditor = useCallback((row: RemediationCatalogItem) => {
    setBuilderMode('edit')
    setBuilderTarget(row)
    setBuilderInitialActions((row.actions || []).length ? row.actions : defaultScriptAction())
    setBuilderOpen(true)
  }, [])

  const saveCatalogActions = useCallback(async (actions: RemediationActionSpec[]) => {
    setMutating(true)
    setError('')
    try {
      if (builderMode === 'create') {
        await api.createRemediationCatalogItem({
          resource_type: creatingResourceType.trim(),
          resource_id: creatingResourceId.trim(),
          enabled: true,
          actions,
          fix_params_json: {},
        })
        setCreatingResourceId('')
      } else if (builderTarget) {
        await api.patchRemediationCatalogItem(builderTarget.remediation_id, {
          actions,
        })
      }
      setBuilderOpen(false)
      setBuilderTarget(null)
      await loadCore()
    } catch (err) {
      console.error('Failed to update remediation action graph', err)
      setError('Failed to update remediation action graph.')
    } finally {
      setMutating(false)
    }
  }, [builderMode, builderTarget, creatingResourceId, creatingResourceType, loadCore])

  const executeCatalogItem = useCallback(async (row: RemediationCatalogItem) => {
    if (!selectedIncident?.entity.device_id) {
      setError('Select an incident with a device scope before launching remediation.')
      return
    }
    setMutating(true)
    setError('')
    try {
      await api.executeRemediation(
        {
          incident_id: selectedIncident.incident_id,
          remediation_id: row.remediation_id,
          device_id: selectedIncident.entity.device_id,
          resource_type: row.resource_type,
          resource_id: row.resource_id,
          note: noteInput || undefined,
        },
        { window: windowValue }
      )
      await loadCore()
    } catch (err) {
      console.error('Failed to execute remediation', err)
      setError('Failed to execute remediation.')
    } finally {
      setMutating(false)
    }
  }, [selectedIncident, noteInput, windowValue, loadCore])

  const applyIntegrationSignalAction = useCallback(
    async (action: 'accept' | 'dismiss' | 'remediate', policyId?: string) => {
      if (!tenantId || !selectedIntegrationSignal) return
      setMutating(true)
      setError('')
      try {
        if (action === 'accept') {
          await adminApi.acceptIntegrationInsight(tenantId, selectedIntegrationSignal.id)
        } else if (action === 'dismiss') {
          await adminApi.dismissIntegrationInsight(tenantId, selectedIntegrationSignal.id)
        } else if (policyId) {
          await adminApi.remediateIntegrationInsight(tenantId, selectedIntegrationSignal.id, {
            policy_id: policyId,
            mode: 'enforce',
            priority: Math.max(90, selectedIntegrationSignal.priority_score),
            reason: 'incident_center_external_signal_remediation',
          })
        }
        await loadCore()
      } catch (err) {
        console.error('Integration signal action failed', err)
        setError('Integration signal action failed.')
      } finally {
        setMutating(false)
      }
    },
    [loadCore, selectedIntegrationSignal, tenantId]
  )

  const insights = useMemo(() => {
    const criticalOpen = items.filter(
      (item) =>
        String(item.severity).toLowerCase() === 'critical' &&
        isActiveWorkflowStatus(item.workflow.status)
    ).length
    const pendingQueue = queueItems.filter(
      (item) => item.status === 'pending' && item.item_type === 'approval'
    ).length
    const enabledCatalog = catalogItems.filter((item) => item.enabled).length
    const automatedCoverage = catalogItems.length
      ? Math.round((enabledCatalog / Math.max(catalogItems.length, 1)) * 100)
      : 0
    return { criticalOpen, pendingQueue, enabledCatalog, automatedCoverage }
  }, [items, queueItems, catalogItems])

  const queueByStatus = useMemo(() => {
    const pending = queueItems.filter((item) => classifyQueueStage(item) === 'awaitingApproval')
    const approved = queueItems.filter((item) => classifyQueueStage(item) === 'inFlight')
    const rejected = queueItems.filter((item) => classifyQueueStage(item) === 'closed')
    return { pending, approved, rejected }
  }, [queueItems])

  const scopedQueueItems = useMemo(() => {
    if (!selectedIncidentScope.length && !selectedDeviceScope.length) {
      return queueItems
    }
    return queueItems.filter(
      (item) =>
        (item.incident_id && selectedIncidentScope.includes(item.incident_id)) ||
        (item.device_id && selectedDeviceScope.includes(item.device_id))
    )
  }, [queueItems, selectedDeviceScope, selectedIncidentScope])

  const scopedQueueByStage = useMemo(() => {
    const awaitingApproval = scopedQueueItems.filter((item) => classifyQueueStage(item) === 'awaitingApproval')
    const needsOperatorAction = scopedQueueItems.filter((item) => classifyQueueStage(item) === 'needsOperatorAction')
    const inFlight = scopedQueueItems.filter((item) => classifyQueueStage(item) === 'inFlight')
    const closed = scopedQueueItems.filter((item) => classifyQueueStage(item) === 'closed')
    return { awaitingApproval, needsOperatorAction, inFlight, closed }
  }, [scopedQueueItems])

  const actionStateQueueHref = useMemo(
    () =>
      buildIncidentCenterHref({
        window: windowValue,
        status,
        severity,
        search,
        incidentId: selectedIncidentScope.length === 1 ? selectedIncidentScope[0] : null,
        tab: 'queue',
        source: 'triage-action-state',
      }),
    [search, selectedIncidentScope, severity, status, windowValue]
  )

  const toggleActionStateGroup = useCallback((groupKey: string) => {
    setExpandedActionStateGroups((current) => ({
      ...current,
      [groupKey]: !current[groupKey],
    }))
  }, [])

  const timelineByLane = useMemo(() => {
    const detection: IncidentCenterTimelineEvent[] = []
    const human: IncidentCenterTimelineEvent[] = []
    const remediation: IncidentCenterTimelineEvent[] = []
    for (const event of timeline) {
      const lane = timelineLaneForEvent(event)
      if (lane === 'detection') detection.push(event)
      else if (lane === 'remediation') remediation.push(event)
      else human.push(event)
    }
    return { detection, human, remediation }
  }, [timeline])

  const integrationSignalMetrics = useMemo(() => {
    const actionable = integrationSignals.filter((item) => {
      const state = String(item.status || '').toLowerCase()
      return state !== 'resolved' && state !== 'dismissed'
    })
    const critical = actionable.filter((item) =>
      ['critical', 'high'].includes(String(item.severity || '').toLowerCase())
    ).length
    const policyReady = actionable.filter((item) => !!String(item.recommended_action_type || '')).length
    const providers = new Set(actionable.map((item) => item.provider)).size
    return {
      actionable: actionable.length,
      critical,
      policyReady,
      providers,
    }
  }, [integrationSignals])

  const remediationSeed = useMemo(() => {
    if ((detail?.recommendations || []).length > 0) {
      const lead = detail?.recommendations?.[0]
      return lead
        ? {
            resource_type: lead.resource_type,
            resource_id: lead.resource_id,
            label: lead.title || formatResourceTypeLabel(lead.resource_type),
          }
        : null
    }
    if (selectedIncident?.entity.device_id) {
      return {
        resource_type: 'device.health',
        resource_id: selectedIncident.entity.device_id,
        label: selectedIncident.entity.hostname || selectedIncident.entity.device_id,
      }
    }
    return null
  }, [detail?.recommendations, selectedIncident])

  const applyIncidentContextToCatalog = useCallback(() => {
    if (!remediationSeed) {
      setError('Select an incident or remediation recommendation first.')
      return
    }
    setCreatingResourceType(remediationSeed.resource_type)
    setCreatingResourceId(remediationSeed.resource_id)
    setActiveTab('catalog')
  }, [remediationSeed])

  return (
    <Stack gap="md" className={classes.pageWrap}>
      <Card withBorder radius="lg" className={classes.heroCard}>
        <Group justify="space-between" align="flex-start" wrap="wrap" className={classes.heroLayout}>
          <Stack gap={2} className={classes.heroIntro}>
            <Title order={2} m={0} fz={18} c="gray.9">Operations Command Deck</Title>
            <Text size="sm" c="gray.7">
              Triage incidents, review evidence, and launch the next safe action from one operator surface.
            </Text>
          </Stack>

          <Stack gap="xs" align="flex-end" className={classes.heroRail}>
            <Group gap="xs" wrap="wrap" justify="flex-end">
              <Badge variant="light" color="red">{summary.critical || 0} critical</Badge>
              <Badge variant="light" color="orange">{summary.warning || 0} warning</Badge>
              <Badge variant="light" color="gray">{summary.open || 0} open</Badge>
              <Badge variant="light" color="blue">{summary.silenced || 0} silenced</Badge>
              <Button
                size="xs"
                variant={filtersOpen ? 'light' : 'subtle'}
                leftSection={<IconFilter size={13} />}
                rightSection={filtersOpen ? <IconChevronUp size={12} /> : <IconChevronDown size={12} />}
                aria-expanded={filtersOpen}
                aria-controls="incident-center-filters"
                onClick={() => setFiltersOpen((v) => !v)}
              >
                Filters
              </Button>
              <Button size="xs" variant="light" leftSection={<IconRefresh size={14} />} loading={loading || mutating} onClick={loadCore}>
                Refresh
              </Button>
            </Group>

            <Group gap="xs" wrap="wrap" className={classes.heroMetrics}>
              <Box className={classes.heroMetric}>
                <Text size="xs" c="gray.6">Critical Open</Text>
                <Text fw={700} c="red.7">{insights.criticalOpen}</Text>
              </Box>
              <Box className={classes.heroMetric}>
                <Text size="xs" c="gray.6">Awaiting Approval</Text>
                <Text fw={700} c="orange.7">{insights.pendingQueue}</Text>
              </Box>
              <Box className={classes.heroMetric}>
                <Text size="xs" c="gray.6">Enabled Remediations</Text>
                <Text fw={700} c="olive.7">{insights.enabledCatalog}</Text>
              </Box>
              <Box className={classes.heroMetric}>
                <Text size="xs" c="gray.6">Automation Coverage</Text>
                <Text fw={700}>{insights.automatedCoverage}%</Text>
              </Box>
            </Group>
          </Stack>
        </Group>

        <Collapse in={filtersOpen} id="incident-center-filters">
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm" mt="md">
            <Select
              label="Window"
              value={windowValue}
              onChange={(value) => setWindowValue((value as DashboardWindow) || '24h')}
              data={[
                { value: '24h', label: '24h' },
                { value: '7d', label: '7d' },
              ]}
            />
            <Select
              label="Status"
              value={status}
              onChange={(value) => setStatus((value as IncidentCenterFilterStatus) || 'active')}
              data={[
                { value: 'active', label: 'Active' },
                { value: 'all', label: 'All' },
                { value: 'open', label: 'Open' },
                { value: 'acknowledged', label: 'Acknowledged' },
                { value: 'silenced', label: 'Silenced' },
                { value: 'resolved', label: 'Resolved' },
              ]}
            />
            <Select
              label="Severity"
              value={severity}
              onChange={(value) => setSeverity((value as IncidentSeverity) || 'all')}
              data={[
                { value: 'all', label: 'All' },
                { value: 'critical', label: 'Critical' },
                { value: 'warning', label: 'Warning' },
                { value: 'info', label: 'Info' },
              ]}
            />
            <TextInput
              label="Search"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
              placeholder="Incident key, host, details"
            />
          </SimpleGrid>
        </Collapse>
      </Card>

      {error ? (
        <Card withBorder radius="md" className={classes.errorCard}>
          <Text size="sm" c="red.7">{error}</Text>
        </Card>
      ) : null}

      <Tabs value={activeTab} onChange={(value) => setActiveTab(value || 'triage')}>
        <Tabs.List>
          <Tabs.Tab value="triage" leftSection={<IconShield size={14} />}>Triage Board</Tabs.Tab>
          <Tabs.Tab value="queue" leftSection={<IconChecks size={14} />}>Queue Console</Tabs.Tab>
          <Tabs.Tab value="catalog" leftSection={<IconBolt size={14} />}>Remediation Catalog</Tabs.Tab>
          <Tabs.Tab value="insights" leftSection={<IconClock size={14} />}>Insights</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="triage" pt="md">
          <div className={classes.triageSplit}>
            {/* ── Stream pane (fixed 300px) ── */}
            <div className={classes.streamPane}>
              <Card withBorder radius="lg" className={classes.panelCard}>
                <Stack gap="xs" mb="xs">
                  <Group justify="space-between">
                    <Text fw={700}>Incident Stream</Text>
                    <Badge variant="light">{items.length}</Badge>
                  </Group>
                  <Group justify="space-between" wrap="wrap" gap="xs">
                    <Text size="sm" c="gray.6">
                      Select incidents to apply assignment, suppression, or acknowledgement in bulk.
                    </Text>
                    <Group gap={6}>
                      <Button size="compact-xs" variant="subtle" onClick={selectAllVisibleIncidents}>
                        Select visible
                      </Button>
                      <Button
                        size="compact-xs"
                        variant="subtle"
                        disabled={selectedIncidentIds.length === 0}
                        onClick={clearIncidentSelection}
                      >
                        Clear
                      </Button>
                    </Group>
                  </Group>
                </Stack>
                {incidentStreamError ? (
                  <Card withBorder radius="md" className={classes.errorCard} mb="sm">
                    <Text size="sm" c="red.7">{incidentStreamError}</Text>
                  </Card>
                ) : null}
                <ScrollArea h="calc(100vh - 340px)">
                  <Stack gap="xs" pt={2}>
                    {loading ? (
                      <Text size="sm" c="dimmed">Loading incidents...</Text>
                    ) : items.length === 0 ? (
                      <Text size="sm" c="dimmed">No incidents for the current filters.</Text>
                    ) : (
                      items.map((item) => (
                        <div
                          key={item.incident_id}
                          className={
                            item.incident_id === selectedIncident?.incident_id
                              ? `${classes.streamRowShell} ${classes.streamRowActive}`
                              : classes.streamRowShell
                          }
                        >
                          <Checkbox
                            checked={selectedIncidentIds.includes(item.incident_id)}
                            onChange={() => toggleIncidentSelection(item.incident_id)}
                            onClick={(event) => event.stopPropagation()}
                            aria-label={`Select ${item.title}`}
                            className={classes.streamRowCheckbox}
                          />
                          <UnstyledButton
                            className={classes.streamRowButton}
                            type="button"
                            aria-pressed={item.incident_id === selectedIncident?.incident_id}
                            onClick={() => setSelectedIncidentId(item.incident_id)}
                          >
                            <Group justify="space-between" align="flex-start" wrap="nowrap">
                              <Stack gap={3} style={{ minWidth: 0 }}>
                                <Group gap={6}>
                                  <Badge size="xs" variant="light" color={severityColor(item.severity)}>
                                    {item.severity}
                                  </Badge>
                                  <Badge size="xs" variant="light" color={stateColor(item.workflow.status)}>
                                    {formatWorkflowLabel(item.workflow.status)}
                                  </Badge>
                                  {item.workflow.assignee ? (
                                    <Badge size="xs" variant="dot" color="gray">
                                      {item.workflow.assignee}
                                    </Badge>
                                  ) : null}
                                </Group>
                                <Text fw={600} size="sm">{item.title}</Text>
                                <Text size="xs" c="gray.6">
                                  {item.entity.hostname || item.entity.device_id || 'Unmapped asset'} · {formatRelativeTime(item.evidence.event_ts)}
                                </Text>
                              </Stack>
                              <Badge variant="light" color={scoreColor(item.priority_score)} size="sm">
                                {item.priority_score}
                              </Badge>
                            </Group>
                          </UnstyledButton>
                        </div>
                      ))
                    )}
                  </Stack>
                </ScrollArea>
              </Card>
            </div>

            {/* ── Detail workspace (flex: 1) ── */}
            <div className={classes.detailWorkspace}>
              {selectedIncidentIds.length > 0 ? (
                <Card withBorder radius="lg" className={`${classes.panelCard} ${classes.selectionBar}`} mb="md">
                  <Stack gap="sm">
                    <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
                      <Stack gap={2}>
                        <Text fw={700}>
                          {selectedIncidentIds.length} incident{selectedIncidentIds.length === 1 ? '' : 's'} selected
                        </Text>
                        <Text size="sm" c="gray.6">
                          Apply acknowledgement, assignment, suppression, or resolution without drilling into each card.
                        </Text>
                      </Stack>
                    </Group>
                    <Group gap="sm" wrap="wrap" align="flex-end">
                      <Select
                        placeholder="Assign selected incidents"
                        size="sm"
                        value={assigneeInput}
                        data={memberOptions}
                        searchable
                        clearable
                        onChange={(value) => setAssigneeInput(value || '')}
                        style={{ minWidth: 220 }}
                      />
                      <Select
                        size="sm"
                        value={suppressHours}
                        onChange={(value) => setSuppressHours(value || '4')}
                        style={{ width: 120 }}
                        data={[
                          { value: '1', label: '1 hour' },
                          { value: '4', label: '4 hours' },
                          { value: '12', label: '12 hours' },
                          { value: '24', label: '24 hours' },
                        ]}
                      />
                      <Group gap="xs" wrap="wrap">
                        <Button
                          size="compact-sm"
                          variant="default"
                          loading={mutating}
                          onClick={() => applyBulkIncidentAction('acknowledge')}
                        >
                          Acknowledge
                        </Button>
                        <Button
                          size="compact-sm"
                          variant="light"
                          loading={mutating}
                          onClick={() =>
                            applyBulkIncidentAction('assign', { assignee_user_id: assigneeInput })
                          }
                        >
                          Assign
                        </Button>
                        <Button
                          size="compact-sm"
                          variant="light"
                          loading={mutating}
                          onClick={() =>
                            applyBulkIncidentAction('suppress', {
                              suppress_until: new Date(
                                Date.now() + Number(suppressHours) * 60 * 60 * 1000
                              ).toISOString(),
                            })
                          }
                        >
                          Suppress
                        </Button>
                        <Button
                          size="compact-sm"
                          color="olive"
                          loading={mutating}
                          onClick={() => applyBulkIncidentAction('resolve')}
                        >
                          Resolve
                        </Button>
                      </Group>
                    </Group>
                  </Stack>
                </Card>
              ) : null}
              <Card withBorder radius="lg" className={`${classes.panelCard} ${classes.recordShell}`}>
                {selectedIncident ? (
                  <Stack gap="md">
                    <Stack gap="sm" className={classes.recordHeader}>
                      <Group justify="space-between" align="flex-start" wrap="nowrap" gap="md" className={classes.recordHeaderTop}>
                        <Stack gap={10} style={{ minWidth: 0 }} className={classes.recordHero}>
                          <Group gap={6} wrap="wrap">
                            <Badge size="sm" variant="light" color={severityColor(selectedIncident.severity)}>
                              {selectedIncident.severity}
                            </Badge>
                            <Badge size="sm" variant="light" color={stateColor(selectedIncident.workflow.status)}>
                              {formatWorkflowLabel(selectedIncident.workflow.status)}
                            </Badge>
                          </Group>
                          <Title order={2} lh={1.08} className={classes.recordTitle}>
                            {selectedIncident.title}
                          </Title>
                          <Text size="sm" c="gray.7" lh={1.6} maw={860}>
                            {selectedIncident.detail}
                          </Text>
                        </Stack>
                        <Stack gap={8} align="flex-end" className={classes.recordPriorityRail}>
                          <Badge
                            size="lg"
                            variant="filled"
                            color={scoreColor(selectedIncident.priority_score)}
                            className={classes.priorityBadge}
                          >
                            Priority {selectedIncident.priority_score}
                          </Badge>
                          <Badge size="sm" variant="light" color={confidenceTone(selectedIncident.confidence_score)}>
                            {selectedIncident.confidence_score}% confidence
                          </Badge>
                        </Stack>
                      </Group>

                      <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="xs" className={classes.recordMetaStrip}>
                        <Box className={classes.recordMetaItem}>
                          <Text size="xs" c="gray.6" tt="uppercase" fw={700}>Host</Text>
                          <Text fw={600} size="sm">
                            {selectedIncident.entity.hostname || selectedIncident.entity.device_id || 'Unmapped asset'}
                          </Text>
                        </Box>
                        <Box className={classes.recordMetaItem}>
                          <Text size="xs" c="gray.6" tt="uppercase" fw={700}>Seen</Text>
                          <Text fw={600} size="sm">{formatDateTime(selectedIncident.evidence.event_ts)}</Text>
                          <Text size="xs" c="gray.6">{formatRelativeTime(selectedIncident.evidence.event_ts)}</Text>
                        </Box>
                        <Box className={classes.recordMetaItem}>
                          <Text size="xs" c="gray.6" tt="uppercase" fw={700}>Exposure Duration</Text>
                          <Text fw={600} size="sm">
                            {formatExposureDuration(selectedIncident.evidence.exposure_duration_seconds)}
                          </Text>
                          <Text size="xs" c="gray.6">
                            Opened {selectedIncident.evidence.exposure_opened_at
                              ? formatDateTime(selectedIncident.evidence.exposure_opened_at)
                              : '—'}
                          </Text>
                        </Box>
                        <Box className={classes.recordMetaItem}>
                          <Text size="xs" c="gray.6" tt="uppercase" fw={700}>Proof Records</Text>
                          <Text fw={600} size="sm">{selectedIncident.evidence.proof_record_count ?? 0}</Text>
                          <Text size="xs" c="gray.6">
                            {selectedIncident.workflow.assignee
                              ? `Assigned ${selectedIncident.workflow.assignee}`
                              : 'Unassigned'}
                          </Text>
                        </Box>
                      </SimpleGrid>

                      <Box className={classes.proofStrip}>
                        <Group justify="space-between" gap="sm" wrap="wrap">
                          <Text size="xs" c="gray.6" tt="uppercase" fw={700}>Active Exposure Proof</Text>
                        </Group>
                        {selectedIncident.evidence.latest_proof_record_id ? (
                          <Text ff="monospace" fw={600} size="sm" mt={6}>
                            {selectedIncident.evidence.latest_proof_record_id}
                          </Text>
                        ) : (
                          <Stack gap={2} mt={6}>
                            <Text fw={600} size="sm">No active exposure</Text>
                            <Text size="xs" c="gray.6">
                              {(selectedIncident.evidence.proof_record_count ?? 0) > 0
                                ? `${selectedIncident.evidence.proof_record_count} proof records exist, but none are linked to an open exposure.`
                                : 'No proof records are available for this device yet.'}
                            </Text>
                          </Stack>
                        )}
                      </Box>

                      <Group gap="xs" className={classes.quickLinkRow}>
                        {selectedIncident.entity.device_id ? (
                          <Button
                            component={Link}
                            to={`/devices/${selectedIncident.entity.device_id}`}
                            size="compact-sm"
                            variant="subtle"
                            rightSection={<IconArrowUpRight size={11} />}
                          >
                            Open device
                          </Button>
                        ) : null}
                        {selectedIncident.entity.run_id ? (
                          <Button
                            component={Link}
                            to={`/logs?tab=runs&runId=${encodeURIComponent(selectedIncident.entity.run_id)}`}
                            size="compact-sm"
                            variant="subtle"
                            rightSection={<IconArrowUpRight size={11} />}
                          >
                            Open run
                          </Button>
                        ) : null}
                      </Group>
                    </Stack>

                    <Box className={classes.nextActionsBand}>
                      <Group justify="space-between" align="flex-end" wrap="wrap" mb="sm" gap="sm">
                        <Stack gap={2}>
                          <Text fw={700} size="sm">Next Actions</Text>
                          <Text size="sm" c="gray.6">
                            Run the best available fix first. Resolve or acknowledge the incident after you confirm what happened.
                          </Text>
                        </Stack>
                        <Group gap="xs" wrap="wrap">
                          <Button
                            color="olive"
                            size="compact-sm"
                            loading={mutating}
                            leftSection={<IconCheck size={15} />}
                            onClick={() => applyIncidentAction('resolve')}
                          >
                            Resolve
                          </Button>
                          <Button
                            size="compact-sm"
                            variant="default"
                            loading={mutating}
                            onClick={() => applyIncidentAction('acknowledge')}
                          >
                            Acknowledge
                          </Button>
                          {['silenced', 'resolved', 'snoozed'].includes(
                            normalizedWorkflowStatus(selectedIncident.workflow.status)
                          ) ? (
                            <Button
                              size="compact-sm"
                              variant="subtle"
                              loading={mutating}
                              onClick={() => applyIncidentAction('reopen')}
                            >
                              Reopen
                            </Button>
                          ) : null}
                        </Group>
                      </Group>

                      {(detail?.recommendations || []).length === 0 ? (
                        <Text size="sm" c="dimmed">No remediation recommendations are available for this incident.</Text>
                      ) : (
                        <Stack gap="xs">
                          {detail?.recommendations?.map((row) => (
                            <Box
                              key={`${row.remediation_id}-${row.resource_type}-${row.resource_id}`}
                              className={classes.actionLeadRow}
                            >
                              <Group justify="space-between" align="flex-start" gap="sm" wrap="nowrap">
                                <Stack gap={4} style={{ minWidth: 0 }} className={classes.actionLeadContent}>
                                  <Group gap={6} wrap="wrap">
                                  <Text fw={700} size="sm">{row.title}</Text>
                                    <Badge size="xs" variant="light" color={confidenceTone(row.confidence)}>
                                      {row.confidence}%
                                    </Badge>
                                  </Group>
                                  <Text size="sm" c="gray.7">{row.reason}</Text>
                                  <Text size="xs" c="gray.6" className={classes.actionLeadMeta}>
                                    {formatResourceTypeLabel(row.resource_type)} · {row.resource_id}
                                  </Text>
                                </Stack>
                                <Button
                                  size="compact-sm"
                                  color="olive"
                                  loading={mutating}
                                  leftSection={<IconPlayerPlay size={13} />}
                                  onClick={() =>
                                    applyIncidentAction('execute_remediation', {
                                      remediation_id: row.remediation_id,
                                      resource_type: row.resource_type,
                                      resource_id: row.resource_id,
                                    })
                                  }
                                >
                                  Run remediation
                                </Button>
                              </Group>
                            </Box>
                          ))}
                        </Stack>
                      )}
                    </Box>

                    <Divider />

                    <Stack gap="sm">
                      <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
                        <Stack gap={2}>
                          <Text fw={700} size="sm" c="gray.8">Operator Utilities</Text>
                          <Text size="sm" c="gray.6">
                            Quiet controls for routing, annotation, and temporary suppression.
                          </Text>
                        </Stack>
                      </Group>

                      <div className={classes.workflowUtilityGrid}>
                        <div className={classes.workflowSecondaryRow}>
                          <Select
                            placeholder="Assign to team member"
                            size="sm"
                            value={assigneeInput}
                            data={memberOptions}
                            searchable
                            clearable
                            onChange={(value) => setAssigneeInput(value || '')}
                          />
                          <ActionIcon
                            variant="light"
                            size="lg"
                            loading={mutating}
                            title="Assign"
                            onClick={() =>
                              applyIncidentAction('assign', {
                                assignee_user_id: assigneeInput,
                              })
                            }
                          >
                            <IconSend size={14} />
                          </ActionIcon>
                        </div>

                        <Stack gap={4}>
                          <Textarea
                            placeholder="Add note..."
                            size="sm"
                            value={noteInput}
                            autosize
                            minRows={2}
                            maxRows={4}
                            onChange={(event) => setNoteInput(event.currentTarget.value)}
                          />
                          <Group justify="flex-end">
                            <Button
                              size="compact-sm"
                              variant="light"
                              loading={mutating}
                              onClick={() => applyIncidentAction('add_note')}
                            >
                              Save note
                            </Button>
                          </Group>
                        </Stack>

                        <Group justify="flex-start" gap="xs" align="flex-end" wrap="wrap">
                          <Select
                            size="sm"
                            value={suppressHours}
                            onChange={(value) => setSuppressHours(value || '4')}
                            style={{ width: 110 }}
                            data={[
                              { value: '1', label: '1 hour' },
                              { value: '4', label: '4 hours' },
                              { value: '12', label: '12 hours' },
                              { value: '24', label: '24 hours' },
                            ]}
                          />
                          <Button
                            size="compact-sm"
                            variant="subtle"
                            loading={mutating}
                            onClick={() =>
                              applyIncidentAction('suppress', {
                                suppress_until: new Date(
                                  Date.now() + Number(suppressHours) * 60 * 60 * 1000
                                ).toISOString(),
                              })
                            }
                          >
                            Suppress
                          </Button>
                        </Group>
                      </div>
                    </Stack>

                    <Divider />

                    <Stack gap="sm">
                      <Text fw={700} size="sm" c="gray.8">Case File</Text>

                      {/* ── EVIDENCE PACKS (collapsible) ── */}
                      <Stack gap="xs">
                        <UnstyledButton
                          type="button"
                          className={classes.collapsibleHeader}
                          aria-expanded={evidencePacksOpen}
                          aria-controls="incident-center-evidence-packs"
                          onClick={() => setEvidencePacksOpen((v) => !v)}
                        >
                          <Group justify="space-between">
                            <Text fw={700} size="sm" c="gray.8">
                              Evidence Packs
                            </Text>
                            <Group gap={6}>
                              <Badge size="xs" variant="light">{(detail?.evidence_packs || []).length}</Badge>
                              {evidencePacksOpen ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                            </Group>
                          </Group>
                        </UnstyledButton>
                        <Collapse in={evidencePacksOpen} id="incident-center-evidence-packs">
                          <Stack gap="xs">
                            {(detail?.evidence_packs || []).length === 0 ? (
                              <Text size="sm" c="dimmed">No evidence packs available.</Text>
                            ) : (
                              (detail?.evidence_packs || []).map((pack) => (
                                <Card key={pack.source} withBorder radius="md" p="xs" className={classes.evidenceCard}>
                                  <Text fw={600} size="sm">{pack.title}</Text>
                                  <Text size="xs" c="gray.7">{pack.summary}</Text>
                                </Card>
                              ))
                            )}
                          </Stack>
                        </Collapse>
                      </Stack>

                      {/* ── RECENT ACTIONS (collapsible) ── */}
                      <Stack gap="xs">
                        <UnstyledButton
                          type="button"
                          className={classes.collapsibleHeader}
                          aria-expanded={recentActionsOpen}
                          aria-controls="incident-center-recent-actions"
                          onClick={() => setRecentActionsOpen((v) => !v)}
                        >
                          <Group justify="space-between">
                            <Text fw={700} size="sm" c="gray.8">
                              Recent Actions
                            </Text>
                            <Group gap={6}>
                              <Badge size="xs" variant="light">{(detail?.action_history || []).length}</Badge>
                              {recentActionsOpen ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                            </Group>
                          </Group>
                        </UnstyledButton>
                        <Collapse in={recentActionsOpen} id="incident-center-recent-actions">
                          <Stack gap="xs">
                            {(detail?.action_history || []).length === 0 ? (
                              <Text size="sm" c="dimmed">No action history yet.</Text>
                            ) : (
                              (detail?.action_history || []).slice(0, 5).map((row) => (
                                <Card key={row.action_id} withBorder radius="md" p="xs" className={classes.timelineCard}>
                                  <Group justify="space-between" align="flex-start">
                                    <Stack gap={2}>
                                      <Text size="sm" fw={600}>{row.action_type.replaceAll('_', ' ')}</Text>
                                      <Text size="xs" c="gray.6">
                                        {row.actor_id || 'system'}
                                        {row.reason ? ` · ${row.reason}` : ''}
                                        {row.note ? ` · ${row.note}` : ''}
                                      </Text>
                                    </Stack>
                                    <Text size="xs" c="gray.6">{formatDateTime(row.created_at)}</Text>
                                  </Group>
                                </Card>
                              ))
                            )}
                          </Stack>
                        </Collapse>
                      </Stack>

                      {/* ── CORRELATED TIMELINE (collapsible, integrated) ── */}
                      <Stack gap="xs">
                        <UnstyledButton
                          type="button"
                          className={classes.collapsibleHeader}
                          aria-expanded={timelinePanelOpen}
                          aria-controls="incident-center-correlated-timeline"
                          onClick={() => setTimelinePanelOpen((v) => !v)}
                        >
                          <Group justify="space-between">
                            <Text fw={700} size="sm" c="gray.8">
                              Correlated Timeline
                            </Text>
                            <Group gap={6}>
                              <Badge size="xs" variant="light">{timeline.length} events</Badge>
                              {timelinePanelOpen ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                            </Group>
                          </Group>
                        </UnstyledButton>
                        <Collapse in={timelinePanelOpen} id="incident-center-correlated-timeline">
                          {timeline.length === 0 ? (
                            <Text size="sm" c="dimmed">No timeline events yet.</Text>
                          ) : (
                            <SimpleGrid cols={{ base: 1, md: 3 }} spacing="sm">
                              {[
                                { key: 'detection', label: 'Detection Signals', color: 'blue', items: timelineByLane.detection },
                                { key: 'human', label: 'Human Actions', color: 'yellow', items: timelineByLane.human },
                                { key: 'remediation', label: 'Remediation Runs', color: 'green', items: timelineByLane.remediation },
                              ].map((lane) => (
                                <Card key={lane.key} withBorder radius="md" className={classes.timelineCard}>
                                  <Group justify="space-between" mb="xs">
                                    <Text fw={600} size="sm">{lane.label}</Text>
                                    <Badge size="xs" variant="light" color={lane.color}>{lane.items.length}</Badge>
                                  </Group>
                                  <ScrollArea h={160}>
                                    <Stack gap="xs">
                                      {lane.items.length === 0 ? (
                                        <Text size="xs" c="dimmed">No events.</Text>
                                      ) : (
                                        lane.items.map((event) => (
                                          <Card
                                            key={`${lane.key}-${event.type}-${event.ts}-${event.message}`}
                                            withBorder
                                            radius="md"
                                            p="xs"
                                            className={classes.timelineCard}
                                          >
                                            <Group justify="space-between" align="flex-start">
                                              <Stack gap={2}>
                                                <Text size="sm" fw={600}>{event.message}</Text>
                                                <Text size="xs" c="gray.6">
                                                  {event.type}
                                                  {event.actor ? ` · ${event.actor}` : ''}
                                                </Text>
                                              </Stack>
                                              <Text size="xs" c="gray.6">{formatDateTime(event.ts)}</Text>
                                            </Group>
                                          </Card>
                                        ))
                                      )}
                                    </Stack>
                                  </ScrollArea>
                                </Card>
                              ))}
                            </SimpleGrid>
                          )}
                        </Collapse>
                      </Stack>
                    </Stack>
                  </Stack>
                ) : (
                  <Stack align="center" justify="center" py={80} gap="sm">
                    <IconShield size={40} color="var(--mantine-color-gray-4)" />
                    <Text size="sm" c="dimmed">Select an incident to begin triage.</Text>
                  </Stack>
                )}
              </Card>
            </div>

            <div className={classes.actionPane}>
              <Card withBorder radius="lg" className={`${classes.panelCard} ${classes.actionRailCard}`}>
                <Stack gap="sm">
                  <Group justify="space-between" align="center" wrap="wrap">
                    <Group gap="xs" align="center">
                      <Text fw={700}>Action State</Text>
                      <Badge variant="light">{scopedQueueItems.length}</Badge>
                    </Group>
                    <Button
                      component={Link}
                      to={actionStateQueueHref}
                      size="compact-xs"
                      variant="subtle"
                      rightSection={<IconArrowUpRight size={12} />}
                    >
                      Queue Console
                    </Button>
                  </Group>

                  <div className={classes.actionStateScroll}>
                    <Stack gap="sm">
                      {[
                        {
                          key: 'awaiting-approval',
                          title: 'Awaiting Operator Approval',
                          items: scopedQueueByStage.awaitingApproval,
                          empty: 'None',
                        },
                        {
                          key: 'needs-action',
                          title: 'Needs Operator Action',
                          items: scopedQueueByStage.needsOperatorAction,
                          empty: 'Clear',
                        },
                        {
                          key: 'in-flight',
                          title: 'Queued / Running',
                          items: scopedQueueByStage.inFlight,
                          empty: 'Clear',
                        },
                        {
                          key: 'closed',
                          title: 'Recently Closed',
                          items: scopedQueueByStage.closed,
                          empty: 'Clear',
                        },
                      ].map((group) => {
                        const isExpanded = !!expandedActionStateGroups[group.key]
                        const visibleItems =
                          isExpanded || group.items.length <= ACTION_STATE_SAMPLE_LIMIT
                            ? group.items
                            : group.items.slice(0, ACTION_STATE_SAMPLE_LIMIT)
                        const overflowCount = Math.max(group.items.length - visibleItems.length, 0)

                        return (
                          <Stack key={group.key} gap="xs" className={classes.actionStateGroup}>
                            <Group justify="space-between" align="center" wrap="nowrap">
                              <Group gap="xs" align="center" wrap="nowrap">
                                <Text fw={700} size="sm" c="gray.8">{group.title}</Text>
                                <Badge size="xs" variant="light">{group.items.length}</Badge>
                              </Group>
                              {group.items.length > ACTION_STATE_SAMPLE_LIMIT ? (
                                <Button
                                  size="compact-xs"
                                  variant="subtle"
                                  onClick={() => toggleActionStateGroup(group.key)}
                                >
                                  {isExpanded ? 'Show less' : `Show ${overflowCount} more`}
                                </Button>
                              ) : null}
                            </Group>
                            {group.items.length === 0 ? (
                              <Text size="xs" c="dimmed">{group.empty}</Text>
                            ) : (
                              <>
                                <Stack gap="xs">
                                  {visibleItems.map((row) => {
                                    const resource = queueResourceSummary(row)
                                    const statusLower = String(row.status || '').toLowerCase()
                                    const queueBadgeColor =
                                      group.key === 'awaiting-approval'
                                        ? 'orange'
                                        : group.key === 'needs-action'
                                          ? 'red'
                                          : group.key === 'in-flight'
                                            ? 'blue'
                                            : 'gray'
                                    const compactCard =
                                      group.key !== 'awaiting-approval'

                                    return (
                                      <Card
                                        key={`${group.key}-${row.item_id}`}
                                        withBorder
                                        radius="md"
                                        p={compactCard ? 'xs' : 'sm'}
                                        className={
                                          group.key === 'awaiting-approval'
                                            ? `${classes.queueCard} ${classes.queuePendingCard}`
                                            : group.key === 'in-flight'
                                              ? `${classes.queueCardInProgress} ${classes.actionStateCardCompact}`
                                              : group.key === 'closed'
                                                ? `${classes.queueCardDone} ${classes.archiveItem} ${classes.actionStateCardCompact}`
                                                : `${classes.queueCard} ${classes.actionStateCardCompact}`
                                        }
                                      >
                                        <Stack gap={compactCard ? 4 : 6}>
                                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                                            <Stack gap={compactCard ? 1 : 2} style={{ minWidth: 0 }}>
                                              <Text fw={700} size="sm" className={classes.actionStateHeadline}>
                                                {queueHeadline(row)}
                                              </Text>
                                              <Text
                                                size={compactCard ? 'xs' : 'sm'}
                                                c={compactCard ? 'gray.8' : 'gray.7'}
                                                className={classes.actionStateMeta}
                                              >
                                                {compactCard
                                                  ? [
                                                      row.target_label || row.device_id || 'No mapped target',
                                                      row.reason || null,
                                                    ]
                                                      .filter(Boolean)
                                                      .join(' · ')
                                                  : queueActionLabel(row)}
                                              </Text>
                                            </Stack>
                                            <Badge size="xs" variant="light" color={queueBadgeColor}>
                                              {formatWorkflowLabel(statusLower)}
                                            </Badge>
                                          </Group>
                                          {!compactCard ? (
                                            <>
                                              <Stack gap={2}>
                                                {resource ? (
                                                  <Text size="xs" c="gray.6">
                                                    {resource.resourceTypeLabel} · {resource.resourceId}
                                                  </Text>
                                                ) : null}
                                                <Text size="xs" c="gray.6">
                                                  {row.target_label || row.device_id || 'No mapped target'}
                                                  {row.requested_by ? ` · requested by ${row.requested_by}` : ''}
                                                </Text>
                                                <Text size="xs" c="gray.6">
                                                  {row.reason || 'No additional context recorded.'}
                                                </Text>
                                              </Stack>
                                              <Group gap={6} wrap="wrap">
                                                {row.incident_id ? (
                                                  <Button
                                                    component={Link}
                                                    to={buildIncidentCenterHref({
                                                      status: 'all',
                                                      tab: 'triage',
                                                      incidentId: row.incident_id,
                                                      source: 'incident-queue',
                                                    })}
                                                    size="compact-xs"
                                                    variant="subtle"
                                                  >
                                                    Open incident
                                                  </Button>
                                                ) : null}
                                                {row.device_id ? (
                                                  <Button
                                                    component={Link}
                                                    to={`/devices/${row.device_id}`}
                                                    size="compact-xs"
                                                    variant="subtle"
                                                  >
                                                    Open device
                                                  </Button>
                                                ) : null}
                                                {row.playbook_run_id || row.remediation_run_id ? (
                                                  <Button
                                                    component={Link}
                                                    to={`/logs?tab=runs&runId=${encodeURIComponent(row.playbook_run_id || row.remediation_run_id || '')}`}
                                                    size="compact-xs"
                                                    variant="subtle"
                                                  >
                                                    Open run
                                                  </Button>
                                                ) : null}
                                              </Group>
                                              <Group gap={6} wrap="wrap">
                                                <Button
                                                  size="compact-xs"
                                                  color="green"
                                                  loading={mutating}
                                                  onClick={() => applyQueueDecision(row, 'approve')}
                                                >
                                                  Approve
                                                </Button>
                                                <Button
                                                  size="compact-xs"
                                                  variant="light"
                                                  color="orange"
                                                  loading={mutating}
                                                  onClick={() => applyQueueDecision(row, 'reject')}
                                                >
                                                  Reject
                                                </Button>
                                              </Group>
                                            </>
                                          ) : null}
                                        </Stack>
                                      </Card>
                                    )
                                  })}
                                </Stack>
                                {(overflowCount > 0 || group.key !== 'awaiting-approval') && !isExpanded ? (
                                  <Group justify="space-between" align="center" className={classes.actionStateFooter}>
                                    <Text size="xs" c="gray.6">
                                      {overflowCount > 0
                                        ? `Showing ${visibleItems.length} of ${group.items.length}`
                                        : 'Full detail lives in Queue Console'}
                                    </Text>
                                    <Button
                                      component={Link}
                                      to={actionStateQueueHref}
                                      size="compact-xs"
                                      variant="subtle"
                                      rightSection={<IconArrowUpRight size={12} />}
                                    >
                                      View queue
                                    </Button>
                                  </Group>
                                ) : null}
                              </>
                            )}
                          </Stack>
                        )
                      })}
                    </Stack>
                  </div>
                </Stack>
              </Card>
            </div>
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="queue" pt="md">
          <Grid gutter="md" className={classes.queueGrid}>
            <Grid.Col span={{ base: 12, lg: 6 }}>
              <Card withBorder radius="lg" className={`${classes.panelCard} ${classes.queueColumnLead}`}>
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Awaiting Operator Approval</Text>
                <Badge variant="light" color="orange">{queueByStatus.pending.length}</Badge>
              </Group>
              <Text size="sm" c="gray.6" mb="sm" className={classes.queueIntro}>
                Review the requested action, target, and requestor before approving it.
              </Text>
              <Stack gap="xs">
                {queueByStatus.pending.length === 0 ? (
                  <Text size="sm" c="dimmed">No pending queue items.</Text>
                ) : (
                  queueByStatus.pending.map((row) => (
                    <Card key={row.item_id} withBorder radius="md" p="sm" className={`${classes.queueCard} ${classes.queuePendingCard}`}>
                      <Stack gap={6}>
                        <Group justify="space-between" wrap="nowrap" align="flex-start">
                          <Stack gap={2} style={{ minWidth: 0 }}>
                            <Text fw={600}>{queueHeadline(row)}</Text>
                            <Text size="sm" c="gray.7">{queueActionLabel(row)}</Text>
                            {queueResourceSummary(row) ? (
                              <Text size="xs" c="gray.7">
                                {queueResourceSummary(row)?.resourceTypeLabel} · {queueResourceSummary(row)?.resourceId}
                              </Text>
                            ) : null}
                            <Text size="xs" c="gray.7">{row.reason || 'No additional context'}</Text>
                            <Text size="xs" c="gray.7">
                              {row.target_label || row.device_id || 'No mapped target'}
                              {row.requested_by ? ` · requested by ${row.requested_by}` : ''}
                            </Text>
                          </Stack>
                          <Badge size="xs" variant="light" color={row.item_type === 'critical_incident' ? 'red' : row.item_type === 'human_action' ? 'orange' : 'blue'}>
                            {formatWorkflowLabel(row.item_type)}
                          </Badge>
                        </Group>
                        <Group gap={6} wrap="wrap">
                          {row.incident_id ? (
                            <Button
                              component={Link}
                              to={buildIncidentCenterHref({
                                status: 'all',
                                tab: 'triage',
                                incidentId: row.incident_id,
                                source: 'incident-queue',
                              })}
                              size="compact-sm"
                              variant="subtle"
                              leftSection={<IconArrowUpRight size={12} />}
                            >
                              Open incident
                            </Button>
                          ) : null}
                          {row.device_id ? (
                            <Button component={Link} to={`/devices/${row.device_id}`} size="compact-sm" variant="subtle" leftSection={<IconArrowUpRight size={12} />}>
                              Open device
                            </Button>
                          ) : null}
                          {row.remediation_run_id || row.playbook_run_id ? (
                            <Button
                              component={Link}
                              to={`/logs?tab=runs&runId=${encodeURIComponent(row.remediation_run_id || row.playbook_run_id || '')}`}
                              size="compact-sm"
                              variant="subtle"
                              leftSection={<IconArrowUpRight size={12} />}
                            >
                              Open run
                            </Button>
                          ) : null}
                        </Group>
                        <Group gap={8} wrap="wrap" className={classes.queueActionRow}>
                          <Button size="compact-sm" color="green" loading={mutating} onClick={() => applyQueueDecision(row, 'approve')}>Approve</Button>
                          <Button size="compact-sm" color="orange" variant="light" loading={mutating} onClick={() => applyQueueDecision(row, 'reject')}>
                            Reject
                          </Button>
                          <Button size="compact-sm" variant="default" loading={mutating} onClick={() => applyQueueDecision(row, 'dismiss')}>
                            Dismiss
                          </Button>
                        </Group>
                      </Stack>
                    </Card>
                  ))
                )}
              </Stack>
              </Card>
            </Grid.Col>

            <Grid.Col span={{ base: 12, md: 6, lg: 3 }}>
              <Card withBorder radius="lg" className={`${classes.panelCard} ${classes.queueColumnSupport}`}>
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Queued / Running</Text>
                <Badge variant="light" color="green">{queueByStatus.approved.length}</Badge>
              </Group>
              <Text size="sm" c="gray.6" mb="sm" className={classes.queueIntro}>
                Track work that is already approved or currently running.
              </Text>
              <ScrollArea h={420}>
                <Stack gap="xs">
                  {queueByStatus.approved.length === 0 ? (
                    <Text size="sm" c="dimmed">No approved items yet.</Text>
                  ) : (
                    queueByStatus.approved.map((row) => {
                      const statusLower = String(row.status || '').toLowerCase()
                      const isFailed = statusLower.includes('fail') || statusLower.includes('error')
                      const isRunning = statusLower === 'running' || statusLower === 'executing' || statusLower === 'in_progress'
                      return (
                        <Card key={row.item_id} withBorder radius="md" p="xs" className={classes.queueCardInProgress}>
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Stack gap={2} style={{ minWidth: 0 }}>
                              <Text fw={600}>{queueHeadline(row)}</Text>
                              <Text size="sm" c="gray.7">{queueActionLabel(row)}</Text>
                              <Text size="xs" c="gray.7">{row.reason || 'No details'}</Text>
                              <Text size="xs" c="gray.7">Updated {formatDateTime(row.updated_at)}</Text>
                            </Stack>
                            {isFailed ? (
                              <Badge size="xs" color="red">FAILED</Badge>
                            ) : isRunning ? (
                              <Badge size="xs" color="blue">RUNNING</Badge>
                            ) : null}
                          </Group>
                        </Card>
                      )
                    })
                  )}
                </Stack>
              </ScrollArea>
              </Card>
            </Grid.Col>

            <Grid.Col span={{ base: 12, md: 6, lg: 3 }}>
              <Card withBorder radius="lg" className={`${classes.panelCard} ${classes.queueColumnArchive}`}>
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Closed Queue Items</Text>
                <Badge variant="light" color="gray">{queueByStatus.rejected.length}</Badge>
              </Group>
              <Text size="sm" c="gray.6" mb="sm" className={classes.queueIntro}>
                Keep recent closed items visible for quick reference.
              </Text>
              <ScrollArea h={420}>
                <Stack gap="xs" className={classes.archiveList}>
                  {queueByStatus.rejected.length === 0 ? (
                    <Text size="sm" c="dimmed">No dismissed items.</Text>
                  ) : (
                    queueByStatus.rejected.map((row) => {
                      const isRemediation = row.item_type === 'approval' || !!(row.remediation_run_id || row.playbook_run_id)
                      const cardClass = isRemediation
                        ? classes.queueCardDismissedRemediation
                        : classes.queueCardDismissedDevice
                      const DismissIcon = isRemediation ? IconBolt : IconDeviceDesktop
                      return (
                        <Card key={row.item_id} withBorder radius="md" p="xs" className={`${cardClass} ${classes.archiveItem}`}>
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Stack gap={2} style={{ minWidth: 0 }}>
                              <Group gap={6}>
                                <DismissIcon size={13} color="var(--mantine-color-gray-5)" />
                                <Text fw={600}>{queueHeadline(row)}</Text>
                              </Group>
                              <Text size="xs" c="gray.7">{row.reason || 'No details'}</Text>
                              <Text size="xs" c="gray.7">{formatDateTime(row.updated_at)}</Text>
                            </Stack>
                          </Group>
                        </Card>
                      )
                    })
                  )}
                </Stack>
              </ScrollArea>
              </Card>
            </Grid.Col>
          </Grid>
        </Tabs.Panel>

        <Tabs.Panel value="catalog" pt="md">
          <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
            <Card withBorder radius="lg" className={classes.panelCard}>
              <Text fw={700} mb="xs">New Remediation</Text>
              <Text size="sm" c="gray.6" mb="sm">
                Start from the selected incident context first. Raw resource IDs are still available for advanced catalog work.
              </Text>
              <Stack gap="xs">
                {remediationSeed ? (
                  <Card withBorder radius="md" p="sm" className={classes.signalLeadCard}>
                    <Text fw={600} size="sm">Selected incident context</Text>
                    <Text size="sm" c="gray.7">
                      {formatResourceTypeLabel(remediationSeed.resource_type)} · {remediationSeed.resource_id}
                    </Text>
                    <Text size="xs" c="gray.6">{remediationSeed.label}</Text>
                    <Group mt="xs">
                      <Button size="compact-sm" variant="light" onClick={applyIncidentContextToCatalog}>
                        Use incident context
                      </Button>
                    </Group>
                  </Card>
                ) : (
                  <Text size="sm" c="dimmed">
                    Select an incident or recommendation to prefill remediation context.
                  </Text>
                )}
                <Select
                  label="Resource Type"
                  value={creatingResourceType}
                  onChange={(value) => setCreatingResourceType(value || 'device.health')}
                  data={[
                    { value: 'device.health', label: formatResourceTypeLabel('device.health') },
                    { value: 'script.powershell', label: formatResourceTypeLabel('script.powershell') },
                    { value: 'software.library_item', label: formatResourceTypeLabel('software.library_item') },
                  ]}
                />
                <TextInput
                  label="Resource ID"
                  value={creatingResourceId}
                  onChange={(event) => setCreatingResourceId(event.currentTarget.value)}
                  placeholder="Select an incident context or enter an advanced resource identifier"
                />
                <Button loading={mutating} onClick={openCreateBuilder} leftSection={<IconBolt size={14} />}>
                  Open builder
                </Button>
              </Stack>
            </Card>

            <Card withBorder radius="lg" className={classes.panelCard} style={{ gridColumn: 'span 2' }}>
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Remediation Catalog</Text>
                <Badge variant="light">{catalogItems.length}</Badge>
              </Group>
              {catalogError ? (
                <Card withBorder radius="md" className={classes.errorCard} mb="sm">
                  <Text size="sm" c="red.7">{catalogError}</Text>
                </Card>
              ) : null}
              {catalogItems.length === 0 ? (
                <Text size="sm" c="dimmed">No remediations defined.</Text>
              ) : (
                <Table withTableBorder highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Remediation</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Updated</Table.Th>
                      <Table.Th>Actions</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {catalogItems.map((row) => (
                      <Table.Tr key={row.remediation_id}>
                        <Table.Td>
                          <Text size="sm" fw={600}>{row.title}</Text>
                          <Text size="xs" c="gray.6">
                            {formatWorkflowLabel(row.executor_type)} • {formatResourceTypeLabel(row.resource_type)} · {row.resource_id}
                          </Text>
                          <Group gap={6} mt={6} wrap="wrap">
                            {(row.actions || []).slice(0, 3).map((action, idx) => (
                              <Badge key={`${row.remediation_id}-action-${idx}`} size="xs" variant="light" color={action.action_type === 'script' ? 'blue' : action.action_type === 'api' ? 'violet' : 'teal'}>
                                {action.action_type}: {actionLabel(action, idx)}
                              </Badge>
                            ))}
                            {(row.actions || []).length > 3 ? (
                              <Badge size="xs" variant="light" color="gray">
                                +{(row.actions || []).length - 3} more
                              </Badge>
                            ) : null}
                          </Group>
                        </Table.Td>
                        <Table.Td>
                          <Badge size="xs" variant="light" color={row.enabled ? 'green' : 'gray'}>
                            {row.enabled ? 'enabled' : 'disabled'}
                          </Badge>
                          <Text size="xs" c="gray.6" mt={4}>
                            {(row.actions || []).length} action{(row.actions || []).length === 1 ? '' : 's'}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm">{formatDateTime(row.updated_at)}</Text>
                        </Table.Td>
                        <Table.Td>
                          <Group gap={6} wrap="wrap">
                            <Button
                              size="compact-xs"
                              variant="light"
                              leftSection={<IconEdit size={12} />}
                              onClick={() => openCatalogEditor(row)}
                            >
                              Edit actions
                            </Button>
                            <Button size="compact-xs" variant="light" loading={mutating} onClick={() => toggleCatalogEnabled(row)}>
                              {row.enabled ? 'Disable' : 'Enable'}
                            </Button>
                            <Button size="compact-xs" variant="light" loading={mutating} onClick={() => cloneCatalogItem(row)}>
                              Clone
                            </Button>
                            <Button
                              size="compact-xs"
                              color="green"
                              loading={mutating}
                              disabled={!selectedIncident?.entity.device_id}
                              onClick={() => executeCatalogItem(row)}
                            >
                              Execute
                            </Button>
                          </Group>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
            </Card>
          </SimpleGrid>
        </Tabs.Panel>

        <Tabs.Panel value="insights" pt="md">
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="md">
            <Card withBorder radius="md" className={classes.kpiCard}>
              <Text size="xs" c="gray.6">Active Signals</Text>
              <Title order={2} c="red.7">{integrationSignalMetrics.actionable}</Title>
            </Card>
            <Card withBorder radius="md" className={classes.kpiCard}>
              <Text size="xs" c="gray.6">Critical Exposure</Text>
              <Title order={2} c="orange.7">{integrationSignalMetrics.critical}</Title>
            </Card>
            <Card withBorder radius="md" className={classes.kpiCard}>
              <Text size="xs" c="gray.6">Policy-Ready</Text>
              <Title order={2} c="olive.7">{integrationSignalMetrics.policyReady}</Title>
            </Card>
            <Card withBorder radius="md" className={classes.kpiCard}>
              <Text size="xs" c="gray.6">Providers Reporting</Text>
              <Title order={2}>{integrationSignalMetrics.providers}</Title>
            </Card>
          </SimpleGrid>

          <SimpleGrid cols={{ base: 1, xl: 2 }} spacing="md" mt="md">
            <Card withBorder radius="lg" className={classes.panelCard}>
              <Group justify="space-between" mb="xs" wrap="wrap">
                <Stack gap={2}>
                  <Text fw={700}>External Signal Feed</Text>
                  <Text size="sm" c="gray.7">
                    Defender and integration telemetry that merits operator action now lands here.
                  </Text>
                </Stack>
                <Badge variant="light" color="blue">
                  {integrationSignalTotal} tracked
                </Badge>
              </Group>
              {integrationSignalsError ? (
                <Card withBorder radius="md" className={classes.errorCard} mb="sm">
                  <Text size="sm" c="red.7">{integrationSignalsError}</Text>
                </Card>
              ) : null}
              <ScrollArea h="calc(100vh - 420px)">
                <Stack gap="xs" pt={2}>
                  {loading ? (
                    <Text size="sm" c="dimmed">Loading external signals...</Text>
                  ) : integrationSignals.length === 0 ? (
                    <Card withBorder radius="md" className={classes.signalLeadCard}>
                      <Text fw={600}>No external signals right now</Text>
                      <Text size="sm" c="gray.7" mt={4}>
                        Integration-backed findings will appear here after a tenant sync.
                      </Text>
                    </Card>
                  ) : (
                    integrationSignals.map((item) => {
                      const affectedAssetLabels = getIntegrationInsightAffectedAssetLabels(item, 3)
                      const remainingAssetCount = Math.max(
                        0,
                        item.affected_asset_count - affectedAssetLabels.length
                      )
                      return (
                        <UnstyledButton
                          key={item.id}
                          className={
                            item.id === selectedIntegrationSignal?.id
                              ? `${classes.signalFeedRow} ${classes.signalFeedRowActive}`
                              : classes.signalFeedRow
                          }
                          type="button"
                          aria-pressed={item.id === selectedIntegrationSignal?.id}
                          onClick={() => setSelectedIntegrationSignalId(item.id)}
                        >
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Stack gap={4} style={{ minWidth: 0 }}>
                              <Group gap={6} wrap="wrap">
                                <Badge size="xs" variant="light" color={integrationSeverityColor(item.severity)}>
                                  {item.severity}
                                </Badge>
                                <Badge size="xs" variant="light" color={integrationStatusColor(item.status)}>
                                  {item.status}
                                </Badge>
                                <Badge size="xs" variant="dot" color="blue">
                                  {providerLabel(item.provider)}
                                </Badge>
                              </Group>
                              <Text fw={600}>{item.title}</Text>
                              <Text size="sm" c="gray.7">{formatRecommendationLabel(item)}</Text>
                              {affectedAssetLabels.length > 0 ? (
                                <Group gap={6} wrap="wrap">
                                  {affectedAssetLabels.map((label) => (
                                    <Badge
                                      key={`${item.id}-${label}`}
                                      size="xs"
                                      variant="light"
                                      color="gray"
                                      className={classes.signalEvidenceChip}
                                    >
                                      {label}
                                    </Badge>
                                  ))}
                                  {remainingAssetCount > 0 ? (
                                    <Badge
                                      size="xs"
                                      variant="outline"
                                      color="gray"
                                      className={classes.signalEvidenceMore}
                                    >
                                      +{remainingAssetCount} more
                                    </Badge>
                                  ) : null}
                                </Group>
                              ) : null}
                              <Group gap="md" wrap="wrap">
                                <Text size="xs" c="gray.6">
                                  {item.affected_asset_count} assets
                                </Text>
                                <Text size="xs" c="gray.6">
                                  {item.affected_finding_count} findings
                                </Text>
                                <Text size="xs" c="gray.6">
                                  {formatRelativeTime(item.last_seen_at)}
                                </Text>
                              </Group>
                            </Stack>
                            <Badge variant="light" color={scoreColor(item.priority_score)}>
                              {item.priority_score}
                            </Badge>
                          </Group>
                        </UnstyledButton>
                      )
                    })
                  )}
                </Stack>
              </ScrollArea>
            </Card>

            <Card withBorder radius="lg" className={classes.panelCard}>
              <Text fw={700} mb="xs">Signal Detail</Text>
              {selectedIntegrationSignal ? (
                <Stack gap="sm">
                  <Box className={classes.signalSummaryBand}>
                    <Group justify="space-between" align="flex-start" wrap="nowrap">
                      <Stack gap={4} style={{ minWidth: 0 }}>
                        <Group gap={6} wrap="wrap">
                          <Badge variant="light" color={integrationSeverityColor(selectedIntegrationSignal.severity)}>
                            {selectedIntegrationSignal.severity}
                          </Badge>
                          <Badge variant="light" color={integrationStatusColor(selectedIntegrationSignal.status)}>
                            {selectedIntegrationSignal.status}
                          </Badge>
                          <Badge variant="dot" color="blue">
                            {providerLabel(selectedIntegrationSignal.provider)}
                          </Badge>
                        </Group>
                        <Text fw={700}>{selectedIntegrationSignal.title}</Text>
                        <Text size="sm" c="gray.7">
                          {selectedIntegrationSignal.summary || formatRecommendationLabel(selectedIntegrationSignal)}
                        </Text>
                      </Stack>
                      <Badge variant="filled" color={scoreColor(selectedIntegrationSignal.priority_score)}>
                        Priority {selectedIntegrationSignal.priority_score}
                      </Badge>
                    </Group>
                  </Box>

                  <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
                    <Card withBorder radius="md" className={classes.signalLeadCard}>
                      <Text size="xs" c="gray.6">Software</Text>
                      <Text fw={600}>{formatSoftwareLabel(selectedIntegrationSignal)}</Text>
                      <Text size="xs" c="gray.6" mt={6}>
                        Current {selectedIntegrationSignal.software_version || 'unknown'}
                      </Text>
                      <Text size="xs" c="gray.6">
                        Target {selectedIntegrationSignal.recommended_version || 'not provided'}
                      </Text>
                    </Card>
                    <Card withBorder radius="md" className={classes.signalLeadCard}>
                      <Text size="xs" c="gray.6">Blast radius</Text>
                      <Text fw={600}>
                        {selectedIntegrationSignal.affected_asset_count} assets / {selectedIntegrationSignal.affected_finding_count} findings
                      </Text>
                      <Text size="xs" c="gray.6" mt={6}>
                        Category {selectedIntegrationSignal.category}
                      </Text>
                      <Text size="xs" c="gray.6">
                        Last seen {formatDateTime(selectedIntegrationSignal.last_seen_at)}
                      </Text>
                    </Card>
                  </SimpleGrid>

                  <Card withBorder radius="md" className={classes.signalLeadCard}>
                    <Group justify="space-between" align="center" wrap="wrap" mb={8}>
                      <Box>
                        <Text size="xs" c="gray.6">Affected devices</Text>
                        <Text fw={600}>
                          {selectedIntegrationSignal.affected_asset_count} impacted endpoint
                          {selectedIntegrationSignal.affected_asset_count === 1 ? '' : 's'}
                        </Text>
                      </Box>
                      {selectedIntegrationSignal.affected_asset_count >
                      getIntegrationInsightAffectedAssets(selectedIntegrationSignal).length ? (
                        <Badge variant="light" color="gray">
                          +
                          {selectedIntegrationSignal.affected_asset_count -
                            getIntegrationInsightAffectedAssets(selectedIntegrationSignal).length}{' '}
                          more in telemetry
                        </Badge>
                      ) : null}
                    </Group>
                    {getIntegrationInsightAffectedAssets(selectedIntegrationSignal).length > 0 ? (
                      <Group gap={8} wrap="wrap">
                        {getIntegrationInsightAffectedAssets(selectedIntegrationSignal).map((asset, idx) => (
                          <Badge
                            key={`${selectedIntegrationSignal.id}-${asset.device_id || asset.asset_external_id || asset.display_name || idx}`}
                            variant="light"
                            color="gray"
                            className={classes.signalDeviceChip}
                          >
                            {formatAffectedAssetLabel(asset)}
                          </Badge>
                        ))}
                      </Group>
                    ) : (
                      <Text size="sm" c="gray.6">
                        Device names were not included in the provider telemetry for this signal yet.
                      </Text>
                    )}
                  </Card>

                  <Group gap="xs" wrap="wrap">
                    <Button
                      size="compact-sm"
                      variant="default"
                      loading={mutating}
                      onClick={() => applyIntegrationSignalAction('accept')}
                    >
                      Accept
                    </Button>
                    <Button
                      size="compact-sm"
                      variant="default"
                      loading={mutating}
                      onClick={() => applyIntegrationSignalAction('dismiss')}
                    >
                      Dismiss
                    </Button>
                    <Button
                      component={Link}
                      to="/ops/integrations"
                      size="compact-sm"
                      variant="light"
                      leftSection={<IconArrowUpRight size={12} />}
                    >
                      Open integrations
                    </Button>
                  </Group>

                  <Divider />
                  <Group justify="space-between" align="center" wrap="wrap">
                    <Box>
                      <Text fw={600} size="sm">Remediation options</Text>
                      <Text size="xs" c="gray.6">
                        Apply an existing Baseliner policy directly from the signal feed.
                      </Text>
                    </Box>
                    {integrationPoliciesLoading ? <Badge variant="light">Loading</Badge> : null}
                  </Group>
                  {integrationPoliciesError ? (
                    <Text size="sm" c="red.7">{integrationPoliciesError}</Text>
                  ) : null}
                  <Stack gap="xs">
                    {integrationPolicies.length === 0 && !integrationPoliciesLoading ? (
                      <Card withBorder radius="md" className={classes.signalPolicyCard}>
                        <Text fw={600}>No matched remediation policy yet</Text>
                        <Text size="sm" c="gray.7" mt={4}>
                          Add or tune a package policy in Integrations to let operators remediate this signal in one step.
                        </Text>
                      </Card>
                    ) : (
                      integrationPolicies.slice(0, 4).map((policy) => (
                        <Card key={policy.policy_id} withBorder radius="md" className={classes.signalPolicyCard}>
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Stack gap={4} style={{ minWidth: 0 }}>
                              <Text fw={600}>{policy.policy_name}</Text>
                              <Text size="sm" c="gray.7">{policy.rationale}</Text>
                              <Badge size="xs" variant="light" color="olive">
                                Match score {policy.score}
                              </Badge>
                            </Stack>
                            <Button
                              size="xs"
                              color="green"
                              loading={mutating}
                              onClick={() => applyIntegrationSignalAction('remediate', policy.policy_id)}
                            >
                              Apply policy
                            </Button>
                          </Group>
                        </Card>
                      ))
                    )}
                  </Stack>
                </Stack>
              ) : (
                <Text size="sm" c="dimmed">Select an external signal from the feed.</Text>
              )}
            </Card>
          </SimpleGrid>

          <Card withBorder radius="lg" className={classes.panelCard} mt="md">
            <Text fw={700} mb={4}>Signal Posture</Text>
            <Text size="sm" c="gray.7">
              Incident Center now carries integration-backed exposure signals so operators can triage third-party telemetry beside native Baseliner incidents and remediation flows.
            </Text>
            <Box mt="sm">
              <Text size="xs" c="gray.6">Most recent external signal</Text>
              <Text size="sm">
                {selectedIntegrationSignal?.last_seen_at
                  ? formatDateTime(selectedIntegrationSignal.last_seen_at)
                  : '—'}
              </Text>
            </Box>
          </Card>
        </Tabs.Panel>
      </Tabs>

      <RemediationActionBuilderModal
        opened={builderOpen}
        title={
          builderMode === 'create'
            ? `Build remediation • ${creatingResourceType}:${creatingResourceId || 'new'}`
            : `Edit remediation • ${builderTarget?.title || 'action graph'}`
        }
        description="Compose remediation actions visually and apply them as an ordered execution path."
        initialActions={builderInitialActions}
        scriptOptions={scriptOptions}
        agentReleaseOptions={agentReleaseOptions}
        saving={mutating}
        onClose={() => {
          if (mutating) return
          setBuilderOpen(false)
          setBuilderTarget(null)
        }}
        onSave={saveCatalogActions}
      />
    </Stack>
  )
}
