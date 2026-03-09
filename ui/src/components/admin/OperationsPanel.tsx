import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Code,
  Divider,
  Group,
  NumberInput,
  Paper,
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
import type { MaintenanceRunRecord } from '../../lib/adminTypes'
import ConfirmDangerModal from './ConfirmDangerModal'
import workspaceClasses from '../../styles/workspaceChrome.module.css'

type UpdateScopeType = 'tenant' | 'device' | 'group'
type UpdateSource = 'winget' | 'windows_update'
type UpdateClass = 'security' | 'quality'
type RebootPolicy = 'defer' | 'allow'

type OperationsPanelProps = {
  tenantId: string | null
}

const STORAGE_PREFIX = 'baseliner:admin:maintenanceRuns:'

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
  const [offerDeviceId, setOfferDeviceId] = useState('')
  const [offerSourceFilter, setOfferSourceFilter] = useState<'all' | UpdateSource>('all')
  const [historyStatusFilter, setHistoryStatusFilter] = useState<
    'all' | 'pending' | 'leased' | 'succeeded' | 'failed'
  >('all')
  const [useWinget, setUseWinget] = useState(true)
  const [useWindowsUpdate, setUseWindowsUpdate] = useState(true)
  const [useSecurity, setUseSecurity] = useState(true)
  const [useQuality, setUseQuality] = useState(true)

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
    queryKey: ['admin', 'updates', 'offers', tenantId, offerDeviceId.trim(), offerSourceFilter],
    queryFn: () =>
      adminApi.listUpdateOffers(tenantId!, {
        device_id: offerDeviceId.trim() || null,
        source: offerSourceFilter === 'all' ? null : offerSourceFilter,
        limit: 150,
      }),
    enabled: !!tenantId,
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
        </Stack>
      </Paper>

      <SimpleGrid cols={{ base: 1, xl: 2 }} spacing="lg">
        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Group justify="space-between" align="flex-end" mb="md">
            <div>
              <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                Inventory
              </Text>
              <Title order={4}>Detected update offers</Title>
              <Text c="dimmed" size="sm">
                Live inventory returned by the most recent device scans.
              </Text>
            </div>
            <Group align="flex-end">
              <TextInput
                label="Device ID"
                placeholder="Optional UUID"
                value={offerDeviceId}
                onChange={(event) => setOfferDeviceId(event.currentTarget.value)}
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
            </Group>
          </Group>

          <Table withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Device</Table.Th>
                <Table.Th>Source</Table.Th>
                <Table.Th>Title</Table.Th>
                <Table.Th>Version</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(offersQ.data ?? []).length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={4}>
                    <Text size="sm" c="dimmed">
                      No detected updates yet. Queue a scan to populate this view.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : (
                (offersQ.data ?? []).map((row) => (
                  <Table.Tr key={row.id}>
                    <Table.Td>
                      <Text component={Link} to={`/devices/${row.device_id}`} size="sm">
                        {row.device_id}
                      </Text>
                    </Table.Td>
                    <Table.Td>{prettySource(row.source)}</Table.Td>
                    <Table.Td>{row.title}</Table.Td>
                    <Table.Td>{row.available_version || row.current_version || '—'}</Table.Td>
                  </Table.Tr>
                ))
              )}
            </Table.Tbody>
          </Table>
        </Paper>

        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Group justify="space-between" align="flex-end" mb="md">
            <div>
              <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                Activity
              </Text>
              <Title order={4}>Recent update commands</Title>
              <Text c="dimmed" size="sm">
                Watch live command flow and filter down to failures while validating agent
                behavior.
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

          <Table withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Device</Table.Th>
                <Table.Th>Action</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Created</Table.Th>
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
                    <Table.Td>{row.device_hostname || row.device_id}</Table.Td>
                    <Table.Td>{row.action}</Table.Td>
                    <Table.Td>
                      <Badge color={historyBadgeColor(row.status)}>{row.status}</Badge>
                    </Table.Td>
                    <Table.Td>{new Date(row.created_at).toLocaleString()}</Table.Td>
                  </Table.Tr>
                ))
              )}
            </Table.Tbody>
          </Table>
        </Paper>
      </SimpleGrid>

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
