import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Code,
  Divider,
  Group,
  Modal,
  NumberInput,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { showNotification } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as adminApi from '../../lib/adminApi'
import { api, type SoftwareLibraryListItem } from '../../lib/api'
import type { MaintenanceRunRecord } from '../../lib/adminTypes'
import ConfirmDangerModal from './ConfirmDangerModal'
import workspaceClasses from '../../styles/workspaceChrome.module.css'

type UpdateScopeType = 'tenant' | 'device' | 'group'
type UpdateSource = 'winget' | 'windows_update'
type UpdateClass = 'security' | 'quality'
type RebootPolicy = 'defer' | 'allow'

type OfferFreshnessMeta = {
  state: 'fresh' | 'aging' | 'stale' | 'unknown'
  label: string
  tone: 'olive' | 'yellow' | 'orange' | 'gray'
  detail: string
}

type OfferOwnershipMeta = {
  state: 'managed_by_policy' | 'library_managed' | 'ad_hoc' | 'windows_update' | 'unclassified'
  label: string
  tone: 'olive' | 'teal' | 'gray' | 'blue' | 'yellow'
  detail: string
}

type ApplicationOwnershipSummary = {
  state: 'managed_by_policy' | 'library_managed' | 'ad_hoc' | 'mixed' | 'unclassified'
  label: string
  tone: 'olive' | 'teal' | 'gray' | 'yellow'
  detail: string
}

type ApplicationMaintenanceRow = {
  key: string
  name: string
  updateKey: string
  deviceCount: number
  deviceLabel: string
  offerCount: number
  versionLabel: string
  rebootRequiredCount: number
  freshness: OfferFreshnessMeta
  ownership: ApplicationOwnershipSummary
  maintenanceLabel: string
  maintenanceDetail: string
  libraryItemId: string | null
  libraryItemName: string | null
  libraryHref: string | null
}

type ApplicationCoverageSummary = {
  color: 'olive' | 'blue' | 'yellow'
  title: string
  detail: string
}

type ApplicationOnboardingSuggestion = {
  key: string
  name: string
  context: string
  reason: string
  action: string
  ctaLabel: string
}

type ApplicationPolicyActionContext = {
  key: string
  name: string
  updateKey: string
  libraryItemId: string | null
  libraryItemName: string | null
  libraryHref: string | null
  deviceCount: number
  deviceLabel: string
  offerCount: number
  ownershipState:
    | ApplicationOwnershipSummary['state']
    | OfferOwnershipMeta['state']
}

type OperationsPanelProps = {
  tenantId: string | null
}

const STORAGE_PREFIX = 'baseliner:admin:maintenanceRuns:'
const UPDATE_OFFER_LIMIT = 500
const APPLICATION_ROW_LIMIT = 12

function loadRuns(tenantId: string): MaintenanceRunRecord[] {
  const raw = localStorage.getItem(`${STORAGE_PREFIX}${tenantId}`)
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw) as MaintenanceRunRecord[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveRuns(tenantId: string, runs: MaintenanceRunRecord[]) {
  localStorage.setItem(`${STORAGE_PREFIX}${tenantId}`, JSON.stringify(runs.slice(0, 20)))
}

function prettySource(source: string) {
  if (source === 'windows_update') return 'Windows Update'
  if (source === 'winget') return 'winget'
  return source
}

function historyBadgeColor(status: string) {
  if (status === 'succeeded') return 'green'
  if (status === 'failed') return 'red'
  if (status === 'pending' || status === 'leased') return 'blue'
  return 'gray'
}

function shortScope(scopeType: string, scopeId?: string | null) {
  if (!scopeId) return scopeType
  return `${scopeType}:${scopeId}`
}

function shortId(value?: string | null) {
  const normalized = String(value ?? '').trim()
  if (!normalized) return '—'
  if (normalized.length <= 14) return normalized
  return `${normalized.slice(0, 8)}…${normalized.slice(-4)}`
}

function normalizeLookupValue(value?: string | null) {
  return String(value ?? '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
}

function relativeTimeLabelFrom(value?: string | null, nowMs: number = Date.now()) {
  if (!value) return '—'
  const ts = new Date(value).getTime()
  if (Number.isNaN(ts)) return '—'
  const diff = nowMs - ts
  if (diff < 0) return 'just now'
  const seconds = Math.floor(diff / 1000)
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d ago`
  const months = Math.floor(days / 30)
  if (months < 12) return `${months}mo ago`
  const years = Math.floor(months / 12)
  return `${years}y ago`
}

function formatTimestampLabel(value?: string | null) {
  if (!value) return 'Unknown'
  const ts = new Date(value).getTime()
  if (Number.isNaN(ts)) return 'Unknown'
  return new Date(ts).toLocaleString()
}

function mapOfferFreshness(offer: adminApi.DeviceUpdateOfferRecord): OfferFreshnessMeta {
  const relativeLabel = relativeTimeLabelFrom(offer.detected_at)
  const absoluteLabel = formatTimestampLabel(offer.detected_at)
  if (offer.freshness_state === 'fresh' && offer.freshness_age_hours != null) {
    return {
      state: 'fresh',
      label: 'Fresh',
      tone: 'olive',
      detail: `Detected ${relativeLabel} (${absoluteLabel}).`,
    }
  }
  if (offer.freshness_state === 'aging' && offer.freshness_age_hours != null) {
    return {
      state: 'aging',
      label: 'Aging',
      tone: 'yellow',
      detail: `Detected ${relativeLabel}. Run another scan if you need same-day confidence.`,
    }
  }
  if (offer.freshness_state === 'stale' && offer.freshness_age_hours != null) {
    return {
      state: 'stale',
      label: 'Stale',
      tone: 'orange',
      detail: `Detected ${relativeLabel}. Cached data is older than 3 days.`,
    }
  }

  const detectedMs = new Date(offer.detected_at).getTime()
  if (Number.isNaN(detectedMs)) {
    return {
      state: 'unknown',
      label: 'Unknown',
      tone: 'gray',
      detail: 'Detection time could not be parsed for this cached offer.',
    }
  }

  const ageHours = Math.max(0, (Date.now() - detectedMs) / (1000 * 60 * 60))
  if (ageHours < 24) {
    return {
      state: 'fresh',
      label: 'Fresh',
      tone: 'olive',
      detail: `Detected ${relativeLabel} (${absoluteLabel}).`,
    }
  }
  if (ageHours < 72) {
    return {
      state: 'aging',
      label: 'Aging',
      tone: 'yellow',
      detail: `Detected ${relativeLabel}. Run another scan if you need same-day confidence.`,
    }
  }
  return {
    state: 'stale',
    label: 'Stale',
    tone: 'orange',
    detail: `Detected ${relativeLabel}. Cached data is older than 3 days.`,
  }
}

function mapOfferOwnership(offer: adminApi.DeviceUpdateOfferRecord): OfferOwnershipMeta {
  if (offer.source !== 'winget' || offer.ownership_state === 'windows_update') {
    return {
      state: 'windows_update',
      label: 'Windows Update',
      tone: 'blue',
      detail: 'Handled as an operating system update, not a Software Library application.',
    }
  }
  if (offer.ownership_state === 'managed_by_policy') {
    return {
      state: 'managed_by_policy',
      label: 'Managed by policy',
      tone: 'olive',
      detail: offer.ownership_library_item_name
        ? `${offer.ownership_library_item_name} is already declared in policy.`
        : 'Already declared in policy.',
    }
  }
  if (offer.ownership_state === 'library_managed') {
    return {
      state: 'library_managed',
      label: 'Library managed',
      tone: 'teal',
      detail: offer.ownership_library_item_name
        ? `${offer.ownership_library_item_name} is in Software Library, but not assigned to policy yet.`
        : 'In Software Library, but not assigned to policy yet.',
    }
  }
  if (offer.ownership_state === 'ad_hoc') {
    return {
      state: 'ad_hoc',
      label: 'Ad hoc',
      tone: 'gray',
      detail: 'Raw update offer only. Baseliner is not managing this application yet.',
    }
  }
  return {
    state: 'unclassified',
    label: 'Unclassified',
    tone: 'yellow',
    detail: 'Ownership data was not returned for this offer.',
  }
}

function buildSoftwareLibraryById(items: SoftwareLibraryListItem[]) {
  return new Map(items.map((item) => [item.id, item] as const))
}

function buildSoftwareLibraryItemHref(item: Pick<SoftwareLibraryListItem, 'id' | 'scope'>) {
  const params = new URLSearchParams()
  params.set('tab', 'software')
  params.set('softwareId', item.id)
  params.set('softwareScope', item.scope === 'global' ? 'global' : 'local')
  return `/library?${params.toString()}`
}

function summarizeApplicationOwnership(ownerships: OfferOwnershipMeta[]): ApplicationOwnershipSummary {
  const counts = ownerships.reduce(
    (acc, ownership) => {
      acc[ownership.state] = (acc[ownership.state] ?? 0) + 1
      return acc
    },
    {} as Record<OfferOwnershipMeta['state'], number>
  )
  const activeStates = Object.entries(counts).filter(([, count]) => count > 0)
  if (activeStates.length <= 1) {
    const state = (activeStates[0]?.[0] ?? 'unclassified') as OfferOwnershipMeta['state']
    if (state === 'managed_by_policy') {
      return {
        state,
        label: 'Managed by policy',
        tone: 'olive',
        detail: 'All loaded offers for this application are already governed by policy.',
      }
    }
    if (state === 'library_managed') {
      return {
        state,
        label: 'Library managed',
        tone: 'teal',
        detail: 'In Software Library, but the loaded offers are not yet policy-managed.',
      }
    }
    if (state === 'ad_hoc') {
      return {
        state,
        label: 'Ad hoc',
        tone: 'gray',
        detail: 'The loaded offers are still raw detections with no Software Library or policy owner.',
      }
    }
    return {
      state: 'unclassified',
      label: 'Unclassified',
      tone: 'yellow',
      detail: 'Ownership data is incomplete for the loaded offers in this application group.',
    }
  }

  const mixedSummary = [
    counts.managed_by_policy ? `${counts.managed_by_policy} policy-managed` : null,
    counts.library_managed ? `${counts.library_managed} library-managed` : null,
    counts.ad_hoc ? `${counts.ad_hoc} ad hoc` : null,
    counts.unclassified ? `${counts.unclassified} unclassified` : null,
  ]
    .filter(Boolean)
    .join(', ')

  return {
    state: 'mixed',
    label: 'Mixed ownership',
    tone: 'yellow',
    detail: `Loaded offers span multiple ownership states: ${mixedSummary}.`,
  }
}

function summarizeApplicationFreshness(
  offers: adminApi.DeviceUpdateOfferRecord[],
  freshnessItems: OfferFreshnessMeta[]
): OfferFreshnessMeta {
  const stale = freshnessItems.filter((item) => item.state === 'stale').length
  const aging = freshnessItems.filter((item) => item.state === 'aging').length
  const oldest = offers
    .map((offer) => new Date(offer.detected_at).getTime())
    .filter((value) => !Number.isNaN(value))
    .sort((left, right) => left - right)[0]
  const oldestLabel = oldest ? relativeTimeLabelFrom(new Date(oldest).toISOString()) : '—'

  if (stale > 0) {
    return {
      state: 'stale',
      label: 'Stale',
      tone: 'orange',
      detail: `${stale} device offer(s) are stale. Oldest cached offer ${oldestLabel}.`,
    }
  }
  if (aging > 0) {
    return {
      state: 'aging',
      label: 'Aging',
      tone: 'yellow',
      detail: `${aging} device offer(s) are aging. Oldest cached offer ${oldestLabel}.`,
    }
  }
  if (freshnessItems.some((item) => item.state === 'fresh')) {
    return {
      state: 'fresh',
      label: 'Fresh',
      tone: 'olive',
      detail: `All loaded offers for this application were detected recently. Oldest cached offer ${oldestLabel}.`,
    }
  }
  return {
    state: 'unknown',
    label: 'Unknown',
    tone: 'gray',
    detail: 'Detection age could not be established for the loaded offers in this application group.',
  }
}

function applicationMaintenanceCopy(ownership: ApplicationOwnershipSummary) {
  if (ownership.state === 'managed_by_policy') {
    return {
      label: 'Governed by policy',
      detail: 'Review raw evidence only when you need device-level detail.',
    }
  }
  if (ownership.state === 'library_managed') {
    return {
      label: 'Attach to policy',
      detail: 'Use the matched Software Library item and add it to a policy.',
    }
  }
  if (ownership.state === 'ad_hoc') {
    return {
      label: 'Capture and govern',
      detail: 'Capture this package into Software Library, then add it to policy.',
    }
  }
  return {
    label: 'Normalize ownership',
    detail: 'Standardize this package through one library-backed policy path.',
  }
}

function summarizeApplicationCoverage(summary: {
  total: number
  managedByPolicy: number
  libraryManaged: number
  adHoc: number
  mixed: number
  stale: number
}): ApplicationCoverageSummary | null {
  if (summary.total === 0) return null
  if (summary.managedByPolicy === 0 && summary.libraryManaged > 0) {
    return {
      color: 'blue',
      title: 'Loaded applications still need policy assignment',
      detail: `${summary.libraryManaged} of ${summary.total} loaded applications already exist in Software Library, but none of the current offers are policy-managed yet.`,
    }
  }
  if (summary.adHoc > 0 && summary.libraryManaged === 0 && summary.managedByPolicy === 0) {
    return {
      color: 'yellow',
      title: 'Loaded applications are still unmanaged',
      detail: `${summary.adHoc} loaded applications only appear as raw update offers. Start by onboarding the recurring ones into Software Library.`,
    }
  }
  if (summary.adHoc > 0 || summary.mixed > 0) {
    return {
      color: 'yellow',
      title: 'Coverage is improving, but ownership is still uneven',
      detail: `${summary.managedByPolicy} policy-managed, ${summary.libraryManaged} library-only, and ${summary.adHoc} ad hoc applications are present in the current offer set.`,
    }
  }
  return {
    color: 'olive',
    title: 'Loaded applications are largely governed',
    detail: `${summary.managedByPolicy} of ${summary.total} loaded applications are already policy-managed in the current offer set.`,
  }
}

function buildOnboardingSuggestion(
  row: Pick<
    ApplicationMaintenanceRow,
    'key' | 'name' | 'deviceCount' | 'deviceLabel' | 'offerCount' | 'freshness' | 'ownership'
  >
): ApplicationOnboardingSuggestion {
  const offerLabel = `${row.offerCount} loaded offer row${row.offerCount === 1 ? '' : 's'}`
  const deviceScope =
    row.deviceCount > 1
      ? `Showing up across ${row.deviceLabel} in the current offer set.`
      : `Showing up on ${row.deviceLabel} in the current offer set.`
  const freshnessHint =
    row.freshness.state === 'stale'
      ? 'Refresh the scan before onboarding if you need current package evidence.'
      : 'Current offer data is recent enough to start onboarding now.'
  const action =
    row.ownership.state === 'library_managed'
      ? 'Use the matched Software Library item and place it into a policy without leaving Operations.'
      : row.deviceCount > 1
        ? 'Capture it into Software Library first, then create or extend a policy for the fleet.'
        : 'Capture it into Software Library now, then decide whether it should become a policy-managed standard.'
  const ctaLabel = row.ownership.state === 'library_managed' ? 'Attach to policy' : 'Capture and govern'

  return {
    key: row.key,
    name: row.name,
    context: `${offerLabel} on ${row.deviceLabel}.`,
    reason: `${deviceScope} ${freshnessHint}`,
    action,
    ctaLabel,
  }
}

function buildPolicyDocumentWithSoftwareItem(
  document: Record<string, unknown> | null | undefined,
  softwareItemId: string
) {
  const baseDocument =
    document && typeof document === 'object' && !Array.isArray(document) ? { ...document } : {}
  const resources = Array.isArray(baseDocument.resources) ? [...baseDocument.resources] : []
  const alreadyPresent = resources.some((resource) => {
    if (!resource || typeof resource !== 'object' || Array.isArray(resource)) return false
    return (
      String((resource as Record<string, unknown>).type || '').trim() === 'software.library_item' &&
      String((resource as Record<string, unknown>).id || '').trim() === softwareItemId
    )
  })
  if (!alreadyPresent) {
    resources.push({
      type: 'software.library_item',
      id: softwareItemId,
      ensure: 'present',
    })
  }
  return {
    alreadyPresent,
    document: {
      ...baseDocument,
      resources,
    },
  }
}

function managementButtonLabel(ownershipState: ApplicationPolicyActionContext['ownershipState']) {
  if (ownershipState === 'library_managed') return 'Attach to policy'
  if (ownershipState === 'ad_hoc') return 'Capture and govern'
  if (ownershipState === 'mixed') return 'Normalize'
  return 'Manage'
}

export default function OperationsPanel({ tenantId }: OperationsPanelProps) {
  const queryClient = useQueryClient()
  const [keepDays, setKeepDays] = useState<number | ''>(30)
  const [keepRunsPerDevice, setKeepRunsPerDevice] = useState<number | ''>(10)
  const [lastResult, setLastResult] = useState<adminApi.PruneResponse | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [runs, setRuns] = useState<MaintenanceRunRecord[]>([])
  const [windows, setWindows] = useState<adminApi.AutomationWindowRecord[]>([])
  const [windowScopeType, setWindowScopeType] = useState<UpdateScopeType>('tenant')
  const [windowScopeId, setWindowScopeId] = useState('')
  const [windowReason, setWindowReason] = useState('')
  const [windowDurationHours, setWindowDurationHours] = useState<number | ''>(2)
  const [manualScopeType, setManualScopeType] = useState<UpdateScopeType>('tenant')
  const [manualScopeId, setManualScopeId] = useState('')
  const [manualReason, setManualReason] = useState('')
  const [rebootPolicy, setRebootPolicy] = useState<RebootPolicy>('defer')
  const [offerFilterQuery, setOfferFilterQuery] = useState('')
  const [offerSourceFilter, setOfferSourceFilter] = useState<'all' | UpdateSource>('all')
  const [applicationSearch, setApplicationSearch] = useState('')
  const [showAllApplications, setShowAllApplications] = useState(false)
  const [showOfferInventory, setShowOfferInventory] = useState(false)
  const [historyStatusFilter, setHistoryStatusFilter] = useState<
    'all' | 'pending' | 'leased' | 'succeeded' | 'failed'
  >('all')
  const [useWinget, setUseWinget] = useState(true)
  const [useWindowsUpdate, setUseWindowsUpdate] = useState(true)
  const [useSecurity, setUseSecurity] = useState(true)
  const [useQuality, setUseQuality] = useState(true)
  const [policyModalContext, setPolicyModalContext] =
    useState<ApplicationPolicyActionContext | null>(null)
  const [policyMode, setPolicyMode] = useState<'create' | 'existing'>('create')
  const [policyName, setPolicyName] = useState('')
  const [existingPolicyId, setExistingPolicyId] = useState<string | null>(null)
  const [captureName, setCaptureName] = useState('')
  const [capturePublisher, setCapturePublisher] = useState('')
  const [captureWingetId, setCaptureWingetId] = useState('')

  useEffect(() => {
    if (!tenantId) return
    setRuns(loadRuns(tenantId))
  }, [tenantId])

  const summaryQ = useQuery({
    queryKey: ['admin', 'updates', 'summary', tenantId],
    queryFn: () => adminApi.getUpdatesSummary(tenantId!),
    enabled: !!tenantId,
  })
  const offersQ = useQuery({
    queryKey: ['admin', 'updates', 'offers', tenantId, offerSourceFilter],
    queryFn: () =>
      adminApi.listUpdateOffers(tenantId!, {
        source: offerSourceFilter === 'all' ? null : offerSourceFilter,
        limit: UPDATE_OFFER_LIMIT,
      }),
    enabled: !!tenantId,
  })
  const softwareLibraryQ = useQuery({
    queryKey: ['software-library-v2', 'operations-panel', tenantId],
    enabled: !!tenantId,
    queryFn: () => api.listSoftwareLibraryV2({ scope: 'all', limit: 500, include_inactive: false }),
    staleTime: 60_000,
  })
  const policiesQ = useQuery({
    queryKey: ['policies', 'operations-panel', tenantId],
    enabled: !!tenantId,
    queryFn: () => adminApi.listPolicies({ limit: 500, include_inactive: false }),
    staleTime: 30_000,
  })
  const historyQ = useQuery({
    queryKey: ['admin', 'updates', 'history', tenantId],
    queryFn: () => adminApi.listUpdateHistory(tenantId!, { limit: 50 }),
    enabled: !!tenantId,
  })

  const filteredHistory = useMemo(() => {
    const rows = historyQ.data ?? []
    if (historyStatusFilter === 'all') return rows
    return rows.filter((row) => row.status === historyStatusFilter)
  }, [historyQ.data, historyStatusFilter])
  const offers = offersQ.data ?? []
  const filteredOffers = useMemo(() => {
    const query = normalizeLookupValue(offerFilterQuery)
    if (!query) return offers
    return offers.filter((offer) => {
      const hostname = normalizeLookupValue(offer.device_hostname)
      const deviceId = normalizeLookupValue(offer.device_id)
      const shortenedDeviceId = normalizeLookupValue(shortId(offer.device_id))
      return (
        hostname.includes(query) ||
        deviceId.includes(query) ||
        shortenedDeviceId.includes(query)
      )
    })
  }, [offers, offerFilterQuery])
  const softwareLibraryById = useMemo(
    () => buildSoftwareLibraryById(softwareLibraryQ.data?.items ?? []),
    [softwareLibraryQ.data?.items]
  )
  const applicationRows = useMemo<ApplicationMaintenanceRow[]>(() => {
    const grouped = new Map<
      string,
      {
        name: string
        offers: adminApi.DeviceUpdateOfferRecord[]
        ownerships: OfferOwnershipMeta[]
        freshnessItems: OfferFreshnessMeta[]
        deviceIds: Set<string>
        versions: Set<string>
        rebootRequiredCount: number
        libraryItemIds: Set<string>
      }
    >()

    for (const offer of offers) {
      if (offer.source !== 'winget') continue
      const key = normalizeLookupValue(offer.update_key || offer.title) || offer.id
      const existing = grouped.get(key) ?? {
        name: offer.title || offer.update_key || 'Unknown application',
        offers: [],
        ownerships: [],
        freshnessItems: [],
        deviceIds: new Set<string>(),
        versions: new Set<string>(),
        rebootRequiredCount: 0,
        libraryItemIds: new Set<string>(),
      }
      existing.offers.push(offer)
      existing.ownerships.push(mapOfferOwnership(offer))
      existing.freshnessItems.push(mapOfferFreshness(offer))
      existing.deviceIds.add(offer.device_id)
      if (offer.available_version || offer.current_version) {
        existing.versions.add(offer.available_version || offer.current_version || '')
      }
      if (offer.reboot_required) existing.rebootRequiredCount += 1
      if (offer.ownership_library_item_id) {
        existing.libraryItemIds.add(offer.ownership_library_item_id)
      }
      grouped.set(key, existing)
    }

    return Array.from(grouped.entries())
      .map(([key, group]) => {
        const ownership = summarizeApplicationOwnership(group.ownerships)
        const freshness = summarizeApplicationFreshness(group.offers, group.freshnessItems)
        const maintenance = applicationMaintenanceCopy(ownership)
        const [singleLibraryItemId] = Array.from(group.libraryItemIds)
        const libraryItem =
          group.libraryItemIds.size === 1 && singleLibraryItemId
            ? softwareLibraryById.get(singleLibraryItemId) ?? null
            : null
        return {
          key,
          name: group.name,
          updateKey: String(group.offers[0]?.update_key || group.offers[0]?.title || key),
          deviceCount: group.deviceIds.size,
          deviceLabel: group.deviceIds.size === 1 ? '1 device' : `${group.deviceIds.size} devices`,
          offerCount: group.offers.length,
          versionLabel:
            group.versions.size === 0
              ? '—'
              : group.versions.size === 1
                ? Array.from(group.versions)[0] || '—'
                : `${group.versions.size} versions`,
          rebootRequiredCount: group.rebootRequiredCount,
          freshness,
          ownership,
          maintenanceLabel: maintenance.label,
          maintenanceDetail: maintenance.detail,
          libraryItemId: libraryItem?.id ?? singleLibraryItemId ?? null,
          libraryItemName: libraryItem?.name ?? group.offers[0]?.ownership_library_item_name ?? null,
          libraryHref: libraryItem ? buildSoftwareLibraryItemHref(libraryItem) : null,
        } satisfies ApplicationMaintenanceRow
      })
      .sort((left, right) => {
        const ownershipRank = (row: ApplicationMaintenanceRow) => {
          if (row.ownership.state === 'mixed') return 0
          if (row.ownership.state === 'ad_hoc') return 1
          if (row.ownership.state === 'library_managed') return 2
          if (row.ownership.state === 'managed_by_policy') return 3
          return 4
        }
        const freshnessRank = (row: ApplicationMaintenanceRow) => {
          if (row.freshness.state === 'stale') return 0
          if (row.freshness.state === 'aging') return 1
          if (row.freshness.state === 'fresh') return 2
          return 3
        }
        return (
          ownershipRank(left) - ownershipRank(right) ||
          freshnessRank(left) - freshnessRank(right) ||
          right.deviceCount - left.deviceCount ||
          left.name.localeCompare(right.name)
        )
      })
  }, [offers, softwareLibraryById])
  const filteredApplicationRows = useMemo(() => {
    const query = applicationSearch.trim().toLowerCase()
    if (!query) return applicationRows
    return applicationRows.filter((row) => {
      return (
        row.name.toLowerCase().includes(query) ||
        row.ownership.label.toLowerCase().includes(query) ||
        row.maintenanceLabel.toLowerCase().includes(query)
      )
    })
  }, [applicationRows, applicationSearch])
  const visibleApplicationRows =
    showAllApplications || filteredApplicationRows.length <= APPLICATION_ROW_LIMIT
      ? filteredApplicationRows
      : filteredApplicationRows.slice(0, APPLICATION_ROW_LIMIT)
  const hasApplicationOverflow = filteredApplicationRows.length > APPLICATION_ROW_LIMIT
  const applicationSummary = useMemo(() => {
    return applicationRows.reduce(
      (acc, row) => {
        acc.total += 1
        if (row.ownership.state === 'managed_by_policy') acc.managedByPolicy += 1
        else if (row.ownership.state === 'library_managed') acc.libraryManaged += 1
        else if (row.ownership.state === 'ad_hoc') acc.adHoc += 1
        else if (row.ownership.state === 'mixed') acc.mixed += 1
        if (row.freshness.state === 'stale') acc.stale += 1
        return acc
      },
      { total: 0, managedByPolicy: 0, libraryManaged: 0, adHoc: 0, mixed: 0, stale: 0 }
    )
  }, [applicationRows])
  const estimatedMatchingOffers = useMemo(() => {
    if (offerFilterQuery.trim()) return null
    if (offerSourceFilter === 'winget') return summaryQ.data?.winget_available ?? null
    if (offerSourceFilter === 'windows_update') {
      return summaryQ.data?.windows_update_available ?? null
    }
    return summaryQ.data?.total_available ?? null
  }, [offerFilterQuery, offerSourceFilter, summaryQ.data])
  const partialOfferWindow =
    estimatedMatchingOffers != null && offers.length < estimatedMatchingOffers
  const applicationCoverage = useMemo(
    () => summarizeApplicationCoverage(applicationSummary),
    [applicationSummary]
  )
  const onboardingSuggestions = useMemo(
    () =>
      applicationRows
        .filter(
          (row) => row.ownership.state === 'ad_hoc' || row.ownership.state === 'library_managed'
        )
        .slice(0, 4)
        .map((row) => buildOnboardingSuggestion(row)),
    [applicationRows]
  )
  const applicationRowByKey = useMemo(
    () => new Map(applicationRows.map((row) => [row.key, row] as const)),
    [applicationRows]
  )
  const policyOptions = useMemo(
    () =>
      (policiesQ.data?.items ?? []).map((item) => ({
        value: item.id,
        label: item.name ? `${item.name} (${shortId(item.id)})` : shortId(item.id),
      })),
    [policiesQ.data?.items]
  )
  const modalHasMatchedLibraryItem = Boolean(policyModalContext?.libraryItemId)

  const buildPolicyActionContextFromRow = (
    row: Pick<
      ApplicationMaintenanceRow,
      'key' | 'name' | 'updateKey' | 'libraryItemId' | 'libraryItemName' | 'libraryHref' | 'deviceCount' | 'deviceLabel' | 'offerCount' | 'ownership'
    >
  ): ApplicationPolicyActionContext => ({
    key: row.key,
    name: row.name,
    updateKey: row.updateKey,
    libraryItemId: row.libraryItemId,
    libraryItemName: row.libraryItemName,
    libraryHref: row.libraryHref,
    deviceCount: row.deviceCount,
    deviceLabel: row.deviceLabel,
    offerCount: row.offerCount,
    ownershipState: row.ownership.state,
  })

  const buildPolicyActionContextFromOffer = (
    offer: adminApi.DeviceUpdateOfferRecord
  ): ApplicationPolicyActionContext => {
    const libraryItem = offer.ownership_library_item_id
      ? softwareLibraryById.get(offer.ownership_library_item_id) ?? null
      : null
    const offerOwnership = mapOfferOwnership(offer)
    return {
      key: offer.id,
      name: offer.title || offer.update_key || 'Unknown application',
      updateKey: String(offer.update_key || offer.title || offer.id),
      libraryItemId: libraryItem?.id ?? offer.ownership_library_item_id ?? null,
      libraryItemName: libraryItem?.name ?? offer.ownership_library_item_name ?? null,
      libraryHref: libraryItem ? buildSoftwareLibraryItemHref(libraryItem) : null,
      deviceCount: 1,
      deviceLabel: offer.device_hostname || shortId(offer.device_id),
      offerCount: 1,
      ownershipState: offerOwnership.state,
    }
  }

  const selectedSources = [
    ...(useWinget ? (['winget'] as const) : []),
    ...(useWindowsUpdate ? (['windows_update'] as const) : []),
  ]
  const selectedClasses = [
    ...(useSecurity ? (['security'] as const) : []),
    ...(useQuality ? (['quality'] as const) : []),
  ]
  const actionDisabled = selectedSources.length === 0 || selectedClasses.length === 0
  const manualScopeIdValue = manualScopeType === 'tenant' ? null : manualScopeId.trim() || null

  const estimatedDeletions = useMemo(() => {
    if (!lastResult?.dry_run) return null
    return {
      runs: lastResult.counts?.runs ?? 0,
      runItems: lastResult.counts?.run_items ?? 0,
      logEvents: lastResult.counts?.log_events ?? 0,
    }
  }, [lastResult])

  const refreshWindows = async () => {
    if (!tenantId) return
    try {
      const rows = await adminApi.listAutomationWindows(tenantId)
      setWindows(rows)
    } catch (err) {
      showNotification({
        title: 'Unable to load live windows',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    }
  }

  useEffect(() => {
    void refreshWindows()
  }, [tenantId])

  const invalidateUpdates = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['admin', 'updates', 'summary', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['admin', 'updates', 'offers', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['admin', 'updates', 'history', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['admin', 'integrations', 'insights', tenantId] }),
    ])
  }

  const closePolicyModal = () => {
    setPolicyModalContext(null)
    setPolicyMode('create')
    setPolicyName('')
    setExistingPolicyId(null)
    setCaptureName('')
    setCapturePublisher('')
    setCaptureWingetId('')
  }

  const openPolicyModal = (context: ApplicationPolicyActionContext) => {
    setPolicyModalContext(context)
    setPolicyMode(context.libraryItemId ? 'existing' : 'create')
    setPolicyName(`${context.name} Standard`)
    setExistingPolicyId(null)
    setCaptureName(context.name)
    setCapturePublisher('')
    setCaptureWingetId(context.updateKey)
  }

  const savePolicyOwnershipM = useMutation({
    mutationFn: async () => {
      if (!tenantId || !policyModalContext) throw new Error('Application context is required')

      let softwareItemId = policyModalContext.libraryItemId
      let createdLibraryItemName: string | null = null
      if (!softwareItemId) {
        const resolvedName = captureName.trim() || policyModalContext.name
        const resolvedWingetId = captureWingetId.trim() || policyModalContext.updateKey
        if (!resolvedName) throw new Error('Library item name is required')
        if (!resolvedWingetId) throw new Error('WinGet package id is required')

        const createdLibraryItem = await api.createSoftwareLibraryItem({
          scope: 'local',
          tenantId,
          body: {
            name: resolvedName,
            publisher: capturePublisher.trim() || null,
            source_type: 'winget',
            winget_id: resolvedWingetId,
            active: true,
          },
        })
        softwareItemId = createdLibraryItem.item.id
        createdLibraryItemName = createdLibraryItem.item.name ?? resolvedName
      }

      if (!softwareItemId) throw new Error('Software Library item could not be resolved')

      if (policyMode === 'create') {
        const resolvedPolicyName = policyName.trim()
        if (!resolvedPolicyName) throw new Error('Policy name is required')
        if (
          (policiesQ.data?.items ?? []).some(
            (item) => String(item.name || '').trim().toLowerCase() === resolvedPolicyName.toLowerCase()
          )
        ) {
          throw new Error('A policy with that name already exists. Choose a different name.')
        }

        const createdPolicy = await api.upsertPolicy({
          name: resolvedPolicyName,
          description: `Created from update triage for ${policyModalContext.name}.`,
          schema_version: '1.0',
          is_active: true,
          document: {
            resources: [
              {
                type: 'software.library_item',
                id: softwareItemId,
                ensure: 'present',
              },
            ],
          },
        })
        return {
          policyId: String(createdPolicy.policy_id || '').trim() || null,
          policyName: resolvedPolicyName,
          createdLibraryItemName,
          addedToExistingPolicy: false,
          alreadyPresent: false,
        }
      }

      if (!existingPolicyId) throw new Error('Choose a policy to update')
      const existingPolicy = await api.getPolicy(existingPolicyId)
      const nextPolicy = buildPolicyDocumentWithSoftwareItem(existingPolicy.document, softwareItemId)
      if (nextPolicy.alreadyPresent) {
        return {
          policyId: existingPolicy.id ?? existingPolicyId,
          policyName: existingPolicy.name ?? 'Policy',
          createdLibraryItemName,
          addedToExistingPolicy: true,
          alreadyPresent: true,
        }
      }

      const updatedPolicy = await api.upsertPolicy({
        name: existingPolicy.name,
        description: existingPolicy.description ?? null,
        schema_version: existingPolicy.schema_version ?? '1.0',
        is_active: existingPolicy.is_active ?? true,
        document: nextPolicy.document,
      })
      return {
        policyId: String(updatedPolicy.policy_id || '').trim() || existingPolicyId,
        policyName: existingPolicy.name ?? 'Policy',
        createdLibraryItemName,
        addedToExistingPolicy: true,
        alreadyPresent: false,
      }
    },
    onSuccess: async (result) => {
      await Promise.all([
        invalidateUpdates(),
        queryClient.invalidateQueries({ queryKey: ['policies'] }),
        queryClient.invalidateQueries({ queryKey: ['policies', 'operations-panel', tenantId] }),
        queryClient.invalidateQueries({ queryKey: ['software-library-v2'] }),
      ])
      closePolicyModal()
      showNotification({
        title: result.alreadyPresent ? 'Policy already matched' : 'Policy ownership saved',
        message: result.alreadyPresent
          ? `${result.policyName} already includes this Software Library item.`
          : result.addedToExistingPolicy
            ? `${policyModalContext?.name || 'Application'} is now attached to ${result.policyName}.`
            : `${result.createdLibraryItemName ? `${result.createdLibraryItemName} was captured and ` : ''}${result.policyName} was created.`,
        color: 'green',
      })
    },
    onError: (err) => {
      showNotification({
        title: 'Unable to save policy ownership',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  const pruneM = useMutation({
    mutationFn: (dryRun: boolean) =>
      adminApi.pruneTenant(tenantId!, {
        keep_days: typeof keepDays === 'number' ? keepDays : 30,
        keep_runs_per_device: typeof keepRunsPerDevice === 'number' ? keepRunsPerDevice : 10,
        dry_run: dryRun,
      }),
    onSuccess: async (res, dryRun) => {
      setLastResult(res)
      const record: MaintenanceRunRecord = {
        id: `${Date.now()}`,
        executed_at: new Date().toISOString(),
        dry_run: dryRun,
        keep_days: typeof keepDays === 'number' ? keepDays : 30,
        keep_runs_per_device:
          typeof keepRunsPerDevice === 'number' ? keepRunsPerDevice : 10,
        result: res,
      }
      if (tenantId) {
        const next = [record, ...runs]
        setRuns(next)
        saveRuns(tenantId, next)
      }
      showNotification({
        title: dryRun ? 'Dry-run complete' : 'Prune complete',
        message: dryRun
          ? 'Review estimated deletions before running the real prune.'
          : 'Data prune finished.',
        color: dryRun ? 'blue' : 'green',
      })
    },
    onError: (err) => {
      showNotification({
        title: 'Prune failed',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  const createWindowM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error('Tenant is required')
      const now = new Date()
      const durationHours = typeof windowDurationHours === 'number' ? windowDurationHours : 2
      const ends = new Date(now.getTime() + Math.max(1, durationHours) * 3600 * 1000)
      return adminApi.createAutomationWindow(tenantId, {
        scope_type: windowScopeType,
        scope_id: windowScopeType === 'tenant' ? null : windowScopeId.trim() || null,
        mode: 'audit_window',
        starts_at: now.toISOString(),
        ends_at: ends.toISOString(),
        reason: windowReason.trim() || null,
        is_active: true,
      })
    },
    onSuccess: async () => {
      showNotification({
        title: 'Window created',
        message: 'Audit window is active.',
        color: 'green',
      })
      setWindowReason('')
      await refreshWindows()
    },
    onError: (err) => {
      showNotification({
        title: 'Failed to create window',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  const scanM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error('Tenant is required')
      return adminApi.queueUpdateScan(tenantId, {
        scope_type: manualScopeType,
        scope_id: manualScopeIdValue,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: rebootPolicy,
        reason: manualReason.trim() || null,
      })
    },
    onSuccess: async (res) => {
      await invalidateUpdates()
      showNotification({
        title: 'Update scan queued',
        message: `Queued scan for ${res.queued_count} device(s).`,
        color: 'green',
      })
    },
    onError: (err) => {
      showNotification({
        title: 'Failed to queue scan',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  const installM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error('Tenant is required')
      return adminApi.queueUpdateInstall(tenantId, {
        scope_type: manualScopeType,
        scope_id: manualScopeIdValue,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: rebootPolicy,
        reason: manualReason.trim() || null,
      })
    },
    onSuccess: async (res) => {
      await invalidateUpdates()
      showNotification({
        title: 'Update install queued',
        message: `Queued install for ${res.queued_count} device(s).`,
        color: 'green',
      })
    },
    onError: (err) => {
      showNotification({
        title: 'Failed to queue install',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  if (!tenantId) {
    return (
      <Alert title="No tenant selected" color="yellow">
        Pick a tenant in the header.
      </Alert>
    )
  }

  return (
    <Stack gap="lg">
      <Paper p="lg" withBorder className={workspaceClasses.heroCard}>
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="lg">
          <Stack gap={6} maw={640}>
            <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.14em' }}>
              Operations
            </Text>
            <Title order={3}>Immediate intervention for this tenant.</Title>
            <Text c="dimmed">
              Use this surface for live actions: queue scans or installs, create audit windows,
              and run data cleanup with explicit operator intent.
            </Text>
          </Stack>
          <Badge size="lg" color="olive" variant="light">
            Tenant scope: {tenantId.slice(0, 8)}
          </Badge>
        </Group>

        <SimpleGrid cols={{ base: 1, sm: 2, xl: 4 }} mt="lg">
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Pending updates
            </Text>
            <Text fw={800} size="xl">
              {summaryQ.data?.total_available ?? '—'}
            </Text>
            <Text size="sm" c="dimmed">
              Local update offers waiting on action.
            </Text>
          </Paper>
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Sources
            </Text>
            <Text fw={800} size="xl">
              {(summaryQ.data?.winget_available ?? 0)} / {summaryQ.data?.windows_update_available ?? 0}
            </Text>
            <Text size="sm" c="dimmed">
              winget / Windows Update offers.
            </Text>
          </Paper>
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Live windows
            </Text>
            <Text fw={800} size="xl">
              {windows.filter((row) => row.is_active).length}
            </Text>
            <Text size="sm" c="dimmed">
              Active audit windows suppress automation.
            </Text>
          </Paper>
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Reboot pressure
            </Text>
            <Text fw={800} size="xl">
              {summaryQ.data?.reboot_required_devices ?? '—'}
            </Text>
            <Text size="sm" c="dimmed">
              Devices currently asking for a reboot.
            </Text>
          </Paper>
        </SimpleGrid>
      </Paper>

      <Alert color="gray" variant="light">
        <Group justify="space-between" align="center" wrap="wrap" gap="sm">
          <div>
            <Text fw={600}>Recurring approvals and schedules live in Workflows.</Text>
            <Text size="sm" c="dimmed">
              Use Operations for live intervention and application triage. Use Workflows for
              durable automation defaults and recurring update behavior.
            </Text>
          </div>
          <Button component={Link} to="/ops/workflows" variant="light" color="gray">
            Open Workflows
          </Button>
        </Group>
      </Alert>

      <SimpleGrid cols={{ base: 1, xl: 2 }} spacing="lg">
        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Stack gap="md">
            <Group justify="space-between" align="flex-start" wrap="wrap">
              <div>
                <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                  Update actions
                </Text>
                <Title order={4}>Queue a live scan or install</Title>
                <Text c="dimmed" size="sm">
                  Scope it to the tenant, a group, or a single device. Per-device controls also
                  remain available on the device detail page.
                </Text>
              </div>
              <Button component={Link} to="/devices" variant="light" color="gray">
                Open device fleet
              </Button>
            </Group>

            <Group align="flex-end" wrap="wrap">
              <Select
                label="Scope"
                data={[
                  { value: 'tenant', label: 'Tenant' },
                  { value: 'device', label: 'Device' },
                  { value: 'group', label: 'Group' },
                ]}
                value={manualScopeType}
                onChange={(value) =>
                  setManualScopeType((value as UpdateScopeType | null) ?? 'tenant')
                }
                w={140}
              />
              <TextInput
                label="Scope ID"
                placeholder={manualScopeType === 'tenant' ? 'Not required' : 'UUID'}
                value={manualScopeId}
                onChange={(event) => setManualScopeId(event.currentTarget.value)}
                disabled={manualScopeType === 'tenant'}
                w={260}
              />
              <Select
                label="Reboot policy"
                data={[
                  { value: 'defer', label: 'Defer reboot' },
                  { value: 'allow', label: 'Allow reboot' },
                ]}
                value={rebootPolicy}
                onChange={(value) =>
                  setRebootPolicy((value as RebootPolicy | null) ?? 'defer')
                }
                w={180}
              />
            </Group>

            <Group align="center" wrap="wrap">
              <Checkbox
                label="winget"
                checked={useWinget}
                onChange={(event) => setUseWinget(event.currentTarget.checked)}
              />
              <Checkbox
                label="Windows Update"
                checked={useWindowsUpdate}
                onChange={(event) => setUseWindowsUpdate(event.currentTarget.checked)}
              />
              <Checkbox
                label="Security"
                checked={useSecurity}
                onChange={(event) => setUseSecurity(event.currentTarget.checked)}
              />
              <Checkbox
                label="Quality"
                checked={useQuality}
                onChange={(event) => setUseQuality(event.currentTarget.checked)}
              />
            </Group>

            <TextInput
              label="Reason"
              placeholder="Optional operator note"
              value={manualReason}
              onChange={(event) => setManualReason(event.currentTarget.value)}
            />

            {actionDisabled ? (
              <Alert color="yellow" title="Selection required">
                Choose at least one source and one Windows Update classification before queuing an
                action.
              </Alert>
            ) : null}

            <Group>
              <Button
                variant="light"
                onClick={() => scanM.mutate()}
                loading={scanM.isPending}
                disabled={actionDisabled}
              >
                Queue scan
              </Button>
              <Button
                color="orange"
                onClick={() => installM.mutate()}
                loading={installM.isPending}
                disabled={actionDisabled}
              >
                Queue install
              </Button>
            </Group>
          </Stack>
        </Paper>

        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Stack gap="md">
            <div>
              <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                Live windows
              </Text>
              <Title order={4}>Create an audit window</Title>
              <Text c="dimmed" size="sm">
                Pause automatic remediation during troubleshooting so operators can intervene
                without automation fighting the change.
              </Text>
            </div>

            <Group align="flex-end" wrap="wrap">
              <Select
                label="Scope"
                value={windowScopeType}
                onChange={(value) =>
                  setWindowScopeType((value as UpdateScopeType | null) ?? 'tenant')
                }
                data={[
                  { value: 'tenant', label: 'Tenant' },
                  { value: 'device', label: 'Device' },
                  { value: 'group', label: 'Group' },
                ]}
                w={160}
              />
              <TextInput
                label="Scope ID"
                value={windowScopeId}
                onChange={(event) => setWindowScopeId(event.currentTarget.value)}
                placeholder="Device/group UUID"
                disabled={windowScopeType === 'tenant'}
                w={220}
              />
              <NumberInput
                label="Duration (hours)"
                value={windowDurationHours}
                onChange={(value) => setWindowDurationHours(typeof value === 'number' ? value : '')}
                min={1}
                max={168}
                w={150}
              />
              <TextInput
                label="Reason"
                value={windowReason}
                onChange={(event) => setWindowReason(event.currentTarget.value)}
                placeholder="Troubleshooting ticket"
                w={260}
              />
              <Button onClick={() => createWindowM.mutate()} loading={createWindowM.isPending}>
                Create window
              </Button>
            </Group>

            <Divider />

            <Table.ScrollContainer minWidth={680} type="native">
              <Table withTableBorder striped highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Scope</Table.Th>
                    <Table.Th>Reason</Table.Th>
                    <Table.Th>Ends</Table.Th>
                    <Table.Th>Active</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {windows.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={4}>
                        <Text size="sm" c="dimmed">
                          No audit windows configured.
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : (
                    windows.map((row) => (
                      <Table.Tr key={row.id}>
                        <Table.Td>{shortScope(row.scope_type, row.scope_id)}</Table.Td>
                        <Table.Td>{row.reason || '—'}</Table.Td>
                        <Table.Td>{new Date(row.ends_at).toLocaleString()}</Table.Td>
                        <Table.Td>{row.is_active ? 'yes' : 'no'}</Table.Td>
                      </Table.Tr>
                    ))
                  )}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </Stack>
        </Paper>
      </SimpleGrid>

      <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
        <Stack gap="md">
          <div>
            <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
              Data lifecycle
            </Text>
            <Title order={4}>Prune historical run data</Title>
            <Text c="dimmed" size="sm">
              This is instance maintenance, not workflow configuration. Start with a dry run and
              inspect estimated deletions before confirming the real prune.
            </Text>
          </div>

          <Group align="flex-end" wrap="wrap">
            <NumberInput
              label="Keep days"
              value={keepDays}
              onChange={(value) => setKeepDays(typeof value === 'number' ? value : '')}
              min={1}
              w={160}
            />
            <NumberInput
              label="Keep runs per device"
              value={keepRunsPerDevice}
              onChange={(value) => setKeepRunsPerDevice(typeof value === 'number' ? value : '')}
              min={0}
              w={200}
            />
            <Button onClick={() => pruneM.mutate(true)} disabled={pruneM.isPending}>
              {pruneM.isPending ? 'Running...' : 'Run dry prune'}
            </Button>
            <Button
              color="red"
              variant="light"
              onClick={() => setConfirmOpen(true)}
              disabled={!lastResult?.dry_run || pruneM.isPending}
            >
              Run prune (delete)
            </Button>
          </Group>

          {pruneM.isError ? (
            <Alert title="Prune failed" color="red">
              {adminApi.formatAdminError(pruneM.error)}
            </Alert>
          ) : null}

          {estimatedDeletions ? (
            <Alert title="Estimated deletions (dry run)" color="blue">
              <Code block>{JSON.stringify(estimatedDeletions, null, 2)}</Code>
            </Alert>
          ) : null}

          <Table.ScrollContainer minWidth={680} type="native">
            <Table withTableBorder striped highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Time</Table.Th>
                  <Table.Th>Dry run</Table.Th>
                  <Table.Th>Keep days</Table.Th>
                  <Table.Th>Keep runs/device</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {runs.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={4}>
                      <Text size="sm" c="dimmed">
                        No prune runs recorded yet.
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ) : (
                  runs.map((run) => (
                    <Table.Tr key={run.id}>
                      <Table.Td>{new Date(run.executed_at).toLocaleString()}</Table.Td>
                      <Table.Td>{run.dry_run ? 'yes' : 'no'}</Table.Td>
                      <Table.Td>{run.keep_days}</Table.Td>
                      <Table.Td>{run.keep_runs_per_device}</Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Stack>
      </Paper>

      <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
        <Group justify="space-between" align="flex-end" mb="md">
          <div>
            <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
              Applications
            </Text>
            <Title order={4}>Applications needing attention</Title>
            <Text c="dimmed" size="sm">
              Group winget-backed updates by application so ownership and next action are readable
              before you inspect raw device rows. Windows Update patches stay in the raw offer
              table below.
            </Text>
          </div>
          <TextInput
            label="Filter applications"
            placeholder="Name, ownership, or next step"
            value={applicationSearch}
            onChange={(event) => {
              setApplicationSearch(event.currentTarget.value)
              setShowAllApplications(false)
            }}
            w={280}
          />
        </Group>

        <Group gap="xs" mb="sm">
          <Badge variant="light" color="gray">
            {applicationSummary.total} applications
          </Badge>
          <Badge variant="light" color="olive">
            {applicationSummary.managedByPolicy} managed
          </Badge>
          <Badge variant="light" color="teal">
            {applicationSummary.libraryManaged} library only
          </Badge>
          <Badge variant="light" color="gray">
            {applicationSummary.adHoc} ad hoc
          </Badge>
          {applicationSummary.mixed > 0 ? (
            <Badge variant="light" color="yellow">
              {applicationSummary.mixed} mixed
            </Badge>
          ) : null}
          {applicationSummary.stale > 0 ? (
            <Badge variant="light" color="orange">
              {applicationSummary.stale} stale
            </Badge>
          ) : null}
        </Group>

        {applicationCoverage ? (
          <Alert color={applicationCoverage.color} mb="sm" title={applicationCoverage.title}>
            {applicationCoverage.detail}
          </Alert>
        ) : null}

        {onboardingSuggestions.length > 0 ? (
          <Paper withBorder p="sm" mb="sm">
            <Group justify="space-between" align="flex-start" mb="xs" wrap="wrap">
              <div>
                <Text fw={700}>Onboarding suggestions</Text>
                <Text size="sm" c="dimmed">
                  Capture recurring software into Software Library and attach it to policy without
                  leaving Operations.
                </Text>
              </div>
              <Button component={Link} to="/library?tab=software" size="xs" variant="light" color="gray">
                Open Software Library
              </Button>
            </Group>

            <Table.ScrollContainer minWidth={680} type="native">
              <Table withTableBorder>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Application</Table.Th>
                    <Table.Th>Why now</Table.Th>
                    <Table.Th>Suggested path</Table.Th>
                    <Table.Th>Action</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {onboardingSuggestions.map((suggestion) => {
                    const row = applicationRowByKey.get(suggestion.key)
                    return (
                      <Table.Tr key={suggestion.key}>
                        <Table.Td>
                          <Stack gap={2}>
                            <Text size="sm" fw={600}>
                              {suggestion.name}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {suggestion.context}
                            </Text>
                          </Stack>
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm">{suggestion.reason}</Text>
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm">{suggestion.action}</Text>
                        </Table.Td>
                        <Table.Td>
                          {row ? (
                            <Button
                              size="xs"
                              variant="light"
                              color={row.ownership.state === 'library_managed' ? 'teal' : 'olive'}
                              onClick={() => openPolicyModal(buildPolicyActionContextFromRow(row))}
                            >
                              {suggestion.ctaLabel}
                            </Button>
                          ) : (
                            '—'
                          )}
                        </Table.Td>
                      </Table.Tr>
                    )
                  })}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </Paper>
        ) : null}

        {partialOfferWindow ? (
          <Alert color="yellow" mb="sm" title="Partial offer window">
            Loaded the first {offers.length} of {estimatedMatchingOffers} matching offer rows for
            this view. Narrow the filters if you need an exact grouped application count.
          </Alert>
        ) : null}

        <Table.ScrollContainer minWidth={680} type="native">
          <Table withTableBorder>
            <Table.Thead>
                <Table.Tr>
                  <Table.Th>Application</Table.Th>
                  <Table.Th>Devices</Table.Th>
                  <Table.Th>Ownership</Table.Th>
                  <Table.Th>Freshness</Table.Th>
                  <Table.Th>Version</Table.Th>
                  <Table.Th>Next step</Table.Th>
                  <Table.Th>Action</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {offerSourceFilter === 'windows_update' ? (
                  <Table.Tr>
                    <Table.Td colSpan={7}>
                      <Text size="sm" c="dimmed">
                        The applications view groups winget-backed software updates only. Switch the
                        source filter back to `All sources` or `winget` to review application
                      ownership.
                    </Text>
                  </Table.Td>
                  </Table.Tr>
                ) : visibleApplicationRows.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={7}>
                      <Text size="sm" c="dimmed">
                        No application rows match the current filters. Queue a scan to populate winget
                        offers, or broaden the filters.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : (
                visibleApplicationRows.map((row) => (
                  <Table.Tr key={row.key}>
                    <Table.Td>
                      <Stack gap={2}>
                        <Text size="sm" fw={600}>
                          {row.name}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {row.offerCount} offer row{row.offerCount === 1 ? '' : 's'} on {row.deviceLabel}
                        </Text>
                      </Stack>
                    </Table.Td>
                    <Table.Td>
                      <Stack gap={2}>
                        <Text size="sm">{row.deviceLabel}</Text>
                        <Text size="xs" c="dimmed">
                          {row.rebootRequiredCount > 0
                            ? `${row.rebootRequiredCount} require reboot`
                            : 'No reboot required'}
                        </Text>
                      </Stack>
                    </Table.Td>
                    <Table.Td>
                      <Stack gap={2}>
                        <Badge variant="light" color={row.ownership.tone}>
                          {row.ownership.label}
                        </Badge>
                        <Text size="xs" c="dimmed">
                          {row.ownership.detail}
                        </Text>
                        {row.libraryHref ? (
                          <Anchor size="xs" component={Link} to={row.libraryHref}>
                            Library item
                          </Anchor>
                        ) : null}
                      </Stack>
                    </Table.Td>
                    <Table.Td>
                      <Stack gap={2}>
                        <Badge variant="light" color={row.freshness.tone}>
                          {row.freshness.label}
                        </Badge>
                        <Text size="xs" c="dimmed">
                          {row.freshness.detail}
                        </Text>
                      </Stack>
                    </Table.Td>
                    <Table.Td>{row.versionLabel}</Table.Td>
                    <Table.Td>
                      <Stack gap={2}>
                        <Text size="sm" fw={600}>
                          {row.maintenanceLabel}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {row.maintenanceDetail}
                        </Text>
                      </Stack>
                    </Table.Td>
                    <Table.Td>
                      {row.ownership.state === 'managed_by_policy' ? (
                        <Text size="sm" c="dimmed">
                          Governed
                        </Text>
                      ) : (
                        <Button
                          size="xs"
                          variant="light"
                          color={row.ownership.state === 'library_managed' ? 'teal' : 'olive'}
                          onClick={() => openPolicyModal(buildPolicyActionContextFromRow(row))}
                        >
                          {managementButtonLabel(row.ownership.state)}
                        </Button>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))
              )}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>

        {hasApplicationOverflow ? (
          <Group justify="space-between" mt="sm">
            <Text size="sm" c="dimmed">
              Showing {visibleApplicationRows.length} of {filteredApplicationRows.length}{' '}
              applications based on the current loaded offers.
            </Text>
            <Button
              size="xs"
              variant="light"
              onClick={() => setShowAllApplications((current) => !current)}
            >
              {showAllApplications ? 'Show fewer' : `Show all ${filteredApplicationRows.length}`}
            </Button>
          </Group>
        ) : null}
      </Paper>

      <SimpleGrid cols={{ base: 1, xl: 2 }} spacing="lg">
        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Stack gap="md">
            <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
              <div>
                <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                  Raw evidence
                </Text>
                <Title order={4}>Detected update offers</Title>
                <Text c="dimmed" size="sm">
                  Keep this collapsed until you need device-level proof, Windows Update rows, or
                  the raw offers behind grouped application triage. Filter by hostname first.
                </Text>
              </div>
              <Group align="flex-end" wrap="wrap">
                <TextInput
                  label="Hostname"
                  placeholder="Hostname or device id"
                  value={offerFilterQuery}
                  onChange={(event) => setOfferFilterQuery(event.currentTarget.value)}
                  w={220}
                />
                <Select
                  label="Source"
                  value={offerSourceFilter}
                  onChange={(value) =>
                    setOfferSourceFilter((value as 'all' | UpdateSource | null) ?? 'all')
                  }
                  data={[
                    { value: 'all', label: 'All sources' },
                    { value: 'winget', label: 'winget' },
                    { value: 'windows_update', label: 'Windows Update' },
                  ]}
                  w={170}
                />
                <Button
                  variant="light"
                  color="gray"
                  onClick={() => setShowOfferInventory((current) => !current)}
                >
                  {showOfferInventory
                    ? 'Hide raw offers'
                    : `Show raw offers${filteredOffers.length > 0 ? ` (${filteredOffers.length})` : ''}`}
                </Button>
              </Group>
            </Group>

            <Group gap="xs">
              <Badge variant="light" color="gray">
                {filteredOffers.length === offers.length
                  ? `${filteredOffers.length} loaded rows`
                  : `${filteredOffers.length} of ${offers.length} rows`}
              </Badge>
              <Badge variant="light" color="blue">
                {filteredOffers.filter((row) => row.source === 'windows_update').length} Windows Update
              </Badge>
              <Badge variant="light" color="teal">
                {filteredOffers.filter((row) => row.ownership_state === 'library_managed').length} library-backed
              </Badge>
            </Group>

            {showOfferInventory ? (
              <ScrollArea h={420} type="auto">
                <Table.ScrollContainer minWidth={680} type="native">
                  <Table withTableBorder>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Device</Table.Th>
                        <Table.Th>Source</Table.Th>
                        <Table.Th>Title</Table.Th>
                        <Table.Th>Version</Table.Th>
                        <Table.Th>Ownership</Table.Th>
                        <Table.Th>Freshness</Table.Th>
                        <Table.Th>Action</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {filteredOffers.length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={7}>
                            <Text size="sm" c="dimmed">
                              {offers.length === 0
                                ? 'No detected updates yet. Queue a scan to populate this view.'
                                : 'No detected updates match the current hostname filter.'}
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : (
                        filteredOffers.map((row) => {
                          const ownership = mapOfferOwnership(row)
                          const freshness = mapOfferFreshness(row)
                          const libraryItem =
                            row.ownership_library_item_id &&
                            softwareLibraryById.has(row.ownership_library_item_id)
                              ? softwareLibraryById.get(row.ownership_library_item_id) ?? null
                              : null
                          const libraryHref = libraryItem ? buildSoftwareLibraryItemHref(libraryItem) : null
                          const primaryDeviceLabel = row.device_hostname || shortId(row.device_id)
                          const secondaryDeviceLabel = row.device_hostname ? shortId(row.device_id) : null
                          const showManageAction =
                            row.source === 'winget' && ownership.state !== 'managed_by_policy'
                          return (
                            <Table.Tr key={row.id}>
                              <Table.Td>
                                <Stack gap={2}>
                                  <Anchor component={Link} to={`/devices/${row.device_id}`} size="sm">
                                    {primaryDeviceLabel}
                                  </Anchor>
                                  {secondaryDeviceLabel ? (
                                    <Text size="xs" c="dimmed">
                                      {secondaryDeviceLabel}
                                    </Text>
                                  ) : null}
                                </Stack>
                              </Table.Td>
                              <Table.Td>{prettySource(row.source)}</Table.Td>
                              <Table.Td>{row.title}</Table.Td>
                              <Table.Td>{row.available_version || row.current_version || '—'}</Table.Td>
                              <Table.Td>
                                <Stack gap={2}>
                                  <Badge variant="light" color={ownership.tone}>
                                    {ownership.label}
                                  </Badge>
                                  <Text size="xs" c="dimmed">
                                    {ownership.detail}
                                  </Text>
                                  {libraryHref ? (
                                    <Anchor size="xs" component={Link} to={libraryHref}>
                                      Library item
                                    </Anchor>
                                  ) : null}
                                </Stack>
                              </Table.Td>
                              <Table.Td>
                                <Stack gap={2}>
                                  <Badge variant="light" color={freshness.tone}>
                                    {freshness.label}
                                  </Badge>
                                  <Text size="xs" c="dimmed">
                                    {freshness.detail}
                                  </Text>
                                </Stack>
                              </Table.Td>
                              <Table.Td>
                                {showManageAction ? (
                                  <Button
                                    size="xs"
                                    variant="light"
                                    color={ownership.state === 'library_managed' ? 'teal' : 'olive'}
                                    onClick={() => openPolicyModal(buildPolicyActionContextFromOffer(row))}
                                  >
                                    {managementButtonLabel(ownership.state)}
                                  </Button>
                                ) : (
                                  <Text size="sm" c="dimmed">
                                    {row.source === 'windows_update' ? 'OS patch' : 'Governed'}
                                  </Text>
                                )}
                              </Table.Td>
                            </Table.Tr>
                          )
                        })
                      )}
                    </Table.Tbody>
                  </Table>
                </Table.ScrollContainer>
              </ScrollArea>
            ) : (
              <Alert color="gray" variant="light">
                Expand raw offers when you need host-level evidence, Windows Update rows, or a
                one-off package ownership action. Use the hostname filter to narrow noisy fleets quickly.
              </Alert>
            )}
          </Stack>
        </Paper>

        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Stack gap="md">
            <Group justify="space-between" align="flex-end" wrap="wrap" mb="xs">
              <div>
                <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                  Activity
                </Text>
                <Title order={4}>Recent update commands</Title>
                <Text c="dimmed" size="sm">
                  Keep the command log bounded the same way as raw offers and filter down to the failures fast.
                </Text>
              </div>
              <Select
                label="Status"
                value={historyStatusFilter}
                onChange={(value) =>
                  setHistoryStatusFilter(
                    (value as 'all' | 'pending' | 'leased' | 'succeeded' | 'failed' | null) ??
                      'all'
                  )
                }
                data={[
                  { value: 'all', label: 'All statuses' },
                  { value: 'pending', label: 'Pending' },
                  { value: 'leased', label: 'Leased' },
                  { value: 'succeeded', label: 'Succeeded' },
                  { value: 'failed', label: 'Failed' },
                ]}
                w={170}
              />
            </Group>

            <Group gap="xs">
              <Badge variant="light" color="gray">
                {filteredHistory.length} shown
              </Badge>
              <Badge variant="light" color="red">
                {filteredHistory.filter((row) => row.status === 'failed').length} failed
              </Badge>
            </Group>

            <ScrollArea h={420} type="auto">
              <Table.ScrollContainer minWidth={680} type="native">
                <Table withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Device</Table.Th>
                      <Table.Th>Action</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Started</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {filteredHistory.length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={4}>
                          <Text size="sm" c="dimmed">
                            No update command history matches the current filter.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ) : (
                      filteredHistory.map((row) => (
                        <Table.Tr key={row.command_id}>
                          <Table.Td>
                            <Stack gap={2}>
                              <Text size="sm">{row.device_hostname || shortId(row.device_id)}</Text>
                              {row.device_hostname ? (
                                <Text size="xs" c="dimmed">
                                  {shortId(row.device_id)}
                                </Text>
                              ) : null}
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Text size="sm" tt="capitalize">
                              {row.action}
                            </Text>
                          </Table.Td>
                          <Table.Td>
                            <Badge color={historyBadgeColor(row.status)}>{row.status}</Badge>
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={2}>
                              <Text size="sm">{relativeTimeLabelFrom(row.created_at)}</Text>
                              <Text size="xs" c="dimmed">
                                {formatTimestampLabel(row.created_at)}
                              </Text>
                            </Stack>
                          </Table.Td>
                        </Table.Tr>
                      ))
                    )}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            </ScrollArea>
          </Stack>
        </Paper>
      </SimpleGrid>

      <Modal
        opened={Boolean(policyModalContext)}
        onClose={closePolicyModal}
        title={policyModalContext ? `Manage ${policyModalContext.name}` : 'Manage application'}
        centered
        size="lg"
      >
        {policyModalContext ? (
          <Stack gap="md">
            <Alert color="blue" variant="light">
              <Stack gap={4}>
                <Text fw={600}>{policyModalContext.name}</Text>
                <Text size="sm">
                  {policyModalContext.offerCount} loaded offer row
                  {policyModalContext.offerCount === 1 ? '' : 's'} on {policyModalContext.deviceLabel}.
                </Text>
              </Stack>
            </Alert>

            {modalHasMatchedLibraryItem ? (
              <Paper withBorder p="sm">
                <Stack gap={4}>
                  <Text size="xs" tt="uppercase" fw={700} c="dimmed">
                    Matched Software Library item
                  </Text>
                  <Text fw={600}>
                    {policyModalContext.libraryItemName || policyModalContext.name}
                  </Text>
                  <Text size="sm" c="dimmed">
                    This package already matches Software Library. Attach it to policy or create a
                    new standard now.
                  </Text>
                  {policyModalContext.libraryHref ? (
                    <Anchor component={Link} to={policyModalContext.libraryHref} size="sm">
                      Open library item
                    </Anchor>
                  ) : null}
                </Stack>
              </Paper>
            ) : (
              <Paper withBorder p="sm">
                <Stack gap="sm">
                  <div>
                    <Text size="xs" tt="uppercase" fw={700} c="dimmed">
                      Capture to Software Library
                    </Text>
                    <Text size="sm" c="dimmed">
                      Capture the package first, then attach it to policy in the same flow.
                    </Text>
                  </div>
                  <TextInput
                    label="Library item name"
                    value={captureName}
                    onChange={(event) => setCaptureName(event.currentTarget.value)}
                  />
                  <TextInput
                    label="Publisher"
                    placeholder="Optional publisher"
                    value={capturePublisher}
                    onChange={(event) => setCapturePublisher(event.currentTarget.value)}
                  />
                  <TextInput
                    label="WinGet package id"
                    value={captureWingetId}
                    onChange={(event) => setCaptureWingetId(event.currentTarget.value)}
                  />
                </Stack>
              </Paper>
            )}

            <Paper withBorder p="sm">
              <Stack gap="sm">
                <div>
                  <Text size="xs" tt="uppercase" fw={700} c="dimmed">
                    Policy ownership
                  </Text>
                  <Text size="sm" c="dimmed">
                    Create a new policy or append this library item to an existing policy.
                  </Text>
                </div>
                <Select
                  label="Policy action"
                  value={policyMode}
                  onChange={(value) => setPolicyMode((value as 'create' | 'existing' | null) ?? 'create')}
                  data={[
                    { value: 'create', label: 'Create new policy' },
                    { value: 'existing', label: 'Add to existing policy' },
                  ]}
                />

                {policyMode === 'create' ? (
                  <TextInput
                    label="Policy name"
                    value={policyName}
                    onChange={(event) => setPolicyName(event.currentTarget.value)}
                    placeholder="Mozilla Firefox Standard"
                  />
                ) : (
                  <>
                    <Select
                      label="Existing policy"
                      value={existingPolicyId}
                      onChange={setExistingPolicyId}
                      data={policyOptions}
                      placeholder={policyOptions.length === 0 ? 'No active policies available' : 'Choose a policy'}
                      searchable
                      nothingFoundMessage="No policies found"
                    />
                    {policyOptions.length === 0 ? (
                      <Alert color="yellow" variant="light">
                        No active policies are available yet. Switch to `Create new policy` to
                        continue.
                      </Alert>
                    ) : null}
                  </>
                )}
              </Stack>
            </Paper>

            <Group justify="flex-end">
              <Button variant="default" onClick={closePolicyModal}>
                Cancel
              </Button>
              <Button onClick={() => savePolicyOwnershipM.mutate()} loading={savePolicyOwnershipM.isPending}>
                Save ownership
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <ConfirmDangerModal
        opened={confirmOpen}
        title="Run prune now?"
        description="This will delete historical run data using the current retention settings."
        confirmValue="RUN PRUNE"
        confirmLabel="Type RUN PRUNE to confirm"
        confirmButtonLabel="Run prune"
        onClose={() => setConfirmOpen(false)}
        onConfirm={async () => {
          setConfirmOpen(false)
          await pruneM.mutateAsync(false)
        }}
      />
    </Stack>
  )
}
