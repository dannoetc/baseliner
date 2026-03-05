import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { notifications } from '@mantine/notifications'
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Card,
  Divider,
  Group,
  Loader,
  Menu,
  Modal,
  ScrollArea,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  rem,
} from '@mantine/core'

import { api } from '../lib/api'
import {
  cancelDeviceCommand,
  enqueueDeviceCommand,
  getDeviceCommand,
  listDeviceCommands,
  retryDeviceCommand,
} from '../lib/adminApi'
import { loadSession } from '../lib/auth'
import PreflightReportViewer from '../components/library/PreflightReportViewer'
import RunLibraryScriptModal from '../components/library/RunLibraryScriptModal'
import RunDetailDrawer from './RunDetailDrawer'
import classes from './DeviceDetailPage.module.css'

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

type CommandRecord = {
  id: string
  type: string
  status: string
  payload?: Record<string, unknown>
  created_at?: string
  leased_at?: string
  completed_at?: string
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

type DetailTab = 'overview' | 'inventory' | 'policies' | 'history' | 'raw'
type DetailQueryState = {
  tab: DetailTab
  historyFilter: 'all' | 'runs' | 'commands'
  runId: string | null
  commandId: string | null
}

const VALID_DETAIL_TABS = new Set<DetailTab>(['overview', 'inventory', 'policies', 'history', 'raw'])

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

function runStatusColor(status?: string | null) {
  const s = String(status ?? '').toLowerCase()
  if (['succeeded', 'success', 'ok', 'passed'].includes(s)) return 'olive'
  if (['failed', 'error'].includes(s)) return 'red'
  if (['running', 'in_progress', 'leased', 'pending'].includes(s)) return 'blue'
  if (['canceled', 'expired'].includes(s)) return 'gray'
  return 'gray'
}

function statusLabel(value?: string | null) {
  const raw = String(value ?? '').trim()
  if (!raw) return 'UNKNOWN'
  return raw.replace(/_/g, ' ').toUpperCase()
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
  const [runScriptOpen, setRunScriptOpen] = useState(false)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  const [historyFilter, setHistoryFilter] = useState<'all' | 'runs' | 'commands'>(
    initialQueryState.historyFilter
  )

  const commandModalOpen = !!selectedCommandId
  const runDrawerOpen = !!selectedRunId

  useEffect(() => {
    const parsed = parseDeviceDetailQueryState(new URLSearchParams(location.search))
    setActiveTab((prev) => (prev !== parsed.tab ? parsed.tab : prev))
    setHistoryFilter((prev) => (prev !== parsed.historyFilter ? parsed.historyFilter : prev))
    setSelectedRunId((prev) => (prev !== parsed.runId ? parsed.runId : prev))
    setSelectedCommandId((prev) => (prev !== parsed.commandId ? parsed.commandId : prev))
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
      activeTab === 'overview' || activeTab === 'inventory' || activeTab === 'history'
        ? 10_000
        : false,
  })

  const commandDetailQuery = useQuery({
    queryKey: ['deviceCommandDetail', tenantId, selectedCommandId],
    enabled: !!tenantId && !!selectedCommandId,
    queryFn: () => getDeviceCommand(tenantId!, selectedCommandId!),
  })

  const runs = (runsQuery.data?.items ?? []) as any[]
  const commands = (commandsQuery.data?.items ?? []) as CommandRecord[]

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
  const title = device?.hostname ?? device?.device_key ?? 'Device'
  const tags = coerceStringArray((device as any)?.tags)
  const assignments = asArray<DeviceAssignment>((data as any)?.assignments)
  const lastRunItems = asArray<DeviceLastRunItem>(data?.last_run_items)

  const effectivePolicyName =
    data?.effective_policy?.policy?.name ??
    data?.effective_policy?.policy_name ??
    data?.effective_policy?.sources?.[0]?.policy_name ??
    '(unknown)'

  const effectivePolicyMode = data?.effective_policy?.mode ?? '—'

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
        kind: String(c.type ?? 'command'),
        summary: String((c.payload as any)?.op ?? (c.payload as any)?.script_id ?? ''),
        durationLabel: durationLabel(c.leased_at, c.completed_at, null),
        raw: c,
      }))

    const merged = [...runEvents, ...commandEvents].filter((e) => !!e.at)
    merged.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())
    if (historyFilter === 'runs') return merged.filter((e) => e.source === 'run')
    if (historyFilter === 'commands') return merged.filter((e) => e.source === 'command')
    return merged
  }, [runs, commands, historyFilter])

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

  const pillStyles = {
    root: {
      paddingTop: rem(6),
      paddingBottom: rem(6),
      paddingLeft: rem(10),
      paddingRight: rem(10),
      borderRadius: rem(10),
      display: 'inline-flex',
      alignItems: 'center',
      justifyContent: 'center',
    },
    label: { lineHeight: 1 },
  } as const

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

  async function handleRetryCommand(commandId: string) {
    if (!tenantId) return
    setActionLoading('Retry command')
    try {
      await retryDeviceCommand(tenantId, commandId)
      notifications.show({ title: 'Retry queued', message: 'Command was retried.', color: 'olive' })
      await commandsQuery.refetch()
      await commandDetailQuery.refetch()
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
      await commandDetailQuery.refetch()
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

      <Modal
        opened={commandModalOpen}
        onClose={() => setSelectedCommandId(null)}
        title="Command detail"
        size="lg"
        centered
      >
        {commandDetailQuery.isLoading ? (
          <Group gap="xs">
            <Loader size="xs" />
            <Text size="sm" c="dimmed">
              Loading command…
            </Text>
          </Group>
        ) : commandDetailQuery.data ? (
          <Stack gap="sm">
            <Group justify="space-between">
              <Text size="sm" fw={600}>
                {commandDetailQuery.data.type}
              </Text>
              <Badge variant="light" color={runStatusColor(commandDetailQuery.data.status)}>
                {statusLabel(commandDetailQuery.data.status)}
              </Badge>
            </Group>
            <Text size="xs" c="dimmed">
              ID: {commandDetailQuery.data.id}
            </Text>
            <Text size="xs" c="dimmed">
              Created: {new Date(commandDetailQuery.data.created_at).toLocaleString()}
            </Text>
            <Divider />
            <Text fw={600} size="sm">
              Payload
            </Text>
            <ScrollArea h={120}>
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
                {JSON.stringify(commandDetailQuery.data.payload ?? {}, null, 2)}
              </pre>
            </ScrollArea>
            <Text fw={600} size="sm">
              Output
            </Text>
            <ScrollArea h={140}>
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{commandDetailQuery.data.output ?? '—'}</pre>
            </ScrollArea>
            <Text fw={600} size="sm">
              Error
            </Text>
            <ScrollArea h={100}>
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{commandDetailQuery.data.error ?? '—'}</pre>
            </ScrollArea>
            <Group justify="flex-end">
              {(commandDetailQuery.data.status === 'failed' || commandDetailQuery.data.status === 'expired') && (
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => void handleRetryCommand(commandDetailQuery.data!.id)}
                  loading={actionLoading === 'Retry command'}
                >
                  Retry
                </Button>
              )}
              {(commandDetailQuery.data.status === 'pending' || commandDetailQuery.data.status === 'leased') && (
                <Button
                  color="red"
                  variant="light"
                  size="xs"
                  onClick={() => void handleCancelCommand(commandDetailQuery.data!.id)}
                  loading={actionLoading === 'Cancel command'}
                >
                  Cancel
                </Button>
              )}
            </Group>
          </Stack>
        ) : (
          <Text c="dimmed" size="sm">
            Command data unavailable.
          </Text>
        )}
      </Modal>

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

      <Group justify="space-between" align="center" className={classes.pageHeader}>
        <Group gap="xs">
          <Text component={Link} to="/devices" fw={700} style={{ textDecoration: 'none' }}>
            Devices
          </Text>
          <Text c="dimmed">›</Text>
          <Text fw={800}>{title}</Text>
        </Group>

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

      <Tabs value={activeTab} onChange={(value) => setActiveTab((value as DetailTab) ?? 'overview')}>
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="inventory">Inventory</Tabs.Tab>
          <Tabs.Tab value="policies">Policies</Tabs.Tab>
          <Tabs.Tab value="history">History</Tabs.Tab>
          <Tabs.Tab value="raw">Raw Data</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="md">
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
            <Stack gap="lg">
              <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
                <Group justify="space-between" align="flex-start">
                  <Box>
                    <Text fw={800} fz={22} lh={1.2}>
                      {title}
                    </Text>
                    <Text c="gray.6" fz={12}>
                      device_key: {device?.device_key ?? '-'}
                    </Text>
                  </Box>

                  <Group gap="xs">
                    <Badge styles={pillStyles} color={health?.offline ? 'gray' : 'olive'} variant="filled">
                      {health ? (health.offline ? 'OFFLINE' : 'ONLINE') : 'UNKNOWN'}
                    </Badge>
                    <Badge
                      styles={pillStyles}
                      color={health?.status === 'ok' ? 'olive' : health?.status === 'warn' ? 'yellow' : 'red'}
                      variant="filled"
                    >
                      {statusLabel(health?.status)}
                    </Badge>
                  </Group>
                </Group>

                <Divider my="sm" />

                <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      OS
                    </Text>
                    <Text fz={13}>
                      {device?.os ?? '-'} {device?.os_version ?? '-'}
                    </Text>
                  </Box>

                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Agent Version
                    </Text>
                    <Text fz={13}>{device?.agent_version ?? '-'}</Text>
                  </Box>

                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Last Seen
                    </Text>
                    <Text fz={13}>{device?.last_seen_at ? new Date(device.last_seen_at).toLocaleString() : '-'}</Text>
                  </Box>

                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Last Run
                    </Text>
                    <Text fz={13}>{data?.last_run?.status ?? '-'}</Text>
                  </Box>
                </SimpleGrid>
              </Card>

              <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
                <Group justify="space-between" mb="sm">
                  <Text fw={800}>Policy results</Text>
                  <Text c="dimmed" fz={12}>
                    from last run items
                  </Text>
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
                          <Text c="dimmed" fz={13}>
                            No policy result items yet.
                          </Text>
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
                            <Badge styles={pillStyles} color={policyStatusColor(row.status)} variant="filled">
                              {row.status}
                            </Badge>
                          </Table.Td>
                        </Table.Tr>
                      ))
                    )}
                  </Table.Tbody>
                </Table>
              </Card>
            </Stack>

            <Stack gap="lg">
              <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
                <Group justify="space-between" mb="sm">
                  <Text fw={800}>Inventory snapshot</Text>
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
                <SimpleGrid cols={{ base: 2, sm: 2 }} spacing="sm">
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Software
                    </Text>
                    <Text fz={14} fw={700}>
                      {inventorySummary.softwareTotal}
                    </Text>
                  </Box>
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Winget
                    </Text>
                    <Text fz={14} fw={700}>
                      {inventorySummary.wingetAvailable ? 'Available' : 'Unavailable'}
                    </Text>
                  </Box>
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Active adapters
                    </Text>
                    <Text fz={14} fw={700}>
                      {inventorySummary.activeAdapters}/{inventorySummary.totalAdapters}
                    </Text>
                  </Box>
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Primary interface
                    </Text>
                    <Text fz={14} fw={700}>
                      {inventorySummary.primaryInterface ?? '—'}
                    </Text>
                  </Box>
                </SimpleGrid>
                <Text c="dimmed" fz={12} mt="sm">
                  Last collected:{' '}
                  {inventorySummary.collectedAt
                    ? new Date(inventorySummary.collectedAt).toLocaleString()
                    : 'Not collected yet'}
                </Text>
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

              <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
                <Text fw={800} mb="sm">
                  Current policy
                </Text>
                <Text fz={13}>
                  <b>Name:</b> {effectivePolicyName}
                </Text>
                <Text fz={13}>
                  <b>Mode:</b> {effectivePolicyMode}
                </Text>
              </Card>

              <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
                <Text fw={800} mb="sm">
                  Tags
                </Text>
                <Group gap="xs">
                  {tags.length === 0 ? (
                    <Text c="dimmed" fz={13}>
                      No tags
                    </Text>
                  ) : (
                    tags.map((t) => (
                      <Badge key={t} styles={pillStyles} variant="light">
                        {t}
                      </Badge>
                    ))
                  )}
                </Group>
              </Card>

              <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
                <Text fw={800} mb="sm">
                  Queue summary
                </Text>
                <Text fz={13}>
                  <b>Pending commands:</b>{' '}
                  {commands.filter((c) => c.status === 'pending' || c.status === 'leased').length}
                </Text>
                <Text fz={13}>
                  <b>Last inventory refresh:</b>{' '}
                  {latestPreflightCommand?.created_at
                    ? new Date(latestPreflightCommand.created_at).toLocaleString()
                    : 'Never'}
                </Text>
                <Divider my="sm" />
                <Text fw={700} fz={12} mb={6}>
                  Recent commands
                </Text>
                <Stack gap={4}>
                  {commands.slice(0, 4).map((cmd) => (
                    <Group key={cmd.id} justify="space-between" wrap="nowrap">
                      <Button
                        variant="subtle"
                        size="compact-xs"
                        className={classes.commandLink}
                        onClick={() => {
                          setSelectedCommandId(cmd.id)
                        }}
                      >
                        {cmd.type}
                      </Button>
                      <Badge variant="light" size="xs" color={runStatusColor(cmd.status)}>
                        {statusLabel(cmd.status)}
                      </Badge>
                    </Group>
                  ))}
                  {commands.length === 0 ? (
                    <Text size="xs" c="dimmed">
                      No command history.
                    </Text>
                  ) : null}
                </Stack>
              </Card>
            </Stack>
          </SimpleGrid>
        </Tabs.Panel>

        <Tabs.Panel value="inventory" pt="md">
          <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
            <Group justify="space-between" mb="sm">
              <Text fw={800}>Inventory</Text>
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
                Refresh inventory
              </Button>
            </Group>

            {!latestPreflightCommand ? (
              <Text c="dimmed" fz={13}>
                No inventory snapshot yet. Run "Refresh inventory" to collect preflight data.
              </Text>
            ) : latestPreflightDetailQuery.isLoading ? (
              <Group gap="xs">
                <Loader size="xs" />
                <Text c="dimmed" fz={13}>
                  Loading inventory snapshot…
                </Text>
              </Group>
            ) : preflightParsed.parsed ? (
              <PreflightReportViewer data={preflightParsed.parsed as any} rawJson={preflightParsed.rawJson} />
            ) : (
              <Stack gap="xs">
                <Text c="dimmed" fz={13}>
                  Inventory command exists but has no parseable JSON payload.
                </Text>
                <Text fz={12} c="dimmed">
                  Command: {latestPreflightCommand.id}
                </Text>
              </Stack>
            )}
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="policies" pt="md">
          <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
            <Group justify="space-between" mb="sm">
              <Text fw={800}>Assignments</Text>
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
                        <Badge styles={pillStyles} color={a.is_active ? 'olive' : 'gray'} variant="filled">
                          {a.is_active ? 'ACTIVE' : 'INACTIVE'}
                        </Badge>
                      </Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </Table>
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="history" pt="md">
          <Card withBorder radius="md" shadow="sm" bg="gray.0" className={classes.elevatedCard}>
            <Group justify="space-between" mb="sm">
              <Stack gap={2}>
                <Text fw={800}>Device history</Text>
                <Text size="xs" c="dimmed">
                  Select a row to open run or command details.
                </Text>
              </Stack>
              <Group gap={8}>
                <Button
                  size="xs"
                  variant={historyFilter === 'all' ? 'filled' : 'light'}
                  onClick={() => setHistoryFilter('all')}
                >
                  All
                </Button>
                <Button
                  size="xs"
                  variant={historyFilter === 'runs' ? 'filled' : 'light'}
                  onClick={() => setHistoryFilter('runs')}
                >
                  Runs
                </Button>
                <Button
                  size="xs"
                  variant={historyFilter === 'commands' ? 'filled' : 'light'}
                  onClick={() => setHistoryFilter('commands')}
                >
                  Commands
                </Button>
              </Group>
            </Group>

            <ScrollArea h={460}>
              <Table verticalSpacing="sm" highlightOnHover>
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
                            setSelectedCommandId(event.id)
                          }
                        }}
                        onKeyDown={(eventKey) => {
                          if (eventKey.key === 'Enter' || eventKey.key === ' ') {
                            eventKey.preventDefault()
                            if (event.source === 'run') {
                              setSelectedRunId(event.id)
                            } else {
                              setSelectedCommandId(event.id)
                            }
                          }
                        }}
                        tabIndex={0}
                        role="button"
                      >
                        <Table.Td>{new Date(event.at).toLocaleString()}</Table.Td>
                        <Table.Td>
                          <Badge variant="light" color={event.source === 'run' ? 'blue' : 'grape'}>
                            {event.source.toUpperCase()}
                          </Badge>
                        </Table.Td>
                        <Table.Td>{event.kind}</Table.Td>
                        <Table.Td>
                          <Badge variant="light" color={runStatusColor(event.status)}>
                            {statusLabel(event.status)}
                          </Badge>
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
                                setSelectedCommandId(event.id)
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
          <Text fw={800} fz={20}>
            Device Debug (Raw)
          </Text>
          <Text c="dimmed" mb="sm">
            This page uses GET /api/v1/admin/devices/{deviceId}/debug
          </Text>

          <Text fw={700}>Summary</Text>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(device ?? null, null, 2)}</pre>

          <Text fw={700}>Assignments</Text>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data?.assignments ?? [], null, 2)}</pre>

          <Text fw={700}>Effective policy</Text>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data?.effective_policy ?? null, null, 2)}</pre>

          <Text fw={700}>Last run</Text>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data?.last_run ?? null, null, 2)}</pre>

          <Text fw={700}>Last run items</Text>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data?.last_run_items ?? [], null, 2)}</pre>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
