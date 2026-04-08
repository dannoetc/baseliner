import { DeviceUpdateOfferRecord, CommandRecord } from '../../lib/adminApi'
import { SoftwareLibraryListItem } from '../../lib/api'

export type DetailTab = 'overview' | 'updates' | 'inventory' | 'policies' | 'history' | 'raw'
export type DetailQueryState = {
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
    if (typeof first === 'object' && !Array.isArray(first)) {
      return { parsed: first as Record<string, unknown>, rawJson: trimmed }
    }
    return { parsed: null, rawJson: trimmed }
  } catch {
    return { parsed: null, rawJson: trimmed }
  }
}

export function commandKindLabel(command: CommandRecord): string {
  if (command.type === 'force_full_sweep') return 'Force full sweep'
  if (command.type === 'run_library_script') return 'Run script'
  if (command.type === 'agent_update') return 'Agent upgrade'
  if (command.type === 'one_off') {
    const op = typeof command.payload?.op === 'string' ? command.payload.op.trim() : ''
    if (op === 'preflight_summary') return 'Refresh inventory'
    if (op === 'collect_diagnostics') return 'Collect diagnostics'
    if (op === 'update_scan') return 'Update scan'
    return op || 'One-off action'
  }
  return String(command.type ?? 'command')
}

export function summarizeCommand(command: CommandRecord): string {
  if (command.type === 'run_library_script') {
    const scriptId = (command.payload as any)?.script_id || 'unknown'
    return `script:${scriptId}`
  }
  if (command.type === 'agent_update') {
    const version = (command.payload as any)?.version || 'unknown'
    return `Upgrade agent to ${version}`
  }
  return commandKindLabel(command)
}

export function resolvePolicyResultsSource(data: any) {
  const items = Array.isArray(data?.last_policy_run_items) ? data.last_policy_run_items : 
                Array.isArray(data?.last_run_items) ? data.last_run_items : []
  return {
    runStatus: data?.last_policy_run?.status ?? data?.last_run?.status ?? null,
    items
  }
}

export function buildPolicyResultsEmptyState(args: { lastRunStatus?: string | null, effectivePolicyName: string, hasAssignments: boolean }) {
    if (args.lastRunStatus) {
        return {
            title: 'No per-policy results were reported by the latest run.',
            detail: `Effective policy: ${args.effectivePolicyName}. Latest run is run ${args.lastRunStatus}. Run a manual sweep if itemized policy evidence is expected.`
        }
    }
    return {
        title: 'No per-policy results have been reported for this device yet.',
        detail: `Effective policy: ${args.effectivePolicyName}. Wait for the next device run or trigger a manual sweep to populate policy evidence.`
    }
}

export function classifyUpdateOfferFreshness(detectedAt: string | null, now?: number) {
    if (!detectedAt) return { state: 'unknown', label: 'Unknown', tone: 'gray', detail: '' }
    const ts = new Date(detectedAt).getTime()
    const n = now ?? Date.now()
    const diff = n - ts
    const hours = diff / (1000 * 60 * 60)
    
    if (hours < 24) return { state: 'fresh', label: 'Fresh', tone: 'olive', detail: 'Detected recently.' }
    if (hours < 72) return { state: 'aging', label: 'Aging', tone: 'yellow', detail: 'Detected within 3 days.' }
    return { state: 'stale', label: 'Stale', tone: 'orange', detail: 'Detected over 3 days ago.' }
}

export function extractPolicyManagedWingetPackageIds(doc: any) {
    const ids = new Set<string>()
    const resources = Array.isArray(doc?.resources) ? doc.resources : []
    for (const r of resources) {
        if (r.type === 'winget.package') {
            const pid = r.package_id || r.packageId
            if (pid) ids.add(String(pid).toLowerCase())
        }
    }
    return ids
}

export function buildSoftwareLibraryLookup(items: SoftwareLibraryListItem[]) {
    const byWingetId = new Map<string, SoftwareLibraryListItem>()
    const byName = new Map<string, SoftwareLibraryListItem>()
    for (const item of items) {
        if (item.winget_id) byWingetId.set(item.winget_id.toLowerCase(), item)
        if (item.name) byName.set(item.name.toLowerCase(), item)
    }
    return { byWingetId, byName }
}

export function buildSoftwareLibraryItemHref(item: SoftwareLibraryListItem) {
    return `/library?tab=software&softwareId=${item.id}&softwareScope=${item.scope || 'all'}`
}

export function buildPolicyResourceHref(args: { policyId: string, resourceId: string | null, policyName?: string }) {
    if (args.resourceId) return `/policies/${args.policyId}?resourceId=${args.resourceId}`
    return `/policies/${args.policyId}`
}

export function buildEffectivePolicyResourceLookup(eff: any) {
    const byWingetId = new Map<string, { policyId: string, resourceId: string }>()
    const resources = Array.isArray(eff?.compile?.resources) ? eff.compile.resources : []
    for (const r of resources) {
        if (r.key?.type === 'winget.package' && r.key?.id) {
            byWingetId.set(String(r.key.id).toLowerCase(), {
                policyId: r.source?.policy_id,
                resourceId: r.effective_resource?.resource_id
            })
        }
    }
    const fallbackSource = Array.isArray(eff?.sources) && eff.sources.length > 0 ? eff.sources[0] : null
    const fallback = fallbackSource ? { policyId: fallbackSource.policy_id, policyName: fallbackSource.policy_name, resourceId: null } : null
    return { byWingetId, fallback }
}

export function resolveOfferOwnershipLinks(offer: DeviceUpdateOfferRecord, ownership: any, byId: Map<string, any>, lookup: any, policyLookup: any) {
    let libraryHref = null
    let policyHref = null
    
    if (ownership.state === 'managed_by_policy' || ownership.state === 'library_managed') {
        const item = offer.ownership_library_item_id ? byId.get(offer.ownership_library_item_id) : null
        if (item) libraryHref = buildSoftwareLibraryItemHref(item)
        
        const pol = offer.update_key ? policyLookup.byWingetId.get(offer.update_key.toLowerCase()) : null
        if (pol) {
            policyHref = buildPolicyResourceHref(pol)
        } else if (policyLookup.fallback) {
            policyHref = buildPolicyResourceHref(policyLookup.fallback)
        }
    }
    return { libraryHref, policyHref }
}

export function resolveUpdateOfferOwnership(offer: DeviceUpdateOfferRecord, managedIds: Set<string>, libraryLookup: any, contextState: string = 'ready') {
    if (offer.source === 'windows_update') return { state: 'windows_update', label: 'Windows Update', tone: 'blue', detail: 'Managed by OS.' }
    
    const wingetId = offer.update_key?.toLowerCase()
    if (wingetId && managedIds.has(wingetId)) {
        return { state: 'managed_by_policy', label: 'Managed by policy', tone: 'olive', detail: 'Declared in effective policy.' }
    }
    
    if (contextState === 'loading') return { state: 'resolving', label: 'Resolving context', tone: 'gray', detail: '' }
    if (contextState === 'unavailable') {
        if (wingetId && managedIds.has(wingetId)) return { state: 'managed_by_policy', label: 'Managed by policy', tone: 'olive', detail: '' }
        return { state: 'unknown', label: 'Context unavailable', tone: 'gray', detail: '' }
    }

    const libraryItem = wingetId ? libraryLookup.byWingetId.get(wingetId) : null
    if (libraryItem) return { state: 'library_managed', label: 'Library managed', tone: 'teal', detail: 'Available in software library.' }
    
    return { state: 'ad_hoc', label: 'Ad hoc', tone: 'gray', detail: 'Raw offer.' }
}

export function buildApplicationWorkflowRows(args: { inventoryItems: any[], offers: any[], inventoryLookup: any, inventoryContextState: string, softwareLibraryLookup: any, policyLookup: any }) {
    const rows: any[] = []
    const processedNames = new Set<string>()
    
    for (const inv of args.inventoryItems) {
        const name = inv.name || 'Unknown'
        const lowerName = name.toLowerCase()
        const offer = args.offers.find(o => o.offer.title.toLowerCase() === lowerName)
        
        rows.push({
            key: `inv-${name}`,
            name,
            installedVersion: inv.version,
            availableVersion: offer?.offer.available_version || null,
            publisher: inv.publisher,
            installDate: inv.install_date,
            ownership: offer?.ownership || { state: 'observed', label: 'Observed only', tone: 'gray', detail: '' },
            links: offer?.links || {},
            maintenanceLabel: offer?.ownership.label === 'Managed by policy' ? 'Policy-managed' : 'Observed only',
            hasInventory: true,
            hasUpdateOffer: !!offer
        })
        processedNames.add(lowerName)
    }
    
    for (const off of args.offers) {
        if (!processedNames.has(off.offer.title.toLowerCase())) {
            rows.push({
                key: `off-${off.offer.id}`,
                name: off.offer.title,
                installedVersion: off.offer.current_version,
                availableVersion: off.offer.available_version,
                publisher: null,
                installDate: null,
                ownership: off.ownership,
                links: off.links,
                maintenanceLabel: off.ownership.label,
                hasInventory: false,
                hasUpdateOffer: true
            })
        }
    }
    
    return rows
}

export function hasApplicationWorkflowOverflow(rows: any[], query: string) {
    return !query && rows.length > 12
}

export function limitApplicationWorkflowRows(rows: any[], query: string, showAll: boolean) {
    if (showAll || query) return rows
    return rows.slice(0, 12)
}

export function isUpdateHistoryCommand(command: CommandRecord): boolean {
  if (command.type === 'agent_update') return true
  if (command.type === 'one_off') {
    const op = (command.payload as any)?.op
    return op === 'update_scan' || op === 'update_install'
  }
  return false
}

export function mapServerFreshnessToMeta(off: DeviceUpdateOfferRecord) {
    if (!off.freshness_state || off.freshness_age_hours === null) return null
    return { state: off.freshness_state, label: off.freshness_state, tone: 'gray', detail: '' }
}

export function extractCommandFailureTail(command: CommandRecord): string[] {
    if (command.status !== 'failed') return []
    try {
        const out = typeof command.output === 'string' ? JSON.parse(command.output) : command.output
        if (out?.stderr) return out.stderr.split('\n').slice(-3)
    } catch {}
    return command.error ? [command.error] : []
}
