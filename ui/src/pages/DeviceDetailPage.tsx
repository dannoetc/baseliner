import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { notifications } from '@mantine/notifications'
import {
  ActionIcon,
  Anchor,
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  Loader,
  Menu,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
} from '@mantine/core'

import { api } from '../lib/api'
import {
  cancelDeviceCommand,
  DeviceUpdateOfferRecord,
  enqueueDeviceCommand,
  getDeviceCommand,
  listUpdateOffers,
  listDeviceCommands,
  queueUpdateInstall,
  queueUpdateScan,
  retryDeviceCommand,
} from '../lib/adminApi'
import { loadSession } from '../lib/auth'
import PreflightReportViewer from '../components/library/PreflightReportViewer'
import RunLibraryScriptModal from '../components/library/RunLibraryScriptModal'
import StatusSignal, { StatusCount } from '../components/status/StatusSignal'
import { healthSignalMeta, runSignalMeta } from '../lib/statusSignals'
import CommandExecutionModal from './logs/CommandExecutionModal'
import RunDetailDrawer from './RunDetailDrawer'
import classes from './DeviceDetailPage.module.css'
import workspaceClasses from '../styles/workspaceChrome.module.css'
import type { SoftwareLibraryListItem } from '../lib/api'

type DeviceAssignment = {
  assignment_id: string
  policy_name: string
  mode: string
  priority: number
  is_active: boolean
}

type DeviceLastRunItem = {
  policy_name?: string
  policy?: { name?: string }
  status?: string
  result?: string
  outcome?: string
}

type PolicyResultsSource = {
  runStatus: string | null
  items: DeviceLastRunItem[]
}

type UpdateOfferFreshnessState = 'fresh' | 'aging' | 'stale' | 'unknown'
type UpdateOfferOwnershipState =
  | 'managed_by_policy'
  | 'library_managed'
  | 'ad_hoc'
  | 'windows_update'
  | 'pending_context'
  | 'context_unavailable'
type UpdateOwnershipContextState = 'ready' | 'loading' | 'unavailable'

type UpdateOfferFreshnessMeta = {
  state: UpdateOfferFreshnessState
  label: string
  tone: 'olive' | 'yellow' | 'orange' | 'gray'
  detail: string
}

type UpdateOfferOwnershipMeta = {
  state: UpdateOfferOwnershipState
  label: string
  tone: 'olive' | 'teal' | 'gray' | 'blue' | 'yellow'
  detail: string
}

type InstalledSoftwareItem = {
  name?: string
  version?: string
  publisher?: string
  install_date?: string
}

type SoftwareInventoryLookupItem = {
  id: string
  name: string
  winget_id?: string | null
  libraryHref?: string | null
  policyHref?: string | null
}

type SoftwareInventoryLookup = {
  byName: Map<string, SoftwareInventoryLookupItem>
  policyManagedWingetIds: Set<string>
}

type EffectivePolicyResourceLink = {
  policyId: string
  policyName?: string | null
  resourceId?: string | null
}

type EffectivePolicyResourceLookup = {
  byWingetId: Map<string, EffectivePolicyResourceLink>
  fallback: EffectivePolicyResourceLink | null
}

type OwnershipDrilldownLinks = {
  libraryHref?: string | null
  policyHref?: string | null
}

type ApplicationWorkflowRow = {
  key: string
  name: string
  installedVersion: string | null
  availableVersion: string | null
  publisher: string | null
  installDate: string | null
  ownership: UpdateOfferOwnershipMeta
  links: OwnershipDrilldownLinks
  maintenanceLabel: string
  maintenanceDetail: string
  hasInventory: boolean
  hasUpdateOffer: boolean
}

type SoftwareLibraryLookup = {
  byWingetId: Map<string, SoftwareLibraryListItem>
  byName: Map<string, SoftwareLibraryListItem>
}

type EnrichedUpdateOffer = {
  offer: DeviceUpdateOfferRecord
  freshness: UpdateOfferFreshnessMeta
  ownership: UpdateOfferOwnershipMeta
  links: OwnershipDrilldownLinks
}

const APPLICATION_WORKFLOW_ROW_LIMIT = 12

type CommandRecord = {
  id: string
  type: string
  status: string
  payload?: Record<string, unknown>
  created_at?: string
  leased_at?: string
  completed_at?: string
  last_progress_message?: string | null
  progress_state?: string | null
  output?: unknown
  error?: string | null
}

type TimelineEvent =
  | {
      id: string
      at: string
      source: 'run'
      status: string
      kind: string
      summary: string
      durationLabel: string
      raw: any
    }
  | {
      id: string
      at: string
      source: 'command'
      status: string
      kind: string
      summary: string
      durationLabel: string
      raw: CommandRecord
    }

type DetailTab = 'overview' | 'updates' | 'inventory' | 'policies' | 'history' | 'raw'
type DetailQueryState = {
  tab: DetailTab
  historyFilter: 'all' | 'runs' | 'commands'
  runId: string | null
  commandId: string | null
}

const VALID_DETAIL_TABS = new Set<DetailTab>(['overview', 'updates', 'inventory', 'policies', 'history', 'raw'])

export function parseDeviceDetailQueryState(params: URLSearchParams): DetailQueryState {
  const tabRaw = (params.get('tab') ?? 'overview') as DetailTab
  const tab = VALID_DETAIL_TABS.has(tabRaw) ? tabRaw : 'overview'
  const historyRaw = params.get('historyFilter')
  const historyFilter =
    historyRaw === 'runs' || historyRaw === 'commands' ? historyRaw : 'all'
  const runRaw = (params.get('runId') ?? '').trim()
  const commandRaw = (params.get('commandId') ?? '').trim()
  return {
    tab,
    historyFilter,
    runId: runRaw || null,
    commandId: commandRaw || null,
  }
}

export function buildDeviceDetailQueryStateParams(state: DetailQueryState): URLSearchParams {
  const params = new URLSearchParams()
  if (state.tab !== 'overview') params.set('tab', state.tab)
  if (state.historyFilter !== 'all') params.set('historyFilter', state.historyFilter)
  if (state.runId) params.set('runId', state.runId)
  if (state.commandId) params.set('commandId', state.commandId)
  return params
}

export function parseCommandOutput(
  value: unknown
): { parsed: Record<string, unknown> | null; rawJson: string } {
  if (value == null) return { parsed: null, rawJson: '' }
  if (typeof value === 'object' && !Array.isArray(value)) {
    return { parsed: value as Record<string, unknown>, rawJson: JSON.stringify(value) }
  }
  if (typeof value !== 'string') return { parsed: null, rawJson: String(value) }
  const trimmed = value.trim()
  if (!trimmed) return { parsed: null, rawJson: '' }

  try {
    const first = JSON.parse(trimmed)
    if (typeof first === 'string') {
      try {
        const second = JSON.parse(first)
        if (second && typeof second === 'object' && !Array.isArray(second)) {
          return { parsed: second as Record<string, unknown>, rawJson: first }
        }
      } catch {
        return { parsed: null, rawJson: first }
      }
      return { parsed: null, rawJson: first }
    }
    if (first && typeof first === 'object' && !Array.isArray(first)) {
      return { parsed: first as Record<string, unknown>, rawJson: trimmed }
    }
    return { parsed: null, rawJson: trimmed }
  } catch {
    return { parsed: null, rawJson: trimmed }
  }
}

function trimCommandEvidenceLine(value: string, maxLength: number = 220): string {
  const normalized = value.replace(/\s+/g, ' ').trim()
  if (!normalized) return ''
  if (normalized.length <= maxLength) return normalized
  return `${normalized.slice(0, maxLength - 1).trimEnd()}…`
}

export function extractCommandFailureTail(command: CommandRecord, maxLines: number = 3): string[] {
  const { parsed, rawJson } = parseCommandOutput(command.output)
  const parsedStderr = typeof parsed?.stderr === 'string' ? parsed.stderr : ''
  const parsedError = typeof parsed?.error === 'string' ? parsed.error : ''
  const parsedStdout = typeof parsed?.stdout === 'string' ? parsed.stdout : ''
  const commandError = typeof command.error === 'string' ? command.error : ''

  const primaryEvidence =
    parsedStderr.trim() ||
    parsedError.trim() ||
    commandError.trim() ||
    parsedStdout.trim() ||
    (!parsed ? rawJson.trim() : '')

  if (!primaryEvidence) return []

  const lines = primaryEvidence
    .split(/\r?\n/g)
    .map((line) => trimCommandEvidenceLine(line))
    .filter(Boolean)

  if (!lines.length) return []
  return lines.slice(-Math.max(1, maxLines))
}

function coerceStringArray(value: unknown): string[] {
  if (Array.isArray(value)) return value.map(String)
  if (typeof value === 'string') {
    return value
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
  }
  if (value && typeof value === 'object') return Object.keys(value as Record<string, unknown>)
  return []
}

function asArray<T = any>(value: unknown): T[] {
  if (Array.isArray(value)) return value as T[]
  return []
}

function normalizeStatus(raw?: string) {
  const s = String(raw ?? '').toLowerCase()
  if (['ok', 'pass', 'passed', 'success', 'succeeded'].includes(s)) return 'PASSED'
  if (['warn', 'warning'].includes(s)) return 'WARNING'
  if (['fail', 'failed', 'error'].includes(s)) return 'FAILED'
  return 'UNKNOWN'
}

function policyStatusColor(status: string) {
  if (status === 'PASSED') return 'olive'
  if (status === 'WARNING') return 'yellow'
  if (status === 'FAILED') return 'red'
  return 'gray'
}

function responseStatusColor(status?: string | null) {
  const value = String(status || '').toLowerCase()
  if (value === 'critical') return 'red'
  if (value === 'warning') return 'yellow'
  if (value === 'info') return 'blue'
  if (value === 'resolved') return 'olive'
  if (value === 'acknowledged') return 'yellow'
  if (value === 'silenced' || value === 'suppressed') return 'blue'
  if (value === 'in_progress' || value === 'running') return 'orange'
  if (value === 'open' || value === 'new') return 'red'
  return 'gray'
}

function durationLabel(start?: string | null, end?: string | null, durationMs?: number | null): string {
  if (typeof durationMs === 'number') {
    if (durationMs < 1000) return `${durationMs} ms`
    return `${(durationMs / 1000).toFixed(2)} s`
  }
  if (!start || !end) return '—'
  const s = new Date(start).getTime()
  const e = new Date(end).getTime()
  if (Number.isNaN(s) || Number.isNaN(e) || e < s) return '—'
  const diff = e - s
  if (diff < 1000) return `${diff} ms`
  return `${(diff / 1000).toFixed(2)} s`
}

function relativeTimeLabel(value?: string | null): string {
  return relativeTimeLabelFrom(value)
}

function relativeTimeLabelFrom(value?: string | null, nowMs: number = Date.now()): string {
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

function normalizeLookupValue(value?: string | null): string {
  return String(value ?? '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
}

function formatTimestampLabel(value?: string | null): string {
  if (!value) return 'Unknown'
  const ts = new Date(value).getTime()
  if (Number.isNaN(ts)) return 'Unknown'
  return new Date(ts).toLocaleString()
}

export function classifyUpdateOfferFreshness(
  detectedAt?: string | null,
  nowMs: number = Date.now()
): UpdateOfferFreshnessMeta {
  if (!detectedAt) {
    return {
      state: 'unknown',
      label: 'Unknown',
      tone: 'gray',
      detail: 'Detection time was not reported for this cached offer.',
    }
  }

  const ts = new Date(detectedAt).getTime()
  if (Number.isNaN(ts)) {
    return {
      state: 'unknown',
      label: 'Unknown',
      tone: 'gray',
      detail: 'Detection time could not be parsed for this cached offer.',
    }
  }

  const ageHours = Math.max(0, (nowMs - ts) / (1000 * 60 * 60))
  const relativeLabel = relativeTimeLabelFrom(detectedAt, nowMs)
  const absoluteLabel = formatTimestampLabel(detectedAt)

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

export function extractPolicyManagedWingetPackageIds(document: unknown): Set<string> {
  const packageIds = new Set<string>()
  if (!document || typeof document !== 'object') return packageIds
  const resources = Array.isArray((document as { resources?: unknown }).resources)
    ? ((document as { resources: unknown[] }).resources ?? [])
    : []

  for (const resource of resources) {
    if (!resource || typeof resource !== 'object') continue
    const record = resource as Record<string, unknown>
    const type = normalizeLookupValue(String(record.type ?? ''))
    if (type !== 'winget.package') continue
    for (const key of ['package_id', 'packageId', 'winget_id', 'wingetId', 'package']) {
      const value = normalizeLookupValue(
        typeof record[key] === 'string' ? (record[key] as string) : null
      )
      if (value) {
        packageIds.add(value)
        break
      }
    }
  }

  return packageIds
}

export function buildSoftwareLibraryLookup(items: SoftwareLibraryListItem[]): SoftwareLibraryLookup {
  const byWingetId = new Map<string, SoftwareLibraryListItem>()
  const byName = new Map<string, SoftwareLibraryListItem>()

  for (const item of items) {
    const hasWingetIdentity = Boolean(
      normalizeLookupValue(item.winget_id) ||
        normalizeLookupValue(item.source_type) === 'winget'
    )
    if (!hasWingetIdentity) continue

    const wingetId = normalizeLookupValue(item.winget_id)
    if (wingetId) byWingetId.set(wingetId, item)

    const name = normalizeLookupValue(item.name)
    if (name) byName.set(name, item)
  }

  return { byWingetId, byName }
}

export function buildSoftwareLibraryItemHref(item: Pick<SoftwareLibraryListItem, 'id' | 'scope'>): string {
  const params = new URLSearchParams()
  params.set('tab', 'software')
  params.set('softwareId', item.id)
  params.set('softwareScope', item.scope === 'global' ? 'global' : 'local')
  return `/library?${params.toString()}`
}

export function buildPolicyResourceHref(link: EffectivePolicyResourceLink | null): string | null {
  if (!link?.policyId) return null
  const params = new URLSearchParams()
  if (link.resourceId) params.set('resourceId', link.resourceId)
  const query = params.toString()
  return query ? `/policies/${link.policyId}?${query}` : `/policies/${link.policyId}`
}

export function buildEffectivePolicyResourceLookup(effectivePolicy: unknown): EffectivePolicyResourceLookup {
  const byWingetId = new Map<string, EffectivePolicyResourceLink>()
  if (!effectivePolicy || typeof effectivePolicy !== 'object') {
    return { byWingetId, fallback: null }
  }

  const record = effectivePolicy as Record<string, unknown>
  const compile = record.compile
  const compileResources = Array.isArray((compile as { resources?: unknown })?.resources)
    ? (((compile as { resources?: unknown[] }).resources) ?? [])
    : []
  const sources = Array.isArray((record as { sources?: unknown }).sources)
    ? (((record as { sources?: unknown[] }).sources) ?? [])
    : []

  const fallbackSource =
    sources
      .map((source) => {
        if (!source || typeof source !== 'object') return null
        const entry = source as Record<string, unknown>
        const policyId = typeof entry.policy_id === 'string' ? entry.policy_id.trim() : ''
        if (!policyId) return null
        return {
          policyId,
          policyName: typeof entry.policy_name === 'string' ? entry.policy_name : null,
          resourceId: null,
        } satisfies EffectivePolicyResourceLink
      })
      .find(Boolean) ?? null

  for (const compileResource of compileResources) {
    if (!compileResource || typeof compileResource !== 'object') continue
    const entry = compileResource as Record<string, unknown>
    const key = entry.key
    const source = entry.source
    const effectiveResource = entry.effective_resource

    if (!key || typeof key !== 'object' || !source || typeof source !== 'object') continue
    const keyRecord = key as Record<string, unknown>
    if (normalizeLookupValue(String(keyRecord.type ?? '')) !== 'winget.package') continue

    const wingetId = normalizeLookupValue(String(keyRecord.id ?? ''))
    if (!wingetId) continue

    const sourceRecord = source as Record<string, unknown>
    const policyId = typeof sourceRecord.policy_id === 'string' ? sourceRecord.policy_id.trim() : ''
    if (!policyId) continue

    let resourceId: string | null = null
    if (effectiveResource && typeof effectiveResource === 'object') {
      const effectiveRecord = effectiveResource as Record<string, unknown>
      if (typeof effectiveRecord.resource_id === 'string' && effectiveRecord.resource_id.trim()) {
        resourceId = effectiveRecord.resource_id.trim()
      }
    }

    byWingetId.set(wingetId, {
      policyId,
      policyName: typeof sourceRecord.policy_name === 'string' ? sourceRecord.policy_name : null,
      resourceId,
    })
  }

  return { byWingetId, fallback: fallbackSource }
}

function resolvePolicyResourceLink(
  wingetId: string | null | undefined,
  lookup: EffectivePolicyResourceLookup
): EffectivePolicyResourceLink | null {
  const normalized = normalizeLookupValue(wingetId)
  if (normalized && lookup.byWingetId.has(normalized)) {
    return lookup.byWingetId.get(normalized) ?? null
  }
  return lookup.fallback
}

function resolveOfferLibraryItem(
  offer: DeviceUpdateOfferRecord,
  byId: Map<string, SoftwareLibraryListItem>,
  lookup: SoftwareLibraryLookup
): SoftwareLibraryListItem | null {
  if (offer.ownership_library_item_id && byId.has(offer.ownership_library_item_id)) {
    return byId.get(offer.ownership_library_item_id) ?? null
  }
  const lookupKeys = [normalizeLookupValue(offer.update_key), normalizeLookupValue(offer.title)].filter(Boolean)
  return (
    lookupKeys
      .map((key) => lookup.byWingetId.get(key) ?? lookup.byName.get(key) ?? null)
      .find(Boolean) ?? null
  )
}

export function resolveOfferOwnershipLinks(
  offer: DeviceUpdateOfferRecord,
  ownership: UpdateOfferOwnershipMeta,
  byId: Map<string, SoftwareLibraryListItem>,
  lookup: SoftwareLibraryLookup,
  policyLookup: EffectivePolicyResourceLookup
): OwnershipDrilldownLinks {
  if (ownership.state !== 'managed_by_policy' && ownership.state !== 'library_managed') {
    return {}
  }

  const libraryItem = resolveOfferLibraryItem(offer, byId, lookup)
  const libraryHref = libraryItem ? buildSoftwareLibraryItemHref(libraryItem) : null

  if (ownership.state !== 'managed_by_policy') {
    return { libraryHref }
  }

  const policyLink = resolvePolicyResourceLink(
    libraryItem?.winget_id ?? offer.update_key ?? offer.title,
    policyLookup
  )
  return {
    libraryHref,
    policyHref: buildPolicyResourceHref(policyLink),
  }
}

function resolveInstalledApplicationOwnership(
  item: InstalledSoftwareItem,
  lookup: SoftwareInventoryLookup | undefined,
  contextState: UpdateOwnershipContextState,
  policyLookup: EffectivePolicyResourceLookup
): { ownership: UpdateOfferOwnershipMeta; links: OwnershipDrilldownLinks } {
  const normalizedName = normalizeLookupValue(item.name)
  const libraryItem = normalizedName && lookup ? lookup.byName.get(normalizedName) ?? null : null

  if (libraryItem) {
    const policyLink = resolvePolicyResourceLink(libraryItem.winget_id, policyLookup)
    if (
      libraryItem.winget_id &&
      lookup?.policyManagedWingetIds.has(normalizeLookupValue(libraryItem.winget_id))
    ) {
      return {
        ownership: {
          state: 'managed_by_policy',
          label: 'Managed by policy',
          tone: 'olive',
          detail: `${libraryItem.name} is already declared in the effective policy.`,
        },
        links: {
          libraryHref: libraryItem.libraryHref,
          policyHref: buildPolicyResourceHref(policyLink),
        },
      }
    }

    return {
      ownership: {
        state: 'library_managed',
        label: 'Library managed',
        tone: 'teal',
        detail: `${libraryItem.name} exists in the Software Library, but is not assigned to this device policy.`,
      },
      links: {
        libraryHref: libraryItem.libraryHref,
      },
    }
  }

  if (contextState === 'loading') {
    return {
      ownership: {
        state: 'pending_context',
        label: 'Resolving context',
        tone: 'blue',
        detail: 'Software Library ownership is still loading for this application.',
      },
      links: {},
    }
  }

  if (contextState === 'unavailable') {
    return {
      ownership: {
        state: 'context_unavailable',
        label: 'Context unavailable',
        tone: 'yellow',
        detail: 'Software Library ownership could not be loaded, so this application cannot be confirmed as library-managed or ad hoc.',
      },
      links: {},
    }
  }

  return {
    ownership: {
      state: 'ad_hoc',
      label: 'Ad hoc',
      tone: 'gray',
      detail: 'This application is visible on the device, but Baseliner is not managing it yet.',
    },
    links: {},
  }
}

function applicationMaintenanceCopy(
  ownership: UpdateOfferOwnershipMeta,
  hasUpdateOffer: boolean
): { label: string; detail: string } {
  if (ownership.state === 'managed_by_policy') {
    return hasUpdateOffer
      ? {
          label: 'Policy-managed',
          detail: 'Baseliner owns the application and a device-local update is currently available.',
        }
      : {
          label: 'Policy-managed',
          detail: 'Baseliner owns the application through policy.',
        }
  }

  if (ownership.state === 'library_managed') {
    return hasUpdateOffer
      ? {
          label: 'Library only',
          detail: 'The application exists in Software Library, but this device is still relying on ad hoc patching.',
        }
      : {
          label: 'Library only',
          detail: 'The application exists in Software Library, but is not assigned to this device policy.',
        }
  }

  if (ownership.state === 'pending_context' || ownership.state === 'context_unavailable') {
    return {
      label: ownership.label,
      detail: ownership.detail,
    }
  }

  return hasUpdateOffer
    ? {
        label: 'Ad hoc patching',
        detail: 'The application shows up in device-local update offers, but Baseliner is not managing it as policy-backed software.',
      }
    : {
        label: 'Observed only',
        detail: 'The application is installed, but there is no matching managed ownership or cached update offer yet.',
      }
}

export function buildApplicationWorkflowRows(args: {
  inventoryItems: InstalledSoftwareItem[]
  offers: EnrichedUpdateOffer[]
  inventoryLookup: SoftwareInventoryLookup | undefined
  inventoryContextState: UpdateOwnershipContextState
  softwareLibraryLookup: SoftwareLibraryLookup
  policyLookup: EffectivePolicyResourceLookup
}): ApplicationWorkflowRow[] {
  const rows = new Map<string, ApplicationWorkflowRow>()

  for (const item of args.inventoryItems) {
    const name = String(item.name ?? '').trim()
    if (!name) continue
    const { ownership, links } = resolveInstalledApplicationOwnership(
      item,
      args.inventoryLookup,
      args.inventoryContextState,
      args.policyLookup
    )
    const maintenance = applicationMaintenanceCopy(ownership, false)
    const key =
      links.libraryHref ||
      `app:${normalizeLookupValue(name)}`
    rows.set(key, {
      key,
      name,
      installedVersion: item.version?.trim() || null,
      availableVersion: null,
      publisher: item.publisher?.trim() || null,
      installDate: item.install_date?.trim() || null,
      ownership,
      links,
      maintenanceLabel: maintenance.label,
      maintenanceDetail: maintenance.detail,
      hasInventory: true,
      hasUpdateOffer: false,
    })
  }

  for (const entry of args.offers) {
    const { offer, ownership, links } = entry
    if (offer.source !== 'winget') continue

    const name = String(offer.title ?? '').trim() || String(offer.update_key ?? '').trim()
    if (!name) continue

    const key =
      links.libraryHref ||
      `app:${normalizeLookupValue(offer.update_key || offer.title)}`
    const existing = rows.get(key)
    const maintenance = applicationMaintenanceCopy(ownership, true)

    rows.set(key, {
      key,
      name: existing?.name ?? name,
      installedVersion: existing?.installedVersion ?? offer.current_version ?? null,
      availableVersion: offer.available_version ?? null,
      publisher: existing?.publisher ?? null,
      installDate: existing?.installDate ?? null,
      ownership,
      links: {
        libraryHref: links.libraryHref ?? existing?.links.libraryHref ?? null,
        policyHref: links.policyHref ?? existing?.links.policyHref ?? null,
      },
      maintenanceLabel: maintenance.label,
      maintenanceDetail: maintenance.detail,
      hasInventory: existing?.hasInventory ?? false,
      hasUpdateOffer: true,
    })
  }

  return Array.from(rows.values()).sort((left, right) => {
    if (left.hasUpdateOffer !== right.hasUpdateOffer) return left.hasUpdateOffer ? -1 : 1
    const leftManaged = left.ownership.state === 'managed_by_policy' ? 0 : left.ownership.state === 'library_managed' ? 1 : 2
    const rightManaged = right.ownership.state === 'managed_by_policy' ? 0 : right.ownership.state === 'library_managed' ? 1 : 2
    if (leftManaged !== rightManaged) return leftManaged - rightManaged
    return left.name.localeCompare(right.name)
  })
}

export function hasApplicationWorkflowOverflow(
  rows: ApplicationWorkflowRow[],
  searchQuery: string,
  limit: number = APPLICATION_WORKFLOW_ROW_LIMIT
): boolean {
  return searchQuery.trim().length === 0 && rows.length > limit
}

export function limitApplicationWorkflowRows(
  rows: ApplicationWorkflowRow[],
  searchQuery: string,
  showAll: boolean,
  limit: number = APPLICATION_WORKFLOW_ROW_LIMIT
): ApplicationWorkflowRow[] {
  if (showAll || searchQuery.trim().length > 0 || rows.length <= limit) return rows
  return rows.slice(0, limit)
}

function softwareLibraryScopeLabel(item: SoftwareLibraryListItem): string {
  if (item.scope === 'global') return 'global Software Library'
  if (item.scope === 'local' || item.scope === 'tenant') return 'tenant Software Library'
  return 'Software Library'
}

export function mapServerFreshnessToMeta(offer: DeviceUpdateOfferRecord): UpdateOfferFreshnessMeta | null {
  if (!offer.freshness_state) return null
  if (offer.freshness_age_hours == null) return null
  const relativeLabel = relativeTimeLabelFrom(offer.detected_at)
  const absoluteLabel = formatTimestampLabel(offer.detected_at)
  if (offer.freshness_state === 'fresh') {
    return { state: 'fresh', label: 'Fresh', tone: 'olive', detail: `Detected ${relativeLabel} (${absoluteLabel}).` }
  }
  if (offer.freshness_state === 'aging') {
    return { state: 'aging', label: 'Aging', tone: 'yellow', detail: `Detected ${relativeLabel}. Run another scan if you need same-day confidence.` }
  }
  if (offer.freshness_state === 'stale') {
    return { state: 'stale', label: 'Stale', tone: 'orange', detail: `Detected ${relativeLabel}. Cached data is older than 3 days.` }
  }
  return null
}

function mapServerOwnershipToMeta(offer: DeviceUpdateOfferRecord): UpdateOfferOwnershipMeta | null {
  if (!offer.ownership_state) return null
  if (offer.ownership_state === 'windows_update') {
    return { state: 'windows_update', label: 'Windows Update', tone: 'blue', detail: 'Handled as an operating system update, not a Software Library application.' }
  }
  if (offer.ownership_state === 'managed_by_policy') {
    return {
      state: 'managed_by_policy',
      label: 'Managed by policy',
      tone: 'olive',
      detail: offer.ownership_library_item_name
        ? `${offer.ownership_library_item_name} is already declared in the effective policy.`
        : 'This application is already declared in the effective policy.',
    }
  }
  if (offer.ownership_state === 'library_managed') {
    return {
      state: 'library_managed',
      label: 'Library managed',
      tone: 'teal',
      detail: offer.ownership_library_item_name
        ? `${offer.ownership_library_item_name} exists in the Software Library, but is not assigned to this device policy.`
        : 'Exists in the Software Library, but is not assigned to this device policy.',
    }
  }
  if (offer.ownership_state === 'ad_hoc') {
    return { state: 'ad_hoc', label: 'Ad hoc', tone: 'gray', detail: 'Detected as a raw update offer. Baseliner is not managing this application yet.' }
  }
  return null
}

export function resolveUpdateOfferOwnership(
  offer: DeviceUpdateOfferRecord,
  policyManagedWingetIds: Set<string>,
  libraryLookup: SoftwareLibraryLookup,
  contextState: UpdateOwnershipContextState = 'ready'
): UpdateOfferOwnershipMeta {
  if (offer.source !== 'winget') {
    return {
      state: 'windows_update',
      label: 'Windows Update',
      tone: 'blue',
      detail: 'Handled as an operating system update, not a Software Library application.',
    }
  }

  const lookupKeys = [normalizeLookupValue(offer.update_key), normalizeLookupValue(offer.title)].filter(
    Boolean
  )
  const libraryItem =
    lookupKeys
      .map(
        (key) =>
          libraryLookup.byWingetId.get(key) ??
          libraryLookup.byName.get(key) ??
          null
      )
      .find(Boolean) ?? null

  if (lookupKeys.some((key) => policyManagedWingetIds.has(key))) {
    return {
      state: 'managed_by_policy',
      label: 'Managed by policy',
      tone: 'olive',
      detail: libraryItem
        ? `${libraryItem.name} is already declared in the effective policy.`
        : 'This application is already declared in the effective policy.',
    }
  }

  if (contextState === 'loading') {
    return {
      state: 'pending_context',
      label: 'Resolving context',
      tone: 'blue',
      detail: 'Software Library ownership is still loading for this offer.',
    }
  }

  if (contextState === 'unavailable') {
    return {
      state: 'context_unavailable',
      label: 'Context unavailable',
      tone: 'yellow',
      detail: 'Software Library ownership could not be loaded, so this offer cannot be confirmed as library-managed or ad hoc.',
    }
  }

  if (libraryItem) {
    return {
      state: 'library_managed',
      label: 'Library managed',
      tone: 'teal',
      detail: `${libraryItem.name} exists in the ${softwareLibraryScopeLabel(libraryItem)}, but it is not assigned to this device policy.`,
    }
  }

  return {
    state: 'ad_hoc',
    label: 'Ad hoc',
    tone: 'gray',
    detail: 'Detected as a raw update offer. Baseliner is not managing this application yet.',
  }
}

function titleCaseTokens(value: string): string {
  return value
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase())
}

export function commandKindLabel(command: CommandRecord): string {
  if (command.type === 'force_full_sweep') return 'Force full sweep'
  if (command.type === 'run_library_script') return 'Run script'
  if (command.type === 'agent_update') return 'Agent upgrade'
  if (command.type === 'one_off') {
    const op = typeof command.payload?.op === 'string' ? command.payload.op.trim() : ''
    if (!op) return 'One-off action'
    if (op === 'preflight_summary') return 'Refresh inventory'
    if (op === 'collect_diagnostics') return 'Collect diagnostics'
    if (op === 'update_scan') return 'Update scan'
    if (op === 'update_install') return 'Update install'
    return titleCaseTokens(op)
  }
  return titleCaseTokens(String(command.type ?? 'command'))
}

export function isUpdateHistoryCommand(command: CommandRecord): boolean {
  if (command.type === 'agent_update') return true
  if (command.type !== 'one_off') return false
  const op = typeof command.payload?.op === 'string' ? command.payload.op.trim() : ''
  return op === 'update_scan' || op === 'update_install'
}

export function summarizeCommand(command: CommandRecord): string {
  const active = ['pending', 'leased', 'running', 'in_progress'].includes(
    String(command.status ?? '').toLowerCase(),
  )
  if (active && command.last_progress_message) {
    return command.last_progress_message
  }
  if (command.type === 'force_full_sweep') {
    const reason = typeof command.payload?.reason === 'string' ? command.payload.reason : ''
    return reason || 'Force full sweep'
  }
  if (command.type === 'one_off') {
    const op = typeof command.payload?.op === 'string' ? command.payload.op : ''
    return commandKindLabel(command) || op || 'One-off action'
  }
  if (command.type === 'run_library_script') {
    const scriptId = typeof command.payload?.script_id === 'string' ? command.payload.script_id : ''
    return scriptId ? `script:${scriptId}` : 'Run library script'
  }
  if (command.type === 'agent_update') {
    const version = typeof command.payload?.version === 'string' ? command.payload.version.trim() : ''
    return version ? `Upgrade agent to ${version}` : 'Upgrade agent'
  }
  return commandKindLabel(command)
}

function runSummaryString(
  summary: Record<string, unknown> | null | undefined,
  ...keys: string[]
): string | null {
  if (!summary) return null
  for (const key of keys) {
    const value = summary[key]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return null
}

function runSummaryBoolean(
  summary: Record<string, unknown> | null | undefined,
  ...keys: string[]
): boolean | null {
  if (!summary) return null
  for (const key of keys) {
    const value = summary[key]
    if (typeof value === 'boolean') return value
    if (typeof value === 'number') return value !== 0
    if (typeof value === 'string') {
      const normalized = value.trim().toLowerCase()
      if (['true', '1', 'yes'].includes(normalized)) return true
      if (['false', '0', 'no'].includes(normalized)) return false
    }
  }
  return null
}

export function buildPolicyResultsEmptyState({
  lastRunStatus,
  effectivePolicyName,
  hasAssignments,
}: {
  lastRunStatus?: string | null
  effectivePolicyName?: string | null
  hasAssignments?: boolean
}): { title: string; detail: string } {
  const normalizedPolicy =
    effectivePolicyName && effectivePolicyName !== '(unknown)' ? effectivePolicyName : null

  if (lastRunStatus) {
    const runLabel = runSignalMeta(lastRunStatus).label.toLowerCase()
    return {
      title: 'No per-policy results were reported by the latest run.',
      detail: normalizedPolicy
        ? `Effective policy: ${normalizedPolicy}. Latest run is ${runLabel}. Run a manual sweep if itemized policy evidence is expected.`
        : `Latest run is ${runLabel}. Run a manual sweep if itemized policy evidence is expected.`,
    }
  }

  if (normalizedPolicy || hasAssignments) {
    return {
      title: 'No per-policy results have been reported for this device yet.',
      detail: normalizedPolicy
        ? `Effective policy: ${normalizedPolicy}. Wait for the next device run or trigger a manual sweep to populate policy evidence.`
        : 'Wait for the next device run or trigger a manual sweep to populate policy evidence.',
    }
  }

  return {
    title: 'No policy evidence has been reported for this device yet.',
    detail: 'This device has not produced itemized policy results. Run a manual sweep after assignment if policy evidence is expected.',
  }
}

export function resolvePolicyResultsSource(data: {
  last_policy_run?: { status?: string | null } | null
  last_policy_run_items?: DeviceLastRunItem[] | null
  last_run?: { status?: string | null } | null
  last_run_items?: DeviceLastRunItem[] | null
} | null | undefined): PolicyResultsSource {
  const itemizedPolicyRunItems = asArray<DeviceLastRunItem>(data?.last_policy_run_items)
  if (data?.last_policy_run || itemizedPolicyRunItems.length > 0) {
    return {
      runStatus: data?.last_policy_run?.status ?? null,
      items: itemizedPolicyRunItems,
    }
  }
  return {
    runStatus: data?.last_run?.status ?? null,
    items: asArray<DeviceLastRunItem>(data?.last_run_items),
  }
}

function truncateHash(value?: string | null): string {
  if (!value) return '—'
  if (value.length <= 16) return value
  return `${value.slice(0, 8)}...${value.slice(-8)}`
}

function updateStatusTone(status: string): 'olive' | 'yellow' | 'orange' | 'red' | 'gray' | 'teal' {
  const s = status.toLowerCase()
  if (['succeeded', 'current', 'verified'].includes(s)) return 'olive'
  if (['pending', 'leased', 'running', 'in_progress', 'executing'].includes(s)) return 'teal'
  if (['scan_succeeded', 'partial', 'install_partial'].includes(s)) return 'yellow'
  if (['failed', 'error', 'stalled', 'expired', 'reboot_pending'].includes(s)) return 'orange'
  return 'gray'
}

export default function DeviceDetailPage() {
  const { deviceId } = useParams()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialQueryState = parseDeviceDetailQueryState(searchParams)
  const [activeTab, setActiveTab] = useState<DetailTab>(initialQueryState.tab)
  const [selectedRunId, setSelectedRunId] = useState<string | null>(initialQueryState.runId)
  const [selectedCommandId, setSelectedCommandId] = useState<string | null>(
    initialQueryState.commandId
  )
  const [selectedCommandSource, setSelectedCommandSource] = useState<string | null>(null)
  const [runScriptOpen, setRunScriptOpen] = useState(false)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  const [updateUseWinget, setUpdateUseWinget] = useState(true)
  const [updateUseWindowsUpdate, setUpdateUseWindowsUpdate] = useState(true)
  const [updateUseSecurity, setUpdateUseSecurity] = useState(true)
  const [updateUseQuality, setUpdateUseQuality] = useState(true)
  const [updateRebootPolicy, setUpdateRebootPolicy] = useState<'defer' | 'allow'>('defer')
  const [updateReason, setUpdateReason] = useState('')
  const [applicationSearch, setApplicationSearch] = useState('')
  const [showAllUpdateOffers, setShowAllUpdateOffers] = useState(false)
  const [showAllApplications, setShowAllApplications] = useState(false)
  const [historyFilter, setHistoryFilter] = useState<'all' | 'runs' | 'commands'>(
    initialQueryState.historyFilter
  )

  const commandModalOpen = !!selectedCommandId
  const runDrawerOpen = !!selectedRunId

  const openCommandModal = (commandId: string, sourceLabel: string) => {
    setSelectedCommandId(commandId)
    setSelectedCommandSource(sourceLabel)
  }

  const closeCommandModal = () => {
    setSelectedCommandId(null)
    setSelectedCommandSource(null)
  }

  useEffect(() => {
    const parsed = parseDeviceDetailQueryState(new URLSearchParams(location.search))
    setActiveTab((prev) => (prev !== parsed.tab ? parsed.tab : prev))
    setHistoryFilter((prev) => (prev !== parsed.historyFilter ? parsed.historyFilter : prev))
    setSelectedRunId((prev) => (prev !== parsed.runId ? parsed.runId : prev))
    setSelectedCommandId((prev) => {
      const next = prev !== parsed.commandId ? parsed.commandId : prev
      if (!next) setSelectedCommandSource(null)
      return next
    })
  }, [location.search])

  useEffect(() => {
    const nextParams = buildDeviceDetailQueryStateParams({
      tab: activeTab,
      historyFilter,
      runId: selectedRunId,
      commandId: selectedCommandId,
    })
    const current = new URLSearchParams(location.search).toString()
    const next = nextParams.toString()
    if (next !== current) {
      setSearchParams(nextParams, { replace: true })
    }
  }, [activeTab, historyFilter, selectedRunId, selectedCommandId, location.search, setSearchParams])

  useEffect(() => {
    setShowAllUpdateOffers(false)
  }, [deviceId])

  const debugQuery = useQuery({
    queryKey: ['deviceDebug', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.deviceDebug(deviceId!),
  })

  const data = debugQuery.data ?? null
  const device = data?.device ?? null
  const sessionTenantId = loadSession()?.tenantId
  const tenantId = sessionTenantId ?? (device as any)?.tenant_id ?? null

  const runsQuery = useQuery({
    queryKey: ['deviceRuns', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.listRuns({ device_id: deviceId, limit: 50, offset: 0 }),
  })

  const commandsQuery = useQuery({
    queryKey: ['deviceCommands', tenantId, deviceId],
    enabled: !!tenantId && !!deviceId,
    queryFn: () => listDeviceCommands(tenantId!, deviceId!, { limit: 100, offset: 0 }),
    refetchInterval:
      activeTab === 'overview' || activeTab === 'updates' || activeTab === 'inventory' || activeTab === 'history'
        ? 10_000
        : false,
  })

  const runs = (runsQuery.data?.items ?? []) as any[]
  const commands = (commandsQuery.data?.items ?? []) as CommandRecord[]
  const updateOffersQuery = useQuery({
    queryKey: ['deviceUpdateOffers', tenantId, deviceId],
    enabled: !!tenantId && !!deviceId,
    queryFn: () => listUpdateOffers(tenantId!, { device_id: deviceId!, limit: 20 }),
    refetchInterval: activeTab === 'overview' || activeTab === 'updates' || activeTab === 'inventory' ? 10_000 : false,
  })
  const softwareLibraryQuery = useQuery({
    queryKey: ['software-library-v2', 'device-detail', tenantId],
    enabled: !!tenantId,
    queryFn: () => api.listSoftwareLibraryV2({ scope: 'all', limit: 500, include_inactive: false }),
    staleTime: 60_000,
  })

  const latestPreflightCommand = useMemo(() => {
    return commands.find((cmd) => {
      const op = String((cmd.payload as any)?.op ?? '')
      return cmd.type === 'one_off' && op === 'preflight_summary' && cmd.status === 'succeeded'
    })
  }, [commands])

  const latestPreflightDetailQuery = useQuery({
    queryKey: ['deviceCommandDetail', tenantId, latestPreflightCommand?.id],
    enabled: !!tenantId && !!latestPreflightCommand?.id,
    queryFn: () => getDeviceCommand(tenantId!, latestPreflightCommand!.id),
  })

  const preflightParsed = useMemo(() => {
    const output = latestPreflightDetailQuery.data?.output
    return parseCommandOutput(output)
  }, [latestPreflightDetailQuery.data?.output])
  const preflightData = (preflightParsed.parsed ?? {}) as Record<string, any>

  const health = device?.health ?? null
  const onlineSignal = health?.offline
    ? healthSignalMeta('offline')
    : { ...healthSignalMeta('ok'), label: 'Online', detail: 'Endpoint is reachable and checking in.' }
  const healthSignal = healthSignalMeta(health)
  const title = device?.hostname ?? device?.device_key ?? 'Device'
  const tags = coerceStringArray((device as any)?.tags)
  const selectedUpdateSources = [
    ...(updateUseWinget ? (['winget'] as const) : []),
    ...(updateUseWindowsUpdate ? (['windows_update'] as const) : []),
  ]
  const selectedUpdateClasses = [
    ...(updateUseSecurity ? (['security'] as const) : []),
    ...(updateUseQuality ? (['quality'] as const) : []),
  ]
  const updateActionDisabled =
    selectedUpdateSources.length === 0 || selectedUpdateClasses.length === 0
  const assignments = asArray<DeviceAssignment>((data as any)?.assignments)
  const policyResultsSource = resolvePolicyResultsSource(data as any)
  const lastRunItems = policyResultsSource.items
  const activeResponseItems = asArray<any>((data as any)?.active_response_items)
  const recentResponseTimeline = asArray<any>((data as any)?.recent_response_timeline)
  const pendingCommandCount = commands.filter(
    (c) => c.status === 'pending' || c.status === 'leased'
  ).length
  const lastSeenAbsolute = device?.last_seen_at
    ? new Date(device.last_seen_at).toLocaleString()
    : 'No heartbeat yet'
  const lastSeenRelative = relativeTimeLabel(device?.last_seen_at)
  const lastRunSignal = runSignalMeta(data?.last_run?.status)

  const effectivePolicyName =
    data?.effective_policy?.policy?.name ??
    data?.effective_policy?.policy_name ??
    data?.effective_policy?.sources?.[0]?.policy_name ??
    '(unknown)'

  const effectivePolicyMode = data?.effective_policy?.mode ?? '—'
  const policyResultsEmptyState = buildPolicyResultsEmptyState({
    lastRunStatus: policyResultsSource.runStatus,
    effectivePolicyName,
    hasAssignments: assignments.length > 0,
  })

  const policyRows = useMemo(() => {
    const map = new Map<string, DeviceLastRunItem[]>()
    for (const item of lastRunItems) {
      const policyName = item.policy_name ?? item.policy?.name ?? 'Unknown Policy'
      const arr = map.get(policyName) ?? []
      arr.push(item)
      map.set(policyName, arr)
    }
    return Array.from(map.entries()).map(([policyName, items]) => {
      const normalized = items.map((i) => normalizeStatus(i.status ?? i.result ?? i.outcome))
      let overall = 'PASSED'
      if (normalized.includes('FAILED')) overall = 'FAILED'
      else if (normalized.includes('WARNING')) overall = 'WARNING'
      else if (normalized.includes('UNKNOWN')) overall = 'UNKNOWN'
      return { policyName, status: overall, checks: items.length }
    })
  }, [lastRunItems])
  const policyStatusCounts = useMemo(() => {
    return policyRows.reduce(
      (acc, row) => {
        if (row.status === 'PASSED') acc.passed += 1
        else if (row.status === 'WARNING') acc.warning += 1
        else if (row.status === 'FAILED') acc.failed += 1
        else acc.unknown += 1
        return acc
      },
      { passed: 0, warning: 0, failed: 0, unknown: 0 }
    )
  }, [policyRows])

  const timeline = useMemo<TimelineEvent[]>(() => {
    const runEvents: TimelineEvent[] = runs
      .filter((r) => !!r?.id && !!r?.started_at)
      .map((r) => ({
        id: String(r.id),
        at: String(r.started_at),
        source: 'run',
        status: String(r.status ?? 'unknown'),
        kind: String(r.kind ?? 'run'),
        summary: String(r.summary?.reason ?? r.summary?.run_kind ?? 'Policy run'),
        durationLabel: durationLabel(r.started_at, r.ended_at, r.duration_ms ?? null),
        raw: r,
      }))

    const commandEvents: TimelineEvent[] = commands
      .filter((c) => !!c?.id && !!c?.created_at)
      .map((c) => ({
        id: String(c.id),
        at: String(c.completed_at ?? c.leased_at ?? c.created_at ?? ''),
        source: 'command',
        status: String(c.status ?? 'unknown'),
        kind: commandKindLabel(c),
        summary: summarizeCommand(c),
        durationLabel: durationLabel(c.leased_at, c.completed_at, null),
        raw: c,
      }))

    const merged = [...runEvents, ...commandEvents].filter((e) => !!e.at)
    merged.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())
    if (historyFilter === 'runs') return merged.filter((e) => e.source === 'run')
    if (historyFilter === 'commands') return merged.filter((e) => e.source === 'command')
    return merged
  }, [runs, commands, historyFilter])
  const activityPreview = timeline.slice(0, 4)

  const inventorySummary = useMemo(() => {
    const network = (preflightData.network ?? {}) as Record<string, any>
    const software = (preflightData.installed_software ?? {}) as Record<string, any>
    const adapters = Array.isArray(network.adapters) ? network.adapters : []
    const ipRows = Array.isArray(network.ip_addresses) ? network.ip_addresses : []
    const activeAdapters = adapters.filter(
      (adapter: any) => String(adapter?.status ?? '').toLowerCase() === 'up'
    )
    const primaryInterface =
      ipRows.find((ip: any) => ip?.address_family === 'IPv4')?.interface_alias ??
      ipRows[0]?.interface_alias ??
      activeAdapters[0]?.name ??
      null

    return {
      collectedAt: typeof preflightData.collected_at === 'string' ? preflightData.collected_at : null,
      softwareTotal:
        typeof software.total_found === 'number'
          ? software.total_found
          : Array.isArray(software.items)
            ? software.items.length
            : 0,
      activeAdapters: activeAdapters.length,
      totalAdapters:
        typeof network.total_adapters === 'number' ? network.total_adapters : adapters.length,
      primaryInterface,
      wingetAvailable: Boolean(preflightData.winget?.available),
    }
  }, [preflightData])
  const inventorySoftwareItems = useMemo<InstalledSoftwareItem[]>(() => {
    const software = (preflightData.installed_software ?? {}) as Record<string, unknown>
    return Array.isArray(software.items) ? (software.items as InstalledSoftwareItem[]) : []
  }, [preflightData])

  const inventoryNotes = useMemo(() => {
    if (!latestPreflightCommand) {
      return ['No inventory snapshot collected yet. Use "Refresh inventory" to gather endpoint metadata.']
    }
    const notes: string[] = []
    if (!inventorySummary.wingetAvailable) {
      notes.push('Winget is unavailable on this endpoint; software inventory may be partial.')
    }
    if (inventorySummary.totalAdapters === 0) {
      notes.push('No network adapters were reported in the latest snapshot.')
    }
    return notes
  }, [latestPreflightCommand, inventorySummary.wingetAvailable, inventorySummary.totalAdapters])
  const inventoryFreshness = relativeTimeLabel(inventorySummary.collectedAt)
  const allUpdateOffers = updateOffersQuery.data ?? []
  const hasWingetOffers = allUpdateOffers.some((offer) => offer.source === 'winget')
  const updateOwnershipContextState: UpdateOwnershipContextState = !hasWingetOffers
    ? 'ready'
    : softwareLibraryQuery.isError
      ? 'unavailable'
      : softwareLibraryQuery.isLoading
        ? 'loading'
        : 'ready'
  const policyManagedWingetIds = useMemo(
    () => extractPolicyManagedWingetPackageIds(data?.effective_policy?.document),
    [data?.effective_policy?.document]
  )
  const softwareLibraryLookup = useMemo(
    () => buildSoftwareLibraryLookup(softwareLibraryQuery.data?.items ?? []),
    [softwareLibraryQuery.data?.items]
  )
  const softwareLibraryById = useMemo(
    () => new Map((softwareLibraryQuery.data?.items ?? []).map((item) => [item.id, item])),
    [softwareLibraryQuery.data?.items]
  )
  const effectivePolicyResourceLookup = useMemo(
    () => buildEffectivePolicyResourceLookup(data?.effective_policy),
    [data?.effective_policy]
  )
  const inventorySoftwareLookup = useMemo<SoftwareInventoryLookup | undefined>(() => {
    if (!softwareLibraryQuery.data) return undefined
    const byName = new Map(
      Array.from(softwareLibraryLookup.byName.entries()).map(([key, item]) => [
        key,
        {
          id: item.id,
          name: item.name,
          winget_id: item.winget_id,
          libraryHref: buildSoftwareLibraryItemHref(item),
          policyHref: buildPolicyResourceHref(
            resolvePolicyResourceLink(item.winget_id, effectivePolicyResourceLookup)
          ),
        },
      ])
    )
    return {
      byName,
      policyManagedWingetIds,
    }
  }, [effectivePolicyResourceLookup, policyManagedWingetIds, softwareLibraryLookup.byName, softwareLibraryQuery.data])
  const enrichedUpdateOffers = useMemo<EnrichedUpdateOffer[]>(
    () =>
      allUpdateOffers.map((offer) => {
        const freshness =
          mapServerFreshnessToMeta(offer) ??
          classifyUpdateOfferFreshness(offer.detected_at)
        const ownership =
          mapServerOwnershipToMeta(offer) ??
          resolveUpdateOfferOwnership(
            offer,
            policyManagedWingetIds,
            softwareLibraryLookup,
            updateOwnershipContextState
          )
        return {
          offer,
          freshness,
          ownership,
          links: resolveOfferOwnershipLinks(
            offer,
            ownership,
            softwareLibraryById,
            softwareLibraryLookup,
            effectivePolicyResourceLookup
          ),
        }
      }),
    [
      allUpdateOffers,
      effectivePolicyResourceLookup,
      policyManagedWingetIds,
      softwareLibraryById,
      softwareLibraryLookup,
      updateOwnershipContextState,
    ]
  )
  const hasUpdateOfferOverflow = enrichedUpdateOffers.length > 8
  const updateOffers =
    showAllUpdateOffers || !hasUpdateOfferOverflow
      ? enrichedUpdateOffers
      : enrichedUpdateOffers.slice(0, 8)
  const recentUpdateCommands = commands.filter(isUpdateHistoryCommand).slice(0, 5)
  const latestUpdateCommand = recentUpdateCommands[0] ?? null
  const updateOfferBreakdown = useMemo(() => {
    return allUpdateOffers.reduce(
      (acc, offer) => {
        if (offer.source === 'windows_update') acc.windowsUpdate += 1
        else acc.winget += 1
        if (offer.reboot_required) acc.reboot += 1
        return acc
      },
      { winget: 0, windowsUpdate: 0, reboot: 0 }
    )
  }, [allUpdateOffers])
  const applicationWorkflowRows = useMemo(
    () =>
      buildApplicationWorkflowRows({
        inventoryItems: inventorySoftwareItems,
        offers: enrichedUpdateOffers,
        inventoryLookup: inventorySoftwareLookup,
        inventoryContextState: updateOwnershipContextState,
        softwareLibraryLookup,
        policyLookup: effectivePolicyResourceLookup,
      }),
    [
      effectivePolicyResourceLookup,
      enrichedUpdateOffers,
      inventorySoftwareItems,
      inventorySoftwareLookup,
      softwareLibraryLookup,
      updateOwnershipContextState,
    ]
  )
  const filteredApplicationWorkflowRows = useMemo(() => {
    const query = applicationSearch.trim().toLowerCase()
    if (!query) return applicationWorkflowRows
    return applicationWorkflowRows.filter((row) => {
      return (
        row.name.toLowerCase().includes(query) ||
        (row.publisher || '').toLowerCase().includes(query) ||
        row.ownership.label.toLowerCase().includes(query) ||
        row.maintenanceLabel.toLowerCase().includes(query)
      )
    })
  }, [applicationSearch, applicationWorkflowRows])
  const hasApplicationOverflow = hasApplicationWorkflowOverflow(
    filteredApplicationWorkflowRows,
    applicationSearch
  )
  const visibleApplicationWorkflowRows = useMemo(
    () =>
      limitApplicationWorkflowRows(
        filteredApplicationWorkflowRows,
        applicationSearch,
        showAllApplications
      ),
    [applicationSearch, filteredApplicationWorkflowRows, showAllApplications]
  )
  const applicationWorkflowSummary = useMemo(() => {
    return applicationWorkflowRows.reduce(
      (acc, row) => {
        acc.total += 1
        if (row.hasUpdateOffer) acc.updatesAvailable += 1
        if (row.ownership.state === 'managed_by_policy') acc.managedByPolicy += 1
        else if (row.ownership.state === 'library_managed') acc.libraryManaged += 1
        else if (row.ownership.state === 'ad_hoc') acc.adHoc += 1
        return acc
      },
      { total: 0, updatesAvailable: 0, managedByPolicy: 0, libraryManaged: 0, adHoc: 0 }
    )
  }, [applicationWorkflowRows])
  const updateOwnershipBreakdown = useMemo(() => {
    return enrichedUpdateOffers.reduce(
      (acc, item) => {
        if (item.ownership.state === 'managed_by_policy') acc.managedByPolicy += 1
        else if (item.ownership.state === 'library_managed') acc.libraryManaged += 1
        else if (item.ownership.state === 'ad_hoc') acc.adHoc += 1
        else if (item.ownership.state === 'pending_context') acc.pendingContext += 1
        else if (item.ownership.state === 'context_unavailable') acc.contextUnavailable += 1
        else acc.windowsUpdate += 1
        if (item.freshness.state === 'stale') acc.stale += 1
        return acc
      },
      {
        managedByPolicy: 0,
        libraryManaged: 0,
        adHoc: 0,
        pendingContext: 0,
        contextUnavailable: 0,
        windowsUpdate: 0,
        stale: 0,
      }
    )
  }, [enrichedUpdateOffers])
  const newestOfferDetectedAt = useMemo(() => {
    const timestamps = allUpdateOffers
      .map((offer) => new Date(offer.detected_at).getTime())
      .filter((value) => !Number.isNaN(value))
    if (timestamps.length === 0) return null
    return new Date(Math.max(...timestamps)).toISOString()
  }, [allUpdateOffers])
  const oldestOfferDetectedAt = useMemo(() => {
    const timestamps = allUpdateOffers
      .map((offer) => new Date(offer.detected_at).getTime())
      .filter((value) => !Number.isNaN(value))
    if (timestamps.length === 0) return null
    return new Date(Math.min(...timestamps)).toISOString()
  }, [allUpdateOffers])
  const updateStatusSummary = useMemo(() => {
    if (!latestUpdateCommand && allUpdateOffers.length === 0) {
      return {
        label: 'Not scanned',
        hint: 'No cached device-specific offers yet.',
        tone: 'gray' as const,
      }
    }
    if (latestUpdateCommand) {
      const active = ['pending', 'leased', 'running', 'in_progress'].includes(
        String(latestUpdateCommand.status ?? '').toLowerCase()
      )
      if (active) {
        return {
          label: String(latestUpdateCommand.progress_state ?? latestUpdateCommand.status)
            .replace(/_/g, ' ')
            .replace(/\b\w/g, (c) => c.toUpperCase()),
          hint:
            latestUpdateCommand.last_progress_message ||
            'Patch activity is in flight on this endpoint.',
          tone: updateStatusTone(String(latestUpdateCommand.progress_state ?? latestUpdateCommand.status)),
        }
      }
    }
    if (allUpdateOffers.length > 0) {
      return {
        label: `${allUpdateOffers.length} pending`,
        hint:
          updateOwnershipBreakdown.stale > 0
            ? `${updateOwnershipBreakdown.stale} cached offer(s) are older than 3 days. Run another scan before acting.`
            : updateOfferBreakdown.reboot > 0
            ? `${updateOfferBreakdown.reboot} update(s) may require reboot.`
            : 'Cached offers are ready for review.',
        tone: 'yellow' as const,
      }
    }
    return {
      label: 'Current',
      hint:
        latestUpdateCommand?.last_progress_message ||
        'The latest scan did not leave pending offers.',
      tone: 'olive' as const,
    }
  }, [allUpdateOffers.length, latestUpdateCommand, updateOfferBreakdown.reboot, updateOwnershipBreakdown.stale])
  const lastRunSummary = (data?.last_run?.summary ?? null) as Record<string, unknown> | null
  const latestValidationMode =
    runSummaryString(lastRunSummary, 'validation_mode', 'validationMode') ?? 'full'
  const latestDriftSuspected = runSummaryBoolean(
    lastRunSummary,
    'drift_suspected',
    'driftSuspected'
  )
  const latestFullSweepAt = runSummaryString(lastRunSummary, 'last_full_sweep_at', 'lastFullSweepAt')
  const latestObservedStateHash = runSummaryString(
    lastRunSummary,
    'last_observed_state_hash',
    'lastObservedStateHash',
    'observed_state_hash',
    'observedStateHash'
  )

  async function queueCommand(
    label: string,
    payload: { type: string; payload?: Record<string, any>; priority?: number }
  ) {
    if (!tenantId || !deviceId) {
      notifications.show({
        title: 'Missing tenant/device context',
        message: 'Cannot queue command without tenantId and deviceId.',
        color: 'red',
      })
      return
    }

    setActionLoading(label)
    try {
      const rec = await enqueueDeviceCommand(tenantId, deviceId, payload)
      notifications.show({
        title: `${label} queued`,
        message: `Command ${String(rec.id).slice(0, 8)} queued for ${title}.`,
        color: 'olive',
      })
      await Promise.all([debugQuery.refetch(), runsQuery.refetch(), commandsQuery.refetch()])
    } catch (err: any) {
      notifications.show({
        title: `${label} failed`,
        message: String(err?.detail ? JSON.stringify(err.detail) : err?.message ?? err),
        color: 'red',
      })
    } finally {
      setActionLoading(null)
    }
  }

  async function handleRunScript(scriptId: string, params: Record<string, any>) {
    await queueCommand('Run script', {
      type: 'run_library_script',
      priority: 20,
      payload: {
        script_id: scriptId,
        params,
        source: 'device_detail.manual',
      },
    })
  }

  async function handleQueueUpdateAction(action: 'scan' | 'install') {
    if (!tenantId || !deviceId) return
    if (updateActionDisabled) {
      notifications.show({
        title: 'Update selection required',
        message: 'Choose at least one source and one Windows Update classification.',
        color: 'yellow',
      })
      return
    }

    const label = action === 'scan' ? 'Scan updates' : 'Install updates'
    setActionLoading(label)
    try {
      const fn = action === 'scan' ? queueUpdateScan : queueUpdateInstall
      const res = await fn(tenantId, {
        scope_type: 'device',
        scope_id: deviceId,
        sources: selectedUpdateSources,
        windows_classifications: selectedUpdateClasses,
        reboot_policy: updateRebootPolicy,
        reason: updateReason.trim() || null,
      })
      notifications.show({
        title: `${label} queued`,
        message: `Queued ${action} for ${res.queued_count} device(s).`,
        color: 'olive',
      })
      await Promise.all([commandsQuery.refetch(), updateOffersQuery.refetch()])
    } catch (err: any) {
      notifications.show({
        title: `${label} failed`,
        message: String(err?.detail ? JSON.stringify(err.detail) : err?.message ?? err),
        color: 'red',
      })
    } finally {
      setActionLoading(null)
    }
  }

  async function handleRetryCommand(commandId: string) {
    if (!tenantId) return
    setActionLoading('Retry command')
    try {
      await retryDeviceCommand(tenantId, commandId)
      notifications.show({ title: 'Retry queued', message: 'Command was retried.', color: 'olive' })
      await commandsQuery.refetch()
    } catch (err: any) {
      notifications.show({
        title: 'Retry failed',
        message: String(err?.detail ? JSON.stringify(err.detail) : err?.message ?? err),
        color: 'red',
      })
    } finally {
      setActionLoading(null)
    }
  }

  async function handleCancelCommand(commandId: string) {
    if (!tenantId) return
    setActionLoading('Cancel command')
    try {
      await cancelDeviceCommand(tenantId, commandId)
      notifications.show({ title: 'Command canceled', message: 'Pending command canceled.', color: 'olive' })
      await commandsQuery.refetch()
    } catch (err: any) {
      notifications.show({
        title: 'Cancel failed',
        message: String(err?.detail ? JSON.stringify(err.detail) : err?.message ?? err),
        color: 'red',
      })
    } finally {
      setActionLoading(null)
    }
  }

  if (!deviceId) {
    return <Text c="red">Missing device id</Text>
  }

  if (debugQuery.isLoading) {
    return (
      <Group justify="center" py="xl">
        <Loader size="sm" />
        <Text c="dimmed">Loading device details…</Text>
      </Group>
    )
  }

  if (debugQuery.isError) {
    return <Text c="red">Failed to load device details.</Text>
  }

  return (
    <Stack gap="lg" className={classes.detailShell}>
      <RunLibraryScriptModal
        opened={runScriptOpen}
        onClose={() => setRunScriptOpen(false)}
        onSubmit={handleRunScript}
        title="Run Script"
        confirmLabel="Queue"
        deviceCount={1}
      />

      <CommandExecutionModal
        opened={commandModalOpen}
        onClose={closeCommandModal}
        tenantId={tenantId}
        commandId={selectedCommandId}
        deviceLabel={title}
        sourceLabel={selectedCommandSource ?? (selectedCommandId ? 'Device detail' : null)}
        actionLoading={actionLoading}
        onRetry={handleRetryCommand}
        onCancel={handleCancelCommand}
      />

      <RunDetailDrawer
        opened={runDrawerOpen}
        onClose={() => setSelectedRunId(null)}
        runId={selectedRunId}
        deviceId={deviceId}
        onRetry={() =>
          queueCommand('Run now', {
            type: 'trigger_run',
            priority: 10,
            payload: { source: 'device_detail.manual' },
          })
        }
      />

      <Card withBorder radius="lg" className={`${classes.heroCard} ${workspaceClasses.heroCard} ${classes.motionReveal}`}>
        <Group justify="space-between" align="flex-start" className={classes.heroTop}>
          <Stack gap={4} className={classes.heroIdentity}>
            <Group gap="xs" className={classes.breadcrumbRow}>
              <Text component={Link} to="/devices" fw={700} className={classes.breadcrumbLink}>
                Devices
              </Text>
              <Text c="dimmed">›</Text>
              <Text fw={800}>{title}</Text>
            </Group>
            <Text className={classes.heroTitle}>{title}</Text>
            <Text size="xs" c="dimmed" className={classes.heroMeta}>
              device_key: {device?.device_key ?? '-'} • {device?.os ?? '-'} {device?.os_version ?? '-'} • agent{' '}
              {device?.agent_version ?? '-'}
            </Text>
            <Group gap="md" className={classes.signalStrip}>
              <StatusSignal meta={onlineSignal} mode="compact" withTooltip={false} />
              <StatusSignal meta={healthSignal} mode="compact" withTooltip={false} />
              <StatusSignal meta={lastRunSignal} mode="compact" withTooltip={false} />
            </Group>
          </Stack>

          <Group gap="xs" className={classes.primaryActionGroup}>
            <Button
              size="xs"
              color="olive"
              onClick={() =>
                queueCommand('Run now', {
                  type: 'trigger_run',
                  priority: 10,
                  payload: { source: 'device_detail.manual' },
                })
              }
              loading={actionLoading === 'Run now'}
            >
              Run now
            </Button>
            <Button
              size="xs"
              variant="light"
              color="orange"
              onClick={() =>
                queueCommand('Force full sweep', {
                  type: 'force_full_sweep',
                  priority: 15,
                  payload: {
                    source: 'device_detail.manual',
                    reason: 'Operator requested full validation sweep from device detail.',
                  },
                })
              }
              loading={actionLoading === 'Force full sweep'}
            >
              Force full sweep
            </Button>
            <Button
              size="xs"
              variant="light"
              onClick={() =>
                queueCommand('Refresh inventory', {
                  type: 'one_off',
                  priority: 20,
                  payload: { op: 'preflight_summary', source: 'device_detail.manual' },
                })
              }
              loading={actionLoading === 'Refresh inventory'}
            >
              Refresh inventory
            </Button>
            <Menu withinPortal position="bottom-end">
              <Menu.Target>
                <ActionIcon variant="subtle" size="lg" aria-label="Actions">
                  ⋯
                </ActionIcon>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>Device actions</Menu.Label>
                <Menu.Item
                  onClick={() =>
                    queueCommand('Collect diagnostics', {
                      type: 'one_off',
                      priority: 20,
                      payload: { op: 'collect_diagnostics', source: 'device_detail.manual' },
                    })
                  }
                  rightSection={actionLoading === 'Collect diagnostics' ? <Loader size="xs" /> : null}
                >
                  Collect diagnostics
                </Menu.Item>
                <Menu.Item onClick={() => setRunScriptOpen(true)}>Run script</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>

        <SimpleGrid cols={{ base: 2, md: 5 }} spacing="xs" className={classes.pulseRail}>
          <Box className={classes.pulseTile}>
            <Text className={classes.pulseLabel}>Last seen</Text>
            <Text className={classes.pulseValue}>{lastSeenRelative}</Text>
            <Text className={classes.pulseHint}>{lastSeenAbsolute}</Text>
          </Box>
          <Box className={classes.pulseTile}>
            <Text className={classes.pulseLabel}>Run posture</Text>
            <Text className={classes.pulseValue}>{lastRunSignal.label}</Text>
            <Text className={classes.pulseHint}>
              {data?.last_run?.started_at ? new Date(data.last_run.started_at).toLocaleString() : 'No recent run'}
            </Text>
          </Box>
          <Box className={classes.pulseTile}>
            <Text className={classes.pulseLabel}>Command queue</Text>
            <Text className={classes.pulseValue}>{pendingCommandCount}</Text>
            <Text className={classes.pulseHint}>pending or leased</Text>
          </Box>
          <Box className={classes.pulseTile}>
            <Text className={classes.pulseLabel}>Inventory age</Text>
            <Text className={classes.pulseValue}>{inventoryFreshness}</Text>
            <Text className={classes.pulseHint}>
              {inventorySummary.collectedAt
                ? new Date(inventorySummary.collectedAt).toLocaleString()
                : 'Snapshot not collected'}
            </Text>
          </Box>
          <button
            type="button"
            className={`${classes.pulseTile} ${classes.pulseTileInteractive}`}
            onClick={() => setActiveTab('updates')}
          >
            <Group justify="space-between" align="flex-start" wrap="nowrap">
              <Stack gap={2}>
                <Text className={classes.pulseLabel}>Patch posture</Text>
                <Text className={classes.pulseValue}>{updateStatusSummary.label}</Text>
              </Stack>
              <Badge variant="light" color={updateStatusSummary.tone}>
                {allUpdateOffers.length} offers
              </Badge>
            </Group>
            <Text className={classes.pulseHint}>{updateStatusSummary.hint}</Text>
          </button>
        </SimpleGrid>
      </Card>

      <Tabs
        value={activeTab}
        onChange={(value) => setActiveTab((value as DetailTab) ?? 'overview')}
        className={classes.detailTabs}
      >
        <Tabs.List className={classes.tabsList}>
          <Tabs.Tab value="overview" className={classes.tabsTab}>
            Overview
          </Tabs.Tab>
          <Tabs.Tab value="updates" className={classes.tabsTab}>
            Updates
          </Tabs.Tab>
          <Tabs.Tab value="inventory" className={classes.tabsTab}>
            Inventory
          </Tabs.Tab>
          <Tabs.Tab value="policies" className={classes.tabsTab}>
            Policies
          </Tabs.Tab>
          <Tabs.Tab value="history" className={classes.tabsTab}>
            History
          </Tabs.Tab>
          <Tabs.Tab value="raw" className={classes.tabsTab}>
            Raw Data
          </Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="md">
          <div className={classes.overviewLayout}>
            <Stack gap="lg" className={classes.overviewMain}>
              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.signalCard} ${classes.motionReveal}`}>
                <Group justify="space-between" align="flex-start">
                  <Box>
                    <Text className={classes.sectionTitle}>Current state</Text>
                    <Text size="xs" c="dimmed">
                      Policy context and sweep posture without repeating the hero summary.
                    </Text>
                  </Box>
                  <Group gap="sm" wrap="wrap">
                    <StatusSignal meta={lastRunSignal} mode="compact" withTooltip={false} />
                    <StatusSignal meta={healthSignal} mode="compact" withTooltip={false} />
                  </Group>
                </Group>

                <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm" mt="sm">
                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Current policy</Text>
                    <Text className={classes.metricValue}>{effectivePolicyName}</Text>
                    <Text className={classes.metricSubtle}>Mode {effectivePolicyMode}</Text>
                  </Box>

                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Validation mode</Text>
                    <Text className={classes.metricValue}>{latestValidationMode}</Text>
                    <Text className={classes.metricSubtle}>
                      {latestObservedStateHash
                        ? `State hash ${truncateHash(latestObservedStateHash)}`
                        : 'State hash not reported'}
                    </Text>
                  </Box>

                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Last full sweep</Text>
                    <Text className={classes.metricValue}>
                      {latestFullSweepAt ? relativeTimeLabel(latestFullSweepAt) : '—'}
                    </Text>
                    <Text className={classes.metricSubtle}>
                      {latestFullSweepAt ? new Date(latestFullSweepAt).toLocaleString() : 'Not reported'}
                    </Text>
                  </Box>

                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Drift suspected</Text>
                    <Text className={classes.metricValue}>
                      {latestDriftSuspected == null ? 'Unknown' : latestDriftSuspected ? 'Yes' : 'No'}
                    </Text>
                    <Text className={classes.metricSubtle}>
                      {pendingCommandCount > 0
                        ? `${pendingCommandCount} command${pendingCommandCount === 1 ? '' : 's'} still pending`
                        : 'No queued command pressure'}
                    </Text>
                  </Box>
                </SimpleGrid>
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm">
                  <Text className={classes.sectionTitle}>Policy results</Text>
                  <Group gap="md" className={classes.summaryLine}>
                    <StatusCount count={policyStatusCounts.passed} tone="success" label="passed" />
                    <StatusCount count={policyStatusCounts.warning} tone="warning" label="warning" />
                    <StatusCount count={policyStatusCounts.failed} tone="danger" label="failed" />
                  </Group>
                </Group>

                <Table verticalSpacing="sm" highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Policy</Table.Th>
                      <Table.Th>Checks</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Status</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {policyRows.length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={3}>
                          <Stack gap={4} className={classes.policyEmptyState}>
                            <Text fw={700}>{policyResultsEmptyState.title}</Text>
                            <Text c="dimmed" fz={13}>
                              {policyResultsEmptyState.detail}
                            </Text>
                          </Stack>
                        </Table.Td>
                      </Table.Tr>
                    ) : (
                      policyRows.map((row) => (
                        <Table.Tr key={row.policyName}>
                          <Table.Td>
                            <Text fw={700}>{row.policyName}</Text>
                          </Table.Td>
                          <Table.Td>{row.checks}</Table.Td>
                          <Table.Td style={{ textAlign: 'right' }}>
                            <Text className={classes.statusCell}>
                              <span
                                className={classes.statusDot}
                                style={{ background: `var(--mantine-color-${policyStatusColor(row.status)}-5)` }}
                              />
                              {row.status}
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ))
                    )}
                  </Table.Tbody>
                </Table>
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm" align="flex-start">
                  <Stack gap={2}>
                    <Text className={classes.sectionTitle}>Incident response</Text>
                    <Text size="xs" c="dimmed">
                      The same incident and remediation state surfaced in Incident Center.
                    </Text>
                  </Stack>
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    component={Link}
                    to={activeResponseItems[0]?.route ?? '/incident-center'}
                  >
                    Open Incident Center
                  </Button>
                </Group>
                <Stack gap="xs">
                  {activeResponseItems.length === 0 ? (
                    <Text size="sm" c="dimmed">
                      No active incident response items are linked to this device.
                    </Text>
                  ) : (
                    activeResponseItems.map((item) => (
                      <Box
                        key={item.response_id}
                        className={classes.activityListRow}
                        component={Link}
                        to={item.route}
                        style={{ textDecoration: 'none', color: 'inherit' }}
                      >
                        <Group justify="space-between" align="flex-start" wrap="nowrap">
                          <Stack gap={2} style={{ minWidth: 0 }}>
                            <Group gap={8} wrap="wrap">
                              <Badge variant="light" color={responseStatusColor(item.status)}>
                                {item.status.replace(/_/g, ' ')}
                              </Badge>
                              <Badge variant="light" color={responseStatusColor(item.severity)}>
                                {item.severity}
                              </Badge>
                            </Group>
                            <Text size="sm" fw={700}>
                              {item.title}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {item.assignee ? `Owner ${item.assignee} • ` : ''}
                              {item.updated_at ? relativeTimeLabel(item.updated_at) : 'Awaiting operator action'}
                            </Text>
                          </Stack>
                          <Text size="xs" c="dimmed" ta="right">
                            {item.hostname || item.device_id || ''}
                          </Text>
                        </Group>
                      </Box>
                    ))
                  )}
                  {recentResponseTimeline.length > 0 ? (
                    <Stack gap={6} mt="xs">
                      <Text size="xs" fw={700} c="gray.7" tt="uppercase">
                        Recent response actions
                      </Text>
                      {recentResponseTimeline.slice(0, 4).map((event) => (
                        <Group key={event.event_id} justify="space-between" align="flex-start" wrap="nowrap">
                          <Stack gap={1}>
                            <Text size="sm" fw={600}>
                              {event.title}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {event.event_type.replace(/_/g, ' ')}
                              {event.actor ? ` • ${event.actor}` : ''}
                              {event.detail ? ` • ${event.detail}` : ''}
                            </Text>
                          </Stack>
                          <Text size="xs" c="dimmed">
                            {relativeTimeLabel(event.created_at)}
                          </Text>
                        </Group>
                      ))}
                    </Stack>
                  ) : null}
                </Stack>
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm" align="flex-start">
                  <Stack gap={2}>
                    <Text className={classes.sectionTitle}>Recent activity</Text>
                    <Text size="xs" c="dimmed">
                      Recent evidence for this device, with a straight path into full history.
                    </Text>
                  </Stack>
                  <Button size="compact-xs" variant="subtle" onClick={() => setActiveTab('history')}>
                    Open full history
                  </Button>
                </Group>
                <Group gap="sm" wrap="wrap" className={classes.activitySummaryStrip} mb="sm">
                  <div className={classes.activitySummaryItem}>
                    <Text className={classes.activitySummaryLabel}>Pending commands</Text>
                    <Text className={classes.activitySummaryValue}>{pendingCommandCount}</Text>
                  </div>
                  <div className={classes.activitySummaryItem}>
                    <Text className={classes.activitySummaryLabel}>Recent evidence</Text>
                    <Text className={classes.activitySummaryValue}>{activityPreview.length}</Text>
                  </div>
                  <div className={classes.activitySummaryItem}>
                    <Text className={classes.activitySummaryLabel}>Inventory refresh</Text>
                    <Text className={classes.activitySummaryValue}>
                      {latestPreflightCommand?.created_at
                        ? relativeTimeLabel(latestPreflightCommand.created_at)
                        : 'Never'}
                    </Text>
                  </div>
                </Group>
                <Stack gap="xs">
                  {activityPreview.map((event) => (
                    <button
                      key={`${event.source}-peek-${event.id}`}
                      type="button"
                      className={classes.activityListRow}
                      onClick={() => {
                        if (event.source === 'run') {
                          setSelectedRunId(event.id)
                          return
                        }
                        openCommandModal(event.id, 'Recent activity')
                      }}
                    >
                      <Group justify="space-between" align="flex-start" wrap="nowrap">
                        <Stack gap={2}>
                          <Group gap={6} wrap="wrap">
                            <Text className={classes.activityMeta}>{event.source.toUpperCase()}</Text>
                            <Text size="sm" fw={700}>
                              {event.summary || event.kind}
                            </Text>
                          </Group>
                          <Text className={classes.activityTimestamp}>
                            {new Date(event.at).toLocaleString()} • {event.durationLabel}
                          </Text>
                        </Stack>
                        <Group gap={8} align="center">
                          <Text className={classes.activityKind}>{event.kind.replace(/_/g, ' ')}</Text>
                          <StatusSignal meta={runSignalMeta(event.status)} mode="compact" withTooltip={false} />
                        </Group>
                      </Group>
                    </button>
                  ))}
                  {activityPreview.length === 0 ? (
                    <Text size="sm" c="dimmed">
                      No history events yet.
                    </Text>
                  ) : null}
                </Stack>
              </Card>
            </Stack>

            <Stack gap="lg" className={classes.overviewRail}>
              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.utilityRailCard} ${classes.utilityCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm">
                  <Text className={classes.sectionTitle}>Inventory snapshot</Text>
                  <Button
                    size="xs"
                    variant="light"
                    onClick={() =>
                      queueCommand('Refresh inventory', {
                        type: 'one_off',
                        priority: 20,
                        payload: { op: 'preflight_summary', source: 'device_detail.manual' },
                      })
                    }
                    loading={actionLoading === 'Refresh inventory'}
                  >
                    Refresh
                  </Button>
                </Group>
                <SimpleGrid cols={2} spacing="sm">
                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Software</Text>
                    <Text className={classes.metricValue}>{inventorySummary.softwareTotal}</Text>
                  </Box>
                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Winget</Text>
                    <Text className={classes.metricValue}>
                      {inventorySummary.wingetAvailable ? 'Available' : 'Unavailable'}
                    </Text>
                  </Box>
                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Active adapters</Text>
                    <Text className={classes.metricValue}>
                      {inventorySummary.activeAdapters}/{inventorySummary.totalAdapters}
                    </Text>
                  </Box>
                  <Box className={`${classes.metricCell} ${workspaceClasses.metricCard}`}>
                    <Text className={classes.metricLabel}>Primary interface</Text>
                    <Text className={classes.metricValue}>{inventorySummary.primaryInterface ?? '—'}</Text>
                  </Box>
                </SimpleGrid>
                {inventoryNotes.length > 0 ? (
                  <Stack gap={4} mt="sm">
                    {inventoryNotes.map((note) => (
                      <Text key={note} c="gray.7" fz={12}>
                        {note}
                      </Text>
                    ))}
                  </Stack>
                ) : null}
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.utilityRailCard} ${classes.patchStatusCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm" align="flex-start">
                  <Box>
                    <Text className={classes.sectionTitle}>Patch posture</Text>
                    <Text size="xs" c="dimmed">
                      Device-level cached patch state and recent activity.
                    </Text>
                  </Box>
                  <Badge variant="light" color={updateStatusSummary.tone}>
                    {updateStatusSummary.label}
                  </Badge>
                </Group>
                <div className={classes.patchStatusBand}>
                  <div>
                    <Text className={classes.patchBandLabel}>Pending offers</Text>
                    <Text className={classes.patchBandValue}>{allUpdateOffers.length}</Text>
                  </div>
                  <div>
                    <Text className={classes.patchBandLabel}>winget</Text>
                    <Text className={classes.patchBandValue}>{updateOfferBreakdown.winget}</Text>
                  </div>
                  <div>
                    <Text className={classes.patchBandLabel}>Windows Update</Text>
                    <Text className={classes.patchBandValue}>{updateOfferBreakdown.windowsUpdate}</Text>
                  </div>
                  <div>
                    <Text className={classes.patchBandLabel}>Reboot flags</Text>
                    <Text className={classes.patchBandValue}>{updateOfferBreakdown.reboot}</Text>
                  </div>
                </div>
                <Text size="sm" className={classes.patchNarrative}>
                  {updateStatusSummary.hint}
                </Text>
                <Group justify="space-between" align="center" mt="md">
                  <Text size="xs" c="dimmed">
                    {latestUpdateCommand
                      ? `Latest: ${commandKindLabel(latestUpdateCommand)}`
                      : 'No update command history yet.'}
                  </Text>
                  <Button size="compact-sm" variant="light" onClick={() => setActiveTab('updates')}>
                    Open Updates
                  </Button>
                </Group>
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.utilityRailCard} ${classes.motionReveal}`}>
                <Text className={classes.sectionTitle} mb="sm">
                  Device profile
                </Text>
                <SimpleGrid cols={2} spacing="sm" className={classes.profileGrid}>
                  <Box className={`${classes.metricCell} ${classes.sweepMetricCell}`}>
                    <Text className={classes.metricLabel}>Device key</Text>
                    <Text className={classes.metricValue}>{device?.device_key ?? '—'}</Text>
                  </Box>
                  <Box className={`${classes.metricCell} ${classes.sweepMetricCell}`}>
                    <Text className={classes.metricLabel}>Platform</Text>
                    <Text className={classes.metricValue}>
                      {device?.os ?? '—'} {device?.os_version ?? ''}
                    </Text>
                  </Box>
                  <Box className={`${classes.metricCell} ${classes.sweepMetricCell}`}>
                    <Text className={classes.metricLabel}>Architecture</Text>
                    <Text className={classes.metricValue}>{device?.arch ?? '—'}</Text>
                  </Box>
                  <Box className={`${classes.metricCell} ${classes.sweepMetricCell}`}>
                    <Text className={classes.metricLabel}>Agent version</Text>
                    <Text className={classes.metricValue}>{device?.agent_version ?? '—'}</Text>
                  </Box>
                </SimpleGrid>
                <Divider my="sm" />
                <Text className={classes.metricLabel}>Tags</Text>
                <Group gap="xs" mt={6}>
                  {tags.length === 0 ? (
                    <Text c="dimmed" fz={13}>
                      No tags
                    </Text>
                  ) : (
                    tags.map((t) => (
                      <Badge key={t} className={classes.tagChip} variant="light">
                        {t}
                      </Badge>
                    ))
                  )}
                </Group>
              </Card>

            </Stack>
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="updates" pt="md">
          <div className={classes.updatesLayout}>
            <Stack gap="lg" className={classes.updatesMain}>
              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.updatesHeroCard} ${classes.motionReveal}`}>
                <Group justify="space-between" align="flex-start" mb="md">
                  <Stack gap={4}>
                    <Text className={classes.sectionTitle}>Patch lane</Text>
                    <Text size="sm" c="dimmed">
                      Run scans, choose update sources, and queue installs without crowding the device overview.
                    </Text>
                  </Stack>
                  <Badge variant="light" color={updateStatusSummary.tone}>
                    {updateStatusSummary.label}
                  </Badge>
                </Group>

                <div className={classes.patchConsoleBand}>
                  <div className={classes.patchConsoleCell}>
                    <Text className={classes.patchBandLabel}>Sources</Text>
                    <Group gap="md" mt={8}>
                      <Checkbox
                        label="winget"
                        checked={updateUseWinget}
                        onChange={(event) => setUpdateUseWinget(event.currentTarget.checked)}
                      />
                      <Checkbox
                        label="Windows Update"
                        checked={updateUseWindowsUpdate}
                        onChange={(event) => setUpdateUseWindowsUpdate(event.currentTarget.checked)}
                      />
                    </Group>
                  </div>
                  <div className={classes.patchConsoleCell}>
                    <Text className={classes.patchBandLabel}>Classifications</Text>
                    <Group gap="md" mt={8}>
                      <Checkbox
                        label="Security"
                        checked={updateUseSecurity}
                        onChange={(event) => setUpdateUseSecurity(event.currentTarget.checked)}
                      />
                      <Checkbox
                        label="Quality"
                        checked={updateUseQuality}
                        onChange={(event) => setUpdateUseQuality(event.currentTarget.checked)}
                      />
                    </Group>
                  </div>
                </div>

                <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm" mt="md">
                  <Select
                    label="Reboot policy"
                    value={updateRebootPolicy}
                    onChange={(value) =>
                      setUpdateRebootPolicy((value as 'defer' | 'allow') || 'defer')
                    }
                    data={[
                      { value: 'defer', label: 'Defer reboot' },
                      { value: 'allow', label: 'Allow reboot' },
                    ]}
                  />
                  <TextInput
                    label="Reason"
                    value={updateReason}
                    onChange={(event) => setUpdateReason(event.currentTarget.value)}
                    placeholder="Change ticket, maintenance note, or operator context"
                  />
                </SimpleGrid>

                <Group mt="md" gap="sm">
                  <Button
                    color="teal"
                    onClick={() => handleQueueUpdateAction('scan')}
                    loading={actionLoading === 'Scan updates'}
                    disabled={updateActionDisabled}
                  >
                    Scan updates
                  </Button>
                  <Button
                    color="orange"
                    onClick={() => handleQueueUpdateAction('install')}
                    loading={actionLoading === 'Install updates'}
                    disabled={updateActionDisabled}
                  >
                    Queue install
                  </Button>
                  <Button
                    variant="light"
                    onClick={() =>
                      queueCommand('Refresh inventory', {
                        type: 'one_off',
                        priority: 20,
                        payload: { op: 'preflight_summary', source: 'device_detail.manual' },
                      })
                    }
                    loading={actionLoading === 'Refresh inventory'}
                  >
                    Refresh inventory context
                  </Button>
                </Group>

              {updateActionDisabled ? (
                <Text size="xs" c="dimmed" mt="sm">
                  Select at least one source and one Windows Update classification.
                </Text>
              ) : null}
            </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm">
                  <Stack gap={2}>
                    <Text className={classes.sectionTitle}>Detected offers</Text>
                    <Text size="xs" c="dimmed">
                      Cached offers found on this device. Ownership shows whether Baseliner already governs the application.
                    </Text>
                    {updateOwnershipContextState === 'loading' ? (
                      <Text size="xs" c="dimmed" className={classes.updateContextNote}>
                        Resolving Software Library ownership for winget offers.
                      </Text>
                    ) : null}
                    {updateOwnershipContextState === 'unavailable' ? (
                      <Text size="xs" c="orange.7" className={classes.updateContextNote}>
                        Software Library ownership is unavailable right now. Unresolved winget offers are shown as context unavailable instead of ad hoc.
                      </Text>
                    ) : null}
                  </Stack>
                  <Stack gap={4} align="flex-end">
                    <Badge variant="light" color="gray">
                      {allUpdateOffers.length} total
                    </Badge>
                    {allUpdateOffers.length > updateOffers.length ? (
                      <Text size="xs" c="dimmed">
                        Showing {updateOffers.length} of {allUpdateOffers.length}
                      </Text>
                    ) : allUpdateOffers.length > 0 ? (
                      <Text size="xs" c="dimmed">
                        Showing all {updateOffers.length}
                      </Text>
                    ) : null}
                  </Stack>
                </Group>
                <Table verticalSpacing="sm" highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Source</Table.Th>
                      <Table.Th>Offer</Table.Th>
                      <Table.Th>Ownership</Table.Th>
                      <Table.Th>Freshness</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Reboot</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {updateOffers.length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={5}>
                          <Text size="sm" c="dimmed">
                            No update offers cached yet. Run a device scan from this tab.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ) : (
                      updateOffers.map(({ offer, freshness, ownership, links }) => (
                        <Table.Tr key={offer.id}>
                          <Table.Td>
                            <Badge
                              variant="light"
                              color={offer.source === 'windows_update' ? 'blue' : 'grape'}
                            >
                              {offer.source === 'windows_update' ? 'Windows Update' : 'winget'}
                            </Badge>
                          </Table.Td>
                          <Table.Td>
                            <Text fw={700}>{offer.title}</Text>
                            <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                              {offer.current_version && offer.available_version
                                ? `${offer.current_version} -> ${offer.available_version}`
                                : offer.current_version
                                  ? `Current ${offer.current_version}`
                                  : offer.available_version
                                    ? `Available ${offer.available_version}`
                                    : 'Version data not reported'}
                              {offer.classification ? ` • ${offer.classification}` : ''}
                              {offer.kb_ids.length > 0 ? ` • ${offer.kb_ids.join(', ')}` : ''}
                            </Text>
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={4} align="flex-start">
                              <Badge variant="light" color={ownership.tone}>
                                {ownership.label}
                              </Badge>
                              <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                                {ownership.detail}
                              </Text>
                              {links.libraryHref || links.policyHref ? (
                                <Group gap="xs">
                                  {links.libraryHref ? (
                                    <Anchor size="xs" component={Link} to={links.libraryHref}>
                                      Library item
                                    </Anchor>
                                  ) : null}
                                  {links.policyHref ? (
                                    <Anchor size="xs" component={Link} to={links.policyHref}>
                                      Policy
                                    </Anchor>
                                  ) : null}
                                </Group>
                              ) : null}
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={4} align="flex-start">
                              <Badge variant="light" color={freshness.tone}>
                                {freshness.label}
                              </Badge>
                              <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                                {freshness.detail}
                              </Text>
                            </Stack>
                          </Table.Td>
                          <Table.Td style={{ textAlign: 'right' }}>
                            <Badge variant="light" color={offer.reboot_required ? 'orange' : 'gray'}>
                              {offer.reboot_required ? 'Required' : 'No'}
                            </Badge>
                          </Table.Td>
                        </Table.Tr>
                      ))
                    )}
                  </Table.Tbody>
                </Table>
                {hasUpdateOfferOverflow ? (
                  <Group justify="space-between" align="center" mt="sm">
                    <Text size="xs" c="dimmed">
                      {showAllUpdateOffers
                        ? `Showing all ${updateOffers.length} cached offers.`
                        : `Showing the first ${updateOffers.length} offers. Expand to inspect the full cached set.`}
                    </Text>
                    <Button
                      size="compact-xs"
                      variant="subtle"
                      onClick={() => setShowAllUpdateOffers((current) => !current)}
                    >
                      {showAllUpdateOffers ? 'Show fewer' : `Show all ${allUpdateOffers.length}`}
                    </Button>
                  </Group>
                ) : null}
              </Card>
            </Stack>

            <Stack gap="lg" className={classes.updatesRail}>
              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.utilityRailCard} ${classes.patchStatusCard} ${classes.motionReveal}`}>
                <Text className={classes.sectionTitle} mb="sm">
                  Patch snapshot
                </Text>
                <div className={classes.patchStatusBand}>
                  <div>
                    <Text className={classes.patchBandLabel}>Posture</Text>
                    <Text className={classes.patchBandValue}>{updateStatusSummary.label}</Text>
                  </div>
                  <div>
                    <Text className={classes.patchBandLabel}>Policy managed</Text>
                    <Text className={classes.patchBandValue}>{updateOwnershipBreakdown.managedByPolicy}</Text>
                  </div>
                  <div>
                    <Text className={classes.patchBandLabel}>Library only</Text>
                    <Text className={classes.patchBandValue}>{updateOwnershipBreakdown.libraryManaged}</Text>
                  </div>
                  <div>
                    <Text className={classes.patchBandLabel}>Stale offers</Text>
                    <Text className={classes.patchBandValue}>{updateOwnershipBreakdown.stale}</Text>
                  </div>
                </div>
                <Text size="sm" className={classes.patchNarrative}>
                  {updateStatusSummary.hint}
                </Text>
                <Stack gap={4} mt="sm">
                  {updateOwnershipBreakdown.contextUnavailable > 0 ? (
                    <Text size="xs" c="orange.7">
                      Ownership context unavailable for {updateOwnershipBreakdown.contextUnavailable} winget offer(s).
                    </Text>
                  ) : updateOwnershipBreakdown.pendingContext > 0 ? (
                    <Text size="xs" c="dimmed">
                      Resolving ownership for {updateOwnershipBreakdown.pendingContext} winget offer(s).
                    </Text>
                  ) : null}
                  <Text size="xs" c="dimmed">
                    {newestOfferDetectedAt
                      ? `Newest cached offer ${relativeTimeLabel(newestOfferDetectedAt)}`
                      : 'No cached offer age yet.'}
                  </Text>
                  {oldestOfferDetectedAt ? (
                    <Text size="xs" c="dimmed">
                      Oldest cached offer {relativeTimeLabel(oldestOfferDetectedAt)} ({formatTimestampLabel(oldestOfferDetectedAt)})
                    </Text>
                  ) : null}
                </Stack>
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.utilityRailCard} ${classes.motionReveal}`}>
                <Group justify="space-between" mb="sm">
                  <Text className={classes.sectionTitle}>Recent update activity</Text>
                  <Badge variant="light" color="gray">
                    {recentUpdateCommands.length}
                  </Badge>
                </Group>
                <Stack gap="xs">
                  {recentUpdateCommands.length === 0 ? (
                    <Text size="sm" c="dimmed">
                      No update commands have run on this device yet.
                    </Text>
                  ) : (
                    recentUpdateCommands.map((cmd) => (
                      (() => {
                        const failureTail = extractCommandFailureTail(cmd)
                        return (
                          <button
                            key={cmd.id}
                            type="button"
                            className={classes.patchEventRow}
                            onClick={() => openCommandModal(cmd.id, 'Recent update activity')}
                          >
                            <Group justify="space-between" align="flex-start" wrap="nowrap">
                              <Stack gap={2}>
                                <Text size="sm" fw={700}>
                                  {commandKindLabel(cmd)}
                                </Text>
                                <Text size="xs" c="dimmed">
                                  {cmd.last_progress_message ||
                                    (cmd.completed_at
                                      ? new Date(cmd.completed_at).toLocaleString()
                                      : new Date(cmd.created_at || '').toLocaleString())}
                                </Text>
                                {failureTail.length > 0 ? (
                                  <Stack gap={2} mt={2}>
                                    {failureTail.map((line, index) => (
                                      <Text
                                        key={`${cmd.id}-failure-tail-${index}`}
                                        size="xs"
                                        c="red.7"
                                        className={classes.patchEventErrorLine}
                                      >
                                        {line}
                                      </Text>
                                    ))}
                                  </Stack>
                                ) : null}
                              </Stack>
                              <Badge variant="light" color={updateStatusTone(String(cmd.progress_state ?? cmd.status))}>
                                {String(cmd.progress_state ?? cmd.status).replace(/_/g, ' ')}
                              </Badge>
                            </Group>
                          </button>
                        )
                      })()
                    ))
                  )}
                </Stack>
              </Card>

              <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.utilityRailCard} ${classes.motionReveal}`}>
                <Text className={classes.sectionTitle} mb="sm">
                  Operator notes
                </Text>
                <Stack gap={6}>
                  <Text size="sm" c="dimmed">
                    Use this tab for device-specific intervention. Tenant-wide defaults and schedules still live under Ops.
                  </Text>
                  <Text size="sm" c="dimmed">
                    Re-scan before installing when stale offers are present or the endpoint has been idle.
                  </Text>
                </Stack>
              </Card>
            </Stack>
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="inventory" pt="md">
          <Stack gap="lg">
            <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
              <Group justify="space-between" mb="sm" align="flex-start">
                <Stack gap={2}>
                  <Text className={classes.sectionTitle}>Applications</Text>
                  <Text size="xs" c="dimmed">
                    Installed state, pending updates, ownership, and maintenance intent in one place.
                  </Text>
                </Stack>
                <Group gap="xs">
                  <Badge variant="light" color="gray">
                    {applicationWorkflowSummary.total} apps
                  </Badge>
                  <Badge variant="light" color="yellow">
                    {applicationWorkflowSummary.updatesAvailable} with updates
                  </Badge>
                  <Badge variant="light" color="olive">
                    {applicationWorkflowSummary.managedByPolicy} managed
                  </Badge>
                </Group>
              </Group>
              <TextInput
                placeholder="Filter applications by name, publisher, ownership, or maintenance..."
                value={applicationSearch}
                onChange={(event) => {
                  setApplicationSearch(event.currentTarget.value)
                  setShowAllApplications(false)
                }}
                size="xs"
                mb="sm"
              />
              {hasApplicationOverflow ? (
                <Text size="xs" c="dimmed" mb="sm">
                  Showing the first {visibleApplicationWorkflowRows.length} of {filteredApplicationWorkflowRows.length} applications. Use search or expand the full list if you need the rest.
                </Text>
              ) : null}
              <Table verticalSpacing="sm" highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Application</Table.Th>
                    <Table.Th>Update state</Table.Th>
                    <Table.Th>Ownership</Table.Th>
                    <Table.Th>Maintenance</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {visibleApplicationWorkflowRows.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={4}>
                        <Text size="sm" c="dimmed">
                          {applicationWorkflowRows.length === 0
                            ? 'No application data yet. Refresh inventory and run an update scan to populate this view.'
                            : 'No applications match the current filter.'}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : (
                    visibleApplicationWorkflowRows.map((row) => (
                      <Table.Tr key={row.key}>
                        <Table.Td>
                          <Stack gap={4} align="flex-start">
                            <Text fw={700}>{row.name}</Text>
                            <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                              {row.installedVersion ? `Installed ${row.installedVersion}` : 'Installed version unknown'}
                              {row.availableVersion ? ` -> ${row.availableVersion}` : ''}
                              {row.publisher ? ` • ${row.publisher}` : ''}
                              {row.installDate ? ` • installed ${row.installDate}` : ''}
                            </Text>
                          </Stack>
                        </Table.Td>
                        <Table.Td>
                          <Stack gap={4} align="flex-start">
                            <Badge variant="light" color={row.hasUpdateOffer ? 'yellow' : 'gray'}>
                              {row.hasUpdateOffer ? 'Update available' : 'No cached update'}
                            </Badge>
                            <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                              {row.hasInventory
                                ? 'Installed state comes from the latest inventory snapshot.'
                                : 'This row is derived from cached update offers only.'}
                            </Text>
                          </Stack>
                        </Table.Td>
                        <Table.Td>
                          <Stack gap={4} align="flex-start">
                            <Badge variant="light" color={row.ownership.tone}>
                              {row.ownership.label}
                            </Badge>
                            <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                              {row.ownership.detail}
                            </Text>
                            {row.links.libraryHref || row.links.policyHref ? (
                              <Group gap="xs">
                                {row.links.libraryHref ? (
                                  <Anchor size="xs" component={Link} to={row.links.libraryHref}>
                                    Library item
                                  </Anchor>
                                ) : null}
                                {row.links.policyHref ? (
                                  <Anchor size="xs" component={Link} to={row.links.policyHref}>
                                    Policy
                                  </Anchor>
                                ) : null}
                              </Group>
                            ) : null}
                          </Stack>
                        </Table.Td>
                        <Table.Td>
                          <Stack gap={4} align="flex-start">
                            <Text fw={600} size="sm">
                              {row.maintenanceLabel}
                            </Text>
                            <Text size="xs" c="dimmed" className={classes.offerMetaText}>
                              {row.maintenanceDetail}
                            </Text>
                          </Stack>
                        </Table.Td>
                      </Table.Tr>
                    ))
                  )}
                </Table.Tbody>
              </Table>
              {hasApplicationOverflow ? (
                <Group justify="space-between" align="center" mt="sm">
                  <Text size="xs" c="dimmed">
                    {showAllApplications
                      ? `Showing all ${visibleApplicationWorkflowRows.length} application rows.`
                      : `Showing the first ${visibleApplicationWorkflowRows.length} application rows. Expand to inspect the full inventory.`}
                  </Text>
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    onClick={() => setShowAllApplications((current) => !current)}
                  >
                    {showAllApplications
                      ? 'Show fewer'
                      : `Show all ${filteredApplicationWorkflowRows.length}`}
                  </Button>
                </Group>
              ) : null}
            </Card>

            <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
              <Group justify="space-between" mb="sm">
                <Stack gap={2}>
                  <Text className={classes.sectionTitle}>Diagnostics</Text>
                  <Text size="xs" c="dimmed">
                    Raw preflight snapshot — software list, network adapters, winget readiness.
                  </Text>
                </Stack>
                <Button
                  size="xs"
                  onClick={() =>
                    queueCommand('Refresh inventory', {
                      type: 'one_off',
                      priority: 20,
                      payload: { op: 'preflight_summary', source: 'device_detail.manual' },
                    })
                  }
                  loading={actionLoading === 'Refresh inventory'}
                >
                  Refresh
                </Button>
              </Group>

              {!latestPreflightCommand ? (
                <Text c="dimmed" fz={13}>
                  No snapshot yet. Run "Refresh" to collect preflight data.
                </Text>
              ) : latestPreflightDetailQuery.isLoading ? (
                <Group gap="xs">
                  <Loader size="xs" />
                  <Text c="dimmed" fz={13}>
                    Loading snapshot…
                  </Text>
                </Group>
              ) : preflightParsed.parsed ? (
                <PreflightReportViewer
                  data={preflightParsed.parsed as any}
                  rawJson={preflightParsed.rawJson}
                />
              ) : (
                <Stack gap="xs">
                  <Text c="dimmed" fz={13}>
                    Snapshot command exists but has no parseable JSON payload.
                  </Text>
                  <Text fz={12} c="dimmed">
                    Command: {latestPreflightCommand.id}
                  </Text>
                </Stack>
              )}
            </Card>
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="policies" pt="md">
          <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
            <Group justify="space-between" mb="sm">
              <Text className={classes.sectionTitle}>Assignments</Text>
              <Text c="dimmed" fz={12}>
                {assignments.length} total
              </Text>
            </Group>

            <Table verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Policy</Table.Th>
                  <Table.Th>Mode</Table.Th>
                  <Table.Th>Priority</Table.Th>
                  <Table.Th style={{ textAlign: 'right' }}>Status</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {assignments.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={4}>
                      <Text c="dimmed" fz={13}>
                        No assignments
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ) : (
                  assignments.map((a) => (
                    <Table.Tr key={a.assignment_id}>
                      <Table.Td>
                        <Text fw={700}>{a.policy_name}</Text>
                      </Table.Td>
                      <Table.Td>{a.mode}</Table.Td>
                      <Table.Td>{a.priority}</Table.Td>
                      <Table.Td style={{ textAlign: 'right' }}>
                        <Text className={classes.statusCell}>
                          <span
                            className={classes.statusDot}
                            style={{ background: `var(--mantine-color-${a.is_active ? 'olive' : 'gray'}-5)` }}
                          />
                          {a.is_active ? 'ACTIVE' : 'INACTIVE'}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </Table>
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="history" pt="md">
          <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.historyCard} ${classes.motionReveal}`}>
            <Group justify="space-between" mb="sm">
              <Stack gap={2}>
                <Text className={classes.sectionTitle}>Device history</Text>
                <Text size="xs" c="dimmed">
                  Select a row to open run or command details.
                </Text>
              </Stack>
              <Group gap={8} className={classes.historyFilters}>
                <Button
                  size="xs"
                  variant={historyFilter === 'all' ? 'filled' : 'light'}
                  className={classes.historyFilterButton}
                  onClick={() => setHistoryFilter('all')}
                >
                  All
                </Button>
                <Button
                  size="xs"
                  variant={historyFilter === 'runs' ? 'filled' : 'light'}
                  className={classes.historyFilterButton}
                  onClick={() => setHistoryFilter('runs')}
                >
                  Runs
                </Button>
                <Button
                  size="xs"
                  variant={historyFilter === 'commands' ? 'filled' : 'light'}
                  className={classes.historyFilterButton}
                  onClick={() => setHistoryFilter('commands')}
                >
                  Commands
                </Button>
              </Group>
            </Group>

            <ScrollArea h={460}>
              <Table verticalSpacing="sm" highlightOnHover className={classes.historyTable}>
                <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Time</Table.Th>
                      <Table.Th>Source</Table.Th>
                      <Table.Th>Kind</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Summary</Table.Th>
                      <Table.Th>Duration</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Details</Table.Th>
                    </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {timeline.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={7}>
                        <Text c="dimmed" fz={13}>
                          No history events yet.
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : (
                    timeline.map((event) => (
                      <Table.Tr
                        key={`${event.source}-${event.id}`}
                        data-source={event.source}
                        data-active={
                          (event.source === 'run' && selectedRunId === event.id) ||
                          (event.source === 'command' && selectedCommandId === event.id)
                            ? 'true'
                            : 'false'
                        }
                        className={
                          event.source === 'run' && selectedRunId === event.id
                            ? `${classes.timelineRow} ${classes.timelineRowActive}`
                            : event.source === 'command' && selectedCommandId === event.id
                              ? `${classes.timelineRow} ${classes.timelineRowActive}`
                              : classes.timelineRow
                        }
                        onClick={() => {
                          if (event.source === 'run') {
                            setSelectedRunId(event.id)
                          } else {
                            openCommandModal(event.id, 'History')
                          }
                        }}
                        onKeyDown={(eventKey) => {
                          if (eventKey.key === 'Enter' || eventKey.key === ' ') {
                            eventKey.preventDefault()
                            if (event.source === 'run') {
                              setSelectedRunId(event.id)
                            } else {
                              openCommandModal(event.id, 'History')
                            }
                          }
                        }}
                        tabIndex={0}
                        role="button"
                      >
                        <Table.Td className={classes.timelineTime}>{new Date(event.at).toLocaleString()}</Table.Td>
                        <Table.Td>
                          <Text className={classes.activityMeta}>{event.source.toUpperCase()}</Text>
                        </Table.Td>
                        <Table.Td>{event.kind}</Table.Td>
                        <Table.Td>
                          <StatusSignal meta={runSignalMeta(event.status)} mode="compact" withTooltip={false} />
                        </Table.Td>
                        <Table.Td>{event.summary || '—'}</Table.Td>
                        <Table.Td>{event.durationLabel}</Table.Td>
                        <Table.Td style={{ textAlign: 'right' }}>
                          <Button
                            size="compact-xs"
                            variant="subtle"
                            onClick={(clickEvent) => {
                              clickEvent.stopPropagation()
                              if (event.source === 'run') {
                                setSelectedRunId(event.id)
                              } else {
                                openCommandModal(event.id, 'History')
                              }
                            }}
                          >
                            {event.source === 'run' ? 'Open run' : 'Open command'}
                          </Button>
                        </Table.Td>
                      </Table.Tr>
                    ))
                  )}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="raw" pt="md">
          <Card withBorder radius="lg" className={`${classes.surfaceCard} ${workspaceClasses.panelCard} ${classes.motionReveal}`}>
            <Text className={classes.sectionTitle}>Device Debug (Raw)</Text>
            <Text c="dimmed" mb="sm">
              This page uses GET /api/v1/admin/devices/{deviceId}/debug
            </Text>

            <Text fw={700}>Summary</Text>
            <pre className={classes.rawPre}>{JSON.stringify(device ?? null, null, 2)}</pre>

            <Text fw={700}>Assignments</Text>
            <pre className={classes.rawPre}>{JSON.stringify(data?.assignments ?? [], null, 2)}</pre>

            <Text fw={700}>Effective policy</Text>
            <pre className={classes.rawPre}>{JSON.stringify(data?.effective_policy ?? null, null, 2)}</pre>

            <Text fw={700}>Last run</Text>
            <pre className={classes.rawPre}>{JSON.stringify(data?.last_run ?? null, null, 2)}</pre>

            <Text fw={700}>Last run items</Text>
            <pre className={classes.rawPre}>{JSON.stringify(data?.last_run_items ?? [], null, 2)}</pre>
          </Card>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
