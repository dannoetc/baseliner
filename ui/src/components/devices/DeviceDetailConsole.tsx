import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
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
  ThemeIcon,
  Title,
  Tooltip,
  Alert,
} from '@mantine/core'
import { 
  IconChecklist, 
  IconClock, 
  IconAlertTriangle, 
  IconDotsVertical, 
  IconDeviceDesktop, 
  IconInfoCircle, 
  IconKey, 
  IconPlus, 
  IconRocket, 
  IconSearch, 
  IconShieldCheck, 
  IconStack2, 
  IconX, 
  IconActivity, 
  IconArrowUpRight, 
  IconCpu, 
  IconChevronDown, 
  IconUsers,
  IconRefresh,
  IconExternalLink,
  IconTerminal2
} from "@tabler/icons-react";

import { api } from '../../lib/api'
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
  CommandRecord,
} from '../../lib/adminApi'
import { loadSession } from '../../lib/auth'
import PreflightReportViewer from '../library/PreflightReportViewer'
import RunLibraryScriptModal from '../library/RunLibraryScriptModal'
import StatusSignal, { StatusCount } from '../status/StatusSignal'
import { healthSignalMeta, runSignalMeta } from '../../lib/statusSignals'
import CommandExecutionModal from '../../pages/logs/CommandExecutionModal'
import RunDetailDrawer from '../../pages/RunDetailDrawer'
import type { SoftwareLibraryListItem } from '../../lib/api'

import classes from './DeviceDetailConsole.module.css'

import { 
  parseDeviceDetailQueryState, 
  buildDeviceDetailQueryStateParams,
  parseCommandOutput,
  extractCommandFailureTail,
  classifyUpdateOfferFreshness,
  extractPolicyManagedWingetPackageIds,
  buildSoftwareLibraryLookup,
  buildSoftwareLibraryItemHref,
  buildPolicyResourceHref,
  buildEffectivePolicyResourceLookup,
  resolveOfferOwnershipLinks,
  resolveUpdateOfferOwnership,
  commandKindLabel,
  summarizeCommand,
  isUpdateHistoryCommand,
  buildPolicyResultsEmptyState,
  resolvePolicyResultsSource,
  mapServerFreshnessToMeta,
  DetailTab
} from './DeviceDetailConsole.utils'

// Props for the console
export type DeviceDetailConsoleProps = {
  deviceId: string;
  onClose?: () => void;
}

// Logic types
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

// Utility functions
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

function durationLabel(start?: string | null, end?: string | null, durationMs?: number | null): string {
  if (typeof durationMs === 'number') {
    if (durationMs < 1000) return `${durationMs} ms`
    return `${(durationMs / 1000).toFixed(2) } s`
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
  if (!value) return '—'
  const ts = new Date(value).getTime()
  const diff = Date.now() - ts
  if (diff < 0) return 'just now'
  const seconds = Math.floor(diff / 1000)
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  return `${days}d ago`
}

function asArray<T>(val: any): T[] {
  return Array.isArray(val) ? val : []
}

// Sub-components
const TechnicalBadge = ({ children, color }: { children: React.ReactNode, color: string }) => (
  <Badge variant="outline" color={color} styles={{ root: { borderWidth: '1px', textTransform: 'uppercase', letterSpacing: '1px', fontSize: '9px', fontWeight: 800 } }}>{children}</Badge>
);

export default function DeviceDetailConsole({ deviceId, onClose }: DeviceDetailConsoleProps) {
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialQueryState = parseDeviceDetailQueryState(searchParams)
  
  const [activeTab, setActiveTab] = useState<DetailTab>(initialQueryState.tab)
  const [selectedRunId, setSelectedRunId] = useState<string | null>(initialQueryState.runId)
  const [selectedCommandId, setSelectedCommandId] = useState<string | null>(initialQueryState.commandId)
  const [selectedCommandSource, setSelectedCommandSource] = useState<string | null>(null)
  const [runScriptOpen, setRunScriptOpen] = useState(false)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  
  const [applicationSearch, setApplicationSearch] = useState('')
  const [historyFilter, setHistoryFilter] = useState<'all' | 'runs' | 'commands'>(initialQueryState.historyFilter)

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
    setSelectedCommandId((prev) => prev !== parsed.commandId ? parsed.commandId : prev)
  }, [location.search])

  useEffect(() => {
    const nextParams = buildDeviceDetailQueryStateParams({
      tab: activeTab,
      historyFilter,
      runId: selectedRunId,
      commandId: selectedCommandId,
    })
    const current = new URLSearchParams(location.search).toString()
    if (nextParams.toString() !== current) {
      setSearchParams(nextParams, { replace: true })
    }
  }, [activeTab, historyFilter, selectedRunId, selectedCommandId, setSearchParams])

  // Queries
  const qc = useQueryClient(); // Need queryClient for refetches/invalidations
  const debugQuery = useQuery({ queryKey: ['deviceDebug', deviceId], enabled: !!deviceId, queryFn: () => api.deviceDebug(deviceId!) })
  const data = debugQuery.data ?? null
  const device = data?.device ?? null
  const sessionTenantId = loadSession()?.tenantId
  const tenantId = sessionTenantId ?? (device as any)?.tenant_id ?? null

  const runsQuery = useQuery({ queryKey: ['deviceRuns', deviceId], enabled: !!deviceId, queryFn: () => api.listRuns({ device_id: deviceId, limit: 50, offset: 0 }) })
  const runs = (runsQuery.data?.items ?? []) as any[]

  const commandsQuery = useQuery({
    queryKey: ['deviceCommands', tenantId, deviceId],
    enabled: !!tenantId && !!deviceId,
    queryFn: () => listDeviceCommands(tenantId!, deviceId!, { limit: 100, offset: 0 }),
    refetchInterval: ['overview', 'updates', 'inventory', 'history'].includes(activeTab) ? 10_000 : false,
  })
  const commands = (commandsQuery.data?.items ?? []) as CommandRecord[]

  const updateOffersQuery = useQuery({
    queryKey: ['deviceUpdateOffers', tenantId, deviceId],
    enabled: !!tenantId && !!deviceId,
    queryFn: () => listUpdateOffers(tenantId!, { device_id: deviceId!, limit: 20 }),
    refetchInterval: ['overview', 'updates', 'inventory'].includes(activeTab) ? 10_000 : false,
  })
  const allUpdateOffers = updateOffersQuery.data ?? []

  // Processed Data
  const health = device?.health ?? null
  const onlineSignal = health?.offline
    ? healthSignalMeta('offline')
    : { ...healthSignalMeta('ok'), label: 'Online', detail: 'Endpoint is reachable and checking in.' }
  const healthSignal = healthSignalMeta(health)
  const lastRunSignal = runSignalMeta(data?.last_run?.status)
  
  const lastSeenRelative = relativeTimeLabel(device?.last_seen_at)
  const pendingCommandCount = commands.filter(c => c.status === 'pending' || c.status === 'leased').length

  const effectivePolicyName = data?.effective_policy?.policy?.name ?? data?.effective_policy?.policy_name ?? data?.effective_policy?.sources?.[0]?.policy_name ?? '(unknown)'
  const assignments = asArray<DeviceAssignment>((data as any)?.assignments)
  const policyResultsSource = resolvePolicyResultsSource(data as any)
  const lastRunItems = policyResultsSource.items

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
    const runEvents: TimelineEvent[] = runs.filter(r => !!r?.id && !!r?.started_at).map(r => ({
      id: String(r.id),
      at: String(r.started_at),
      source: 'run',
      status: String(r.status ?? 'unknown'),
      kind: String(r.kind ?? 'run'),
      summary: String(r.summary?.reason ?? r.summary?.run_kind ?? 'Policy run'),
      durationLabel: durationLabel(r.started_at, r.ended_at, r.duration_ms ?? null),
      raw: r,
    }))
    const commandEvents: TimelineEvent[] = commands.filter(c => !!c?.id && !!c?.created_at).map(c => ({
      id: String(c.id),
      at: String(c.completed_at ?? c.leased_at ?? c.created_at ?? ''),
      source: 'command',
      status: String(c.status ?? 'unknown'),
      kind: commandKindLabel(c),
      summary: summarizeCommand(c),
      durationLabel: durationLabel(c.leased_at, c.completed_at, null),
      raw: c,
    }))
    const merged = [...runEvents, ...commandEvents].filter(e => !!e.at)
    merged.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())
    if (historyFilter === 'runs') return merged.filter(e => e.source === 'run')
    if (historyFilter === 'commands') return merged.filter(e => e.source === 'command')
    return merged
  }, [runs, commands, historyFilter])

  const updateStatusSummary = useMemo(() => {
    if (allUpdateOffers.length > 0) return { label: `${allUpdateOffers.length} pending`, tone: 'yellow' as const }
    return { label: 'Current', tone: 'olive' as const }
  }, [allUpdateOffers.length])

  // Inventory Logic - using raw preflight for now to fulfill TS
  const inventoryItems = useMemo(() => {
    const apps = asArray<any>((data as any)?.inventory?.applications || [])
    return apps.filter(a => !applicationSearch || a.name?.toLowerCase().includes(applicationSearch.toLowerCase()))
  }, [(data as any)?.inventory?.applications, applicationSearch])

  // Actions
  async function queueAction(label: string, payload: any) {
    if (!tenantId || !deviceId) return
    setActionLoading(label)
    try {
      await enqueueDeviceCommand(tenantId, deviceId, payload)
      notifications.show({ title: 'Success', message: `${label} queued.`, color: 'olive' })
      await Promise.all([debugQuery.refetch(), runsQuery.refetch(), commandsQuery.refetch()])
    } catch (err: any) {
      notifications.show({ title: 'Error', message: err.message, color: 'red' })
    } finally { setActionLoading(null) }
  }

  const handleRunScript = async (sid: string, p: any) => {
    if (!tenantId || !deviceId) return;
    try {
      await enqueueDeviceCommand(tenantId, deviceId, { type: 'run_library_script', payload: { script_id: sid, params: p } });
      notifications.show({ title: 'Success', message: 'Script queued.', color: 'olive' });
      setRunScriptOpen(false);
      commandsQuery.refetch();
    } catch (err: any) {
      notifications.show({ title: 'Error', message: err.message, color: 'red' });
    }
  }

  if (debugQuery.isLoading) return <Box p="xl" className={classes.loadingState}><Group justify="center"><Loader size="sm" color="olive" /><Text c="gray.5" fw={700} ff="monospace" size="xs">INITIALIZING_CONSOLE_LINK...</Text></Group></Box>
  if (!device) return <Alert color="red" title="Error">Device not found</Alert>

  return (
    <Box className={classes.consoleRoot}>
      <div className={classes.glassBacking} />
      
      <ScrollArea className={classes.scrollRegion} offsetScrollbars>
        <Stack p="xl" gap="xl" className={classes.contentStack}>
          
          <Box className={classes.consoleHeader}>
            <Group justify="space-between" align="flex-start" wrap="nowrap">
              <Stack gap={4}>
                <Group gap="xs">
                  <Text ff="monospace" fz={10} fw={800} c="olive.5">ENDPOINT_BLUEPRINT //</Text>
                  <ActionIcon variant="subtle" size="xs" onClick={onClose} color="gray"><IconX size={14}/></ActionIcon>
                </Group>
                <Title order={2} className={classes.heroTitle}>{device.hostname || 'UNNAMED_HOST'}</Title>
                <Text fz="xs" ff="monospace" c="gray.6">{device.id}</Text>
                <Group gap="md" mt="xs">
                  <StatusSignal meta={onlineSignal} mode="compact" />
                  <StatusSignal meta={healthSignal} mode="compact" />
                  <StatusSignal meta={lastRunSignal} mode="compact" />
                </Group>
              </Stack>
              
              <Group gap="xs">
                <Button 
                  size="xs" 
                  variant="filled" 
                  color="olive" 
                  leftSection={<IconRocket size={14}/>}
                  loading={actionLoading === 'Run now'}
                  onClick={() => queueAction('Run now', { type: 'trigger_run', priority: 10 })}
                >
                  RUN_NOW
                </Button>
                <Menu position="bottom-end" withinPortal>
                  <Menu.Target><ActionIcon variant="outline" color="olive" size="md"><IconDotsVertical size={16}/></ActionIcon></Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Label>Technical Commands</Menu.Label>
                    <Menu.Item leftSection={<IconRefresh size={14}/>} onClick={() => queueAction('Inventory', { type: 'one_off', payload: { op: 'preflight_summary' } })}>Refresh Inventory</Menu.Item>
                    <Menu.Item leftSection={<IconShieldCheck size={14}/>} onClick={() => queueAction('Sweep', { type: 'force_full_sweep' })}>Force Full Sweep</Menu.Item>
                    <Menu.Item leftSection={<IconTerminal2 size={14}/>} onClick={() => setRunScriptOpen(true)}>Execute Script</Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              </Group>
            </Group>
          </Box>

          <Divider color="rgba(116, 129, 92, 0.15)" />

          <SimpleGrid cols={{ base: 2, lg: 4 }} spacing="sm">
            <Box className={classes.pulseTile}>
              <Text className={classes.pulseLabel}>HEARTBEAT</Text>
              <Text className={classes.pulseValue}>{lastSeenRelative}</Text>
            </Box>
            <Box className={classes.pulseTile}>
              <Text className={classes.pulseLabel}>RUN_STATE</Text>
              <Text className={classes.pulseValue}>{lastRunSignal.label}</Text>
            </Box>
            <Box className={classes.pulseTile}>
              <Text className={classes.pulseLabel}>QUEUE_DEPTH</Text>
              <Text className={classes.pulseValue}>{pendingCommandCount}</Text>
            </Box>
            <Box className={classes.pulseTile}>
              <Text className={classes.pulseLabel}>PATCH_POSTURE</Text>
              <Text className={classes.pulseValue}>{updateStatusSummary.label}</Text>
            </Box>
          </SimpleGrid>

          <Tabs className={classes.tacticalTabs} variant="unstyled" value={activeTab} onChange={(v) => setActiveTab(v as any)}>
            <Tabs.List className={classes.tabsList}>
              <Tabs.Tab value="overview" className={classes.tabsTab}>OVERVIEW</Tabs.Tab>
              <Tabs.Tab value="updates" className={classes.tabsTab}>UPDATES</Tabs.Tab>
              <Tabs.Tab value="inventory" className={classes.tabsTab}>INVENTORY</Tabs.Tab>
              <Tabs.Tab value="policies" className={classes.tabsTab}>POLICIES</Tabs.Tab>
              <Tabs.Tab value="history" className={classes.tabsTab}>HISTORY</Tabs.Tab>
            </Tabs.List>

            <Box mt="xl">
              <Tabs.Panel value="overview">
                <Stack gap="lg">
                  <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
                    <Card className={classes.consoleCard}>
                      <Text fz={10} fw={800} c="olive.5" mb="md" tt="uppercase">System Metadata</Text>
                      <Stack gap="xs">
                        <Group justify="space-between"><Text fz="xs" c="gray.6">OS_VERSION</Text><Text fz="xs" fw={700}>{device.os} {device.os_version}</Text></Group>
                        <Group justify="space-between"><Text fz="xs" c="gray.6">ARCHITECTURE</Text><Text fz="xs" fw={700}>{device.arch}</Text></Group>
                        <Group justify="space-between"><Text fz="xs" c="gray.6">AGENT_BUILD</Text><Text fz="xs" fw={700}>{device.agent_version}</Text></Group>
                        <Group justify="space-between"><Text fz="xs" c="gray.6">DEVICE_KEY</Text><Text fz="xs" ff="monospace" fw={700}>{device.device_key}</Text></Group>
                      </Stack>
                    </Card>
                    <Card className={classes.consoleCard}>
                      <Text fz={10} fw={800} c="olive.5" mb="md" tt="uppercase">Effective Policy</Text>
                      <Stack gap="xs">
                        <Group justify="space-between">
                          <Text fz="xs" c="gray.6">ASSIGNED_PLAN</Text>
                          <Anchor component={Link} to={`/policies/`} fz="xs" fw={700} c="olive.4">{effectivePolicyName}</Anchor>
                        </Group>
                        <Group justify="space-between">
                          <Text fz="xs" c="gray.6">ENFORCEMENT_MODE</Text>
                          <TechnicalBadge color="blue">{data?.effective_policy?.mode || 'MONITOR'}</TechnicalBadge>
                        </Group>
                      </Stack>
                    </Card>
                  </SimpleGrid>

                  <Card className={classes.consoleCard}>
                    <Text fz={10} fw={800} c="olive.5" mb="md" tt="uppercase">Compliance Summary</Text>
                    <Table verticalSpacing="xs" className={classes.tacticalTable}>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Policy Group</Table.Th>
                          <Table.Th>Checks</Table.Th>
                          <Table.Th style={{ textAlign: 'right' }}>Status</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {policyRows.map(row => (
                          <Table.Tr key={row.policyName}>
                            <Table.Td fz="xs" fw={700}>{row.policyName}</Table.Td>
                            <Table.Td fz="xs" c="gray.6">{row.checks} items</Table.Td>
                            <Table.Td style={{ textAlign: 'right' }}><TechnicalBadge color={policyStatusColor(row.status)}>{row.status}</TechnicalBadge></Table.Td>
                          </Table.Tr>
                        ))}
                        {policyRows.length === 0 && (
                          <Table.Tr><Table.Td colSpan={3} py="xl"><Text fz="xs" c="dimmed" ta="center">No compliance telemetry reported yet.</Text></Table.Td></Table.Tr>
                        )}
                      </Table.Tbody>
                    </Table>
                  </Card>
                </Stack>
              </Tabs.Panel>

              <Tabs.Panel value="updates">
                <Card className={classes.consoleCard}>
                   <Group justify="space-between" mb="xl">
                     <Text fz={10} fw={800} c="olive.5" tt="uppercase">Available Update Stream</Text>
                     <Button size="xs" variant="outline" color="olive" onClick={() => queueAction('Scan', { type: 'one_off', payload: { op: 'update_scan' } })}>INIT_SCAN</Button>
                   </Group>
                   <Stack gap="xs">
                     {allUpdateOffers.map((offer: any) => (
                       <Group key={offer.id} justify="space-between" className={classes.itemRow}>
                         <Stack gap={0}>
                           <Text fz="xs" fw={700}>{offer.title}</Text>
                           <Text fz={10} c="dimmed">{offer.available_version} • {offer.source}</Text>
                         </Stack>
                         <TechnicalBadge color={offer.reboot_required ? 'orange' : 'olive'}>
                           {offer.reboot_required ? 'REBOOT_REQ' : 'STABLE'}
                         </TechnicalBadge>
                       </Group>
                     ))}
                     {allUpdateOffers.length === 0 && <Text fz="xs" c="dimmed" ta="center" py="xl">Environment is currently current.</Text>}
                   </Stack>
                </Card>
              </Tabs.Panel>

              <Tabs.Panel value="inventory">
                 <Card className={classes.consoleCard}>
                    <TextInput 
                      placeholder="Filter software inventory..." 
                      mb="md" 
                      size="xs" 
                      leftSection={<IconSearch size={14}/>} 
                      className={classes.tacticalInput}
                      value={applicationSearch}
                      onChange={(e) => setApplicationSearch(e.currentTarget.value)}
                    />
                    <Table verticalSpacing="xs" className={classes.tacticalTable}>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Software Asset</Table.Th>
                          <Table.Th>Version</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {inventoryItems.map((row, idx) => (
                          <Table.Tr key={idx}>
                            <Table.Td fz="xs" fw={700}>{row.name}</Table.Td>
                            <Table.Td fz="xs" c="gray.6">{row.version || '—'}</Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                 </Card>
              </Tabs.Panel>

              <Tabs.Panel value="policies">
                 <Card className={classes.consoleCard}>
                    <Text fz={10} fw={800} c="olive.5" mb="md" tt="uppercase">Active Policy Assignments</Text>
                    <Stack gap="xs">
                      {assignments.map(a => (
                        <Group key={a.assignment_id} justify="space-between" className={classes.itemRow}>
                          <Stack gap={0}>
                            <Text fz="xs" fw={700}>{a.policy_name}</Text>
                            <Text fz={10} c="dimmed">Priority: {a.priority}</Text>
                          </Stack>
                          <TechnicalBadge color={a.is_active ? 'olive' : 'gray'}>{a.mode}</TechnicalBadge>
                        </Group>
                      ))}
                    </Stack>
                 </Card>
              </Tabs.Panel>

              <Tabs.Panel value="history">
                 <Card className={classes.consoleCard} p={0}>
                    <Table verticalSpacing="sm" className={classes.tacticalTable}>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th style={{ paddingLeft: '16px' }}>Event</Table.Th>
                          <Table.Th>Duration</Table.Th>
                          <Table.Th style={{ textAlign: 'right', paddingRight: '16px' }}>Status</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {timeline.slice(0, 20).map(event => (
                          <Table.Tr key={event.id} onClick={() => event.source === 'run' ? setSelectedRunId(event.id) : openCommandModal(event.id, event.kind)} style={{ cursor: 'pointer' }}>
                            <Table.Td style={{ paddingLeft: '16px' }}>
                              <Stack gap={0}>
                                <Text fz="xs" fw={700}>{event.summary}</Text>
                                <Text fz={10} c="dimmed">{relativeTimeLabel(event.at)}</Text>
                              </Stack>
                            </Table.Td>
                            <Table.Td fz="xs" c="gray.6">{event.durationLabel}</Table.Td>
                            <Table.Td style={{ textAlign: 'right', paddingRight: '16px' }}><TechnicalBadge color={event.source === 'run' ? 'gray' : 'olive'}>{event.status}</TechnicalBadge></Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                 </Card>
              </Tabs.Panel>
            </Box>
          </Tabs>
        </Stack>
      </ScrollArea>

      {/* Modals and Sidecars */}
      <RunLibraryScriptModal
        opened={runScriptOpen}
        onClose={() => setRunScriptOpen(false)}
        onSubmit={handleRunScript}
        deviceCount={1}
      />

      <CommandExecutionModal
        opened={commandModalOpen}
        onClose={closeCommandModal}
        tenantId={tenantId}
        commandId={selectedCommandId}
        deviceLabel={device.hostname || device.id}
        sourceLabel={selectedCommandSource ?? 'Console'}
        actionLoading={actionLoading}
        onRetry={async (cid) => { await retryDeviceCommand(tenantId!, cid); commandsQuery.refetch(); }}
        onCancel={async (cid) => { await cancelDeviceCommand(tenantId!, cid); commandsQuery.refetch(); }}
      />

      <RunDetailDrawer
        opened={runDrawerOpen}
        onClose={() => setSelectedRunId(null)}
        runId={selectedRunId}
        deviceId={deviceId}
        onRetry={async () => { await queueAction('Retry', { type: 'trigger_run' }); }}
      />
    </Box>
  )
}
