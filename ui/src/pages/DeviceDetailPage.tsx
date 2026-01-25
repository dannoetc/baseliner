import { useQuery, useMutation } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { loadSession } from '../lib/auth'
import {
  listDeviceCommands,
  getDeviceCommand,
  enqueueDeviceCommand,
  cancelDeviceCommand,
  retryDeviceCommand,
  enqueueRunLibraryScript,
  DeviceCommandRecord,
} from '../lib/adminApi'
import RunLibraryScriptModal from '../components/library/RunLibraryScriptModal'
import PreflightReportViewer from '../components/library/PreflightReportViewer'
import { notifications } from '@mantine/notifications'

import {
  Group,
  Stack,
  Tabs,
  Text,
  Badge,
  Card,
  Divider,
  SimpleGrid,
  Table,
  Box,
  Accordion,
  Button,
} from '@mantine/core'
import { rem } from '@mantine/core'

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

function coerceStringArray(value: unknown): string[] {
  if (Array.isArray(value)) return value.map(String)
  if (typeof value === 'string') return value.split(',').map((s) => s.trim()).filter(Boolean)
  if (value && typeof value === 'object') return Object.keys(value as Record<string, unknown>)
  return []
}

export function parseCommandOutput(rawOutput: unknown) {
  if (rawOutput === null || rawOutput === undefined) {
    return { parsed: null as any, rawJson: '' }
  }

  if (typeof rawOutput === 'string') {
    const text = rawOutput.trim()
    if (!text) return { parsed: null as any, rawJson: '' }
    try {
      const firstParse = JSON.parse(text)
      if (typeof firstParse === 'string') {
        try {
          const secondParse = JSON.parse(firstParse)
          return { parsed: secondParse, rawJson: firstParse }
        } catch {
          return { parsed: firstParse, rawJson: text }
        }
      }
      return { parsed: firstParse, rawJson: text }
    } catch {
      return { parsed: null as any, rawJson: text }
    }
  }

  if (typeof rawOutput === 'object') {
    try {
      return { parsed: rawOutput, rawJson: JSON.stringify(rawOutput) }
    } catch {
      return { parsed: rawOutput, rawJson: String(rawOutput) }
    }
  }

  return { parsed: null as any, rawJson: String(rawOutput) }
}

export default function DeviceDetailPage() {
  const { deviceId } = useParams()

  const q = useQuery({
    queryKey: ['deviceDebug', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.deviceDebug(deviceId!),
  })

  const session = loadSession()
  const tenantId = session?.tenantId

  const [selectedCommandId, setSelectedCommandId] = useState<string | null>(null)
  const [runScriptOpen, setRunScriptOpen] = useState(false)

  const commandsQuery = useQuery({
    queryKey: ['deviceCommands', tenantId, deviceId],
    enabled: !!tenantId && !!deviceId,
    queryFn: () => listDeviceCommands(tenantId!, deviceId!, { limit: 20 }),
    refetchInterval: 10000,
  })

  useEffect(() => {
    if (!selectedCommandId && commandsQuery.data?.items?.length) {
      setSelectedCommandId(commandsQuery.data.items[0].id)
    }
  }, [commandsQuery.data, selectedCommandId])

  const commandDetailQuery = useQuery({
    queryKey: ['deviceCommandDetail', tenantId, selectedCommandId],
    enabled: !!tenantId && !!selectedCommandId,
    queryFn: () => getDeviceCommand(tenantId!, selectedCommandId!),
    refetchInterval: 10000,
  })

  const enqueueTriggerRun = useMutation({
    mutationFn: () => enqueueDeviceCommand(tenantId!, deviceId!, { type: 'trigger_run', payload: { reason: 'ui' } }),
    onSuccess: () => commandsQuery.refetch(),
  })

  const enqueueDiagnostics = useMutation({
    mutationFn: () => enqueueDeviceCommand(tenantId!, deviceId!, { type: 'one_off', payload: { op: 'collect_diagnostics' } }),
    onSuccess: () => commandsQuery.refetch(),
  })

  const enqueuePreflight = useMutation({
    mutationFn: () => enqueueDeviceCommand(tenantId!, deviceId!, { type: 'one_off', payload: { op: 'preflight_summary' } }),
    onSuccess: (data: DeviceCommandRecord) => {
      setSelectedCommandId(data?.id ?? null)
      commandsQuery.refetch()
    },
  })

  const cancelCommand = useMutation({
    mutationFn: (commandId: string) => cancelDeviceCommand(tenantId!, commandId),
    onSuccess: () => {
      commandsQuery.refetch()
      commandDetailQuery.refetch()
    },
  })

  const retryCommand = useMutation({
    mutationFn: (commandId: string) => retryDeviceCommand(tenantId!, commandId),
    onSuccess: (data: DeviceCommandRecord) => {
      setSelectedCommandId(data?.id ?? null)
      commandsQuery.refetch()
    },
  })

  const handleRunScript = async (scriptId: string, params: Record<string, any>) => {
    if (!tenantId || !deviceId) return
    try {
      await enqueueRunLibraryScript(tenantId, [deviceId], scriptId, params)
      setRunScriptOpen(false)
      commandsQuery.refetch()
      notifications.show({ title: 'Success', message: 'Script queued for device.' })
    } catch (err: any) {
      notifications.show({
        title: 'Failed to enqueue script',
        message: String(err?.detail || err?.message || err),
        color: 'red',
      })
      throw err
    }
  }

  // If backend wraps in { detail: ... }, normalize here
  const data: any = (q.data as any)?.detail ?? q.data

  useEffect(() => {
    if ((q.data as any)?.detail !== undefined) {
      console.debug('Device debug detail', (q.data as any).detail)
    } else if (q.data !== undefined) {
      console.debug('Device debug', q.data)
    }
  }, [q.data])

  // Derived values (safe even during loading)
  const device = data?.device
  const tags = coerceStringArray((device as any)?.tags)
  const health = device?.health ?? null
  const title = device?.hostname ?? device?.device_key ?? 'Device'
  const healthUnavailable = health === null

  const lastRunItems = ((data as any)?.last_run_items ?? []) as DeviceLastRunItem[]
  const effectivePolicyName =
    data?.effective_policy?.policy_name ??
    data?.effective_policy?.policy?.name ??
    data?.effective_policy?.sources?.[0]?.policy_name ??
    '(unknown)'


  // Assignments might be [] or { items: [] } or under another key — normalize
  const assignmentsRaw =
    (data as any)?.assignments ??
    (data as any)?.policy_assignments ??
    (data as any)?.device_assignments ??
    []
  const assignments: DeviceAssignment[] = Array.isArray(assignmentsRaw)
    ? (assignmentsRaw as DeviceAssignment[])
    : ((assignmentsRaw?.items ?? []) as DeviceAssignment[])

  function normalizeStatus(raw?: string) {
    const s = String(raw ?? '').toLowerCase()
    if (['ok', 'pass', 'passed', 'success'].includes(s)) return 'PASSED'
    if (['warn', 'warning'].includes(s)) return 'WARNING'
    if (['fail', 'failed', 'error'].includes(s)) return 'FAILED'
    return 'UNKNOWN'
  }

  function statusColor(status: string) {
    if (status === 'PASSED') return 'olive'
    if (status === 'WARNING') return 'yellow'
    if (status === 'FAILED') return 'red'
    return 'gray'
  }

  function commandStatusColor(status: string) {
    const s = String(status || '').toLowerCase()
    if (s === 'succeeded') return 'olive'
    if (s === 'pending') return 'yellow'
    if (s === 'leased') return 'blue'
    if (s === 'failed') return 'red'
    if (s === 'canceled' || s === 'expired') return 'gray'
    return 'gray'
  }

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

      return {
        policyName,
        status: overall,
        checks: items.length,
      }
    })
  }, [lastRunItems])

  const commandList = commandsQuery.data?.items ?? []
  const selectedFromList = commandList.find((c) => c.id === selectedCommandId) ?? null
  const selectedCommand = (commandDetailQuery.data as DeviceCommandRecord | null) ?? selectedFromList ?? null
  const canCancel = !!selectedCommand && ['pending', 'leased'].includes((selectedCommand.status || '').toLowerCase())
  const canRetry = !!selectedCommand && ['failed', 'expired', 'canceled'].includes((selectedCommand.status || '').toLowerCase())

  // Find the latest preflight command (from list), then fetch its detail so we have output
  const latestPreflightFromList = commandList.find(
    (cmd) => cmd.type === 'one_off' && (cmd.payload as any)?.op === 'preflight_summary'
  )
  const latestPreflightId = latestPreflightFromList?.id

  const latestPreflightDetailQuery = useQuery({
    queryKey: ['latestPreflightDetail', tenantId, latestPreflightId],
    enabled: !!tenantId && !!latestPreflightId,
    queryFn: () => getDeviceCommand(tenantId!, latestPreflightId!),
    refetchInterval: 10000,
  })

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

  // Safe early returns
  if (q.isLoading) return <div>Loading…</div>
  if (q.isError) return <pre>{JSON.stringify(q.error, null, 2)}</pre>

  return (
    <Stack gap="lg">
      {/* BREADCRUMB ROW */}
      <Group justify="space-between" align="center">
        <Group gap="xs">
          <Text component={Link} to="/devices" fw={700} style={{ textDecoration: 'none' }}>
            Devices
          </Text>
          <Text c="dimmed">›</Text>
          <Text fw={800}>{title}</Text>
        </Group>

        {/* Placeholder for “…” actions later */}
        <Text c="dimmed">⋯</Text>
      </Group>

      <Tabs defaultValue="overview">
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="policies">Policies</Tabs.Tab>
          <Tabs.Tab value="tasks">Tasks</Tabs.Tab>
          <Tabs.Tab value="history">History</Tabs.Tab>
          <Tabs.Tab value="raw">Raw Data</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="md">
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
            {/* LEFT COLUMN */}
            <Stack gap="lg">
              {/* Summary card */}
              <Card withBorder radius="md" shadow="sm" bg="gray.0">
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
                      {health ? (health.offline ? 'Offline' : 'Online') : 'Unknown'}
                    </Badge>

                    <Badge
                      styles={pillStyles}
                      color={health?.status === 'ok' ? 'olive' : health?.status === 'warn' ? 'yellow' : 'red'}
                      variant="filled"
                    >
                      {health?.status ?? 'Unknown'}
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

              {/* Policy Results */}
              <Card withBorder radius="md" shadow="sm" bg="gray.0">
                <Group justify="space-between" mb="sm">
                  <Text fw={800}>Policy Results</Text>
                  <Text c="dimmed" fz={12}>
                    (from last run items)
                  </Text>
                </Group>

                <Table verticalSpacing="sm" highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Policy Name</Table.Th>
                      <Table.Th>Checks</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Status</Table.Th>
                    </Table.Tr>
                  </Table.Thead>

                  <Table.Tbody>
                    {policyRows.length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={3}>
                          <Text c="dimmed" fz={13}>
                            No last run items yet. (Run the agent once and this will populate.)
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ) : (
                      policyRows.map((r) => (
                        <Table.Tr key={r.policyName}>
                          <Table.Td>
                            <Text fw={700}>{r.policyName}</Text>
                          </Table.Td>
                          <Table.Td>
                            <Text c="dimmed" fz={12}>
                              {r.checks}
                            </Text>
                          </Table.Td>
                          <Table.Td style={{ textAlign: 'right' }}>
                            <Badge styles={pillStyles} color={statusColor(r.status)} variant="filled">
                              {r.status}
                            </Badge>
                          </Table.Td>
                        </Table.Tr>
                      ))
                    )}
                  </Table.Tbody>
                </Table>
              </Card>

              {/* Left accordions */}
              <Card withBorder radius="md" shadow="sm" bg="gray.0">
                <Accordion variant="separated" radius="md">
                  <Accordion.Item value="hardware">
                    <Accordion.Control>Hardware</Accordion.Control>
                    <Accordion.Panel>
                      <Stack gap={6}>
                        <Text fz={13}>
                          <b>OS:</b> {device?.os ?? '-'} {device?.os_version ?? ''}
                        </Text>
                        <Text fz={13}>
                          <b>Arch:</b> {(device as any)?.arch ?? '-'}
                        </Text>
                        <Text fz={13}>
                          <b>CPU:</b> {(device as any)?.cpu ?? '-'}
                        </Text>
                        <Text fz={13}>
                          <b>Memory:</b> {(device as any)?.memory_mb ? `${(device as any).memory_mb} MB` : '-'}
                        </Text>
                      </Stack>
                    </Accordion.Panel>
                  </Accordion.Item>

                  <Accordion.Item value="policies-applied">
                    <Accordion.Control>Policies Applied</Accordion.Control>
                    <Accordion.Panel>
                      <Stack gap={6}>
                        <Text fz={13}>
                          <b>Effective policy:</b> {effectivePolicyName}
                        </Text>
                        <Text fz={13} c="dimmed">
                          (Next step: show full effective policy details here.)
                        </Text>
                      </Stack>
                    </Accordion.Panel>
                  </Accordion.Item>

                  <Accordion.Item value="tags">
                    <Accordion.Control>Assigned Tags</Accordion.Control>
                    <Accordion.Panel>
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
                    </Accordion.Panel>
                  </Accordion.Item>
                </Accordion>
              </Card>
            </Stack>

            {/* RIGHT COLUMN */}
            <Stack gap="lg">
              {/* Health Status */}
              <Card withBorder radius="md" shadow="sm" bg="gray.0">
                <Group justify="space-between" mb="sm">
                  <Text fw={800}>Health Status</Text>
                  <Badge styles={pillStyles} color={health?.status === 'ok' ? 'olive' : 'yellow'} variant="filled">
                    {health?.status ?? 'Unknown'}
                  </Badge>
                </Group>

                <Text c="dimmed" fz={13}>
                  (Chart comes later — first we show the key numbers)
                </Text>

                <Divider my="sm" />

                <Stack gap={6}>
                  <Text fz={13}>
                    <b>Reasons:</b> {health?.reason ?? '-'}
                  </Text>
                  <Text fz={13}>
                    <b>Stale:</b> {health?.stale ? 'Yes' : 'No'}
                  </Text>
                  <Text fz={13}>
                    <b>Last run items changed:</b> {data?.last_run?.items_changed ?? '-'}
                  </Text>
                </Stack>
              </Card>

              {/* Recent Activity */}
              <Card withBorder radius="md" shadow="sm" bg="gray.0">
                <Group justify="space-between" mb="sm">
                  <Text fw={800}>Recent Activity</Text>
                  <Text c="dimmed" fz={12}>
                    Later: “View all”
                  </Text>
                </Group>

                <Stack gap={8}>
                  <Text fz={13}>
                    • Last run: <b>{data?.last_run?.status ?? '-'}</b>
                  </Text>
                  <Text fz={13}>
                    • Last seen: <b>{device?.last_seen_at ? new Date(device.last_seen_at).toLocaleString() : '-'}</b>
                  </Text>
                  <Text fz={13}>
                    • Effective policy: <b>{effectivePolicyName}</b>
                  </Text>
                </Stack>
              </Card>

              {/* Right accordions */}
              <Card withBorder radius="md" shadow="sm" bg="gray.0">
                <Accordion variant="separated" radius="md">
                  <Accordion.Item value="module">
                    <Accordion.Control>Module</Accordion.Control>
                    <Accordion.Panel>
                      <Text fz={13} c="dimmed">
                        Placeholder for module info (next step: we'll pull this from debug data if available).
                      </Text>
                    </Accordion.Panel>
                  </Accordion.Item>

                  <Accordion.Item value="logo">
                    <Accordion.Control>Logo</Accordion.Control>
                    <Accordion.Panel>
                      <Text fz={13} c="dimmed">
                        Placeholder for a logo / org badge.
                      </Text>
                    </Accordion.Panel>
                  </Accordion.Item>

                  <Accordion.Item value="agent-info">
                    <Accordion.Control>Agent Info</Accordion.Control>
                    <Accordion.Panel>
                      <Stack gap={6}>
                        <Text fz={13}>
                          <b>Agent Version:</b> {device?.agent_version ?? '-'}
                        </Text>
                        <Text fz={13}>
                          <b>Last Seen:</b> {device?.last_seen_at ? new Date(device.last_seen_at).toLocaleString() : '-'}
                        </Text>
                        <Text fz={13}>
                          <b>Health Status:</b> {health?.status ?? '-'}
                        </Text>
                      </Stack>
                    </Accordion.Panel>
                  </Accordion.Item>
                </Accordion>
              </Card>
            </Stack>
          </SimpleGrid>
        </Tabs.Panel>

        <Tabs.Panel value="policies" pt="md">
          <Stack gap="lg">
            {/* Effective Policy */}
            <Card withBorder radius="md" shadow="sm" bg="gray.0">
              <Group justify="space-between" mb="sm">
                <Text fw={800}>Effective Policy</Text>
                <Badge styles={pillStyles} variant="filled" color="gray">
                  {data?.effective_policy?.mode ?? '—'}
                </Badge>
              </Group>

              <Text fz={13}>
                <b>Name:</b> {effectivePolicyName}
              </Text>
              <Text fz={13} c="dimmed">
                This is the final policy after resolving assignments + priority.
              </Text>
            </Card>

            {/* Assignments */}
            <Card withBorder radius="md" shadow="sm" bg="gray.0">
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
                            {a.is_active ? 'Active' : 'Inactive'}
                          </Badge>
                        </Table.Td>
                      </Table.Tr>
                    ))
                  )}
                </Table.Tbody>
              </Table>
            </Card>
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="tasks" pt="md">
          {/* PREFLIGHT SUMMARY SECTION */}
          <Card withBorder radius="md" shadow="sm" bg="gray.0" mb="lg">
            <Group justify="space-between" align="flex-start" mb="sm">
              <Text fw={800}>Preflight Summary</Text>
              <Button
                size="xs"
                variant="light"
                disabled={!tenantId}
                loading={enqueuePreflight.isPending}
                onClick={() => enqueuePreflight.mutate()}
              >
                Run Preflight Now
              </Button>
            </Group>

            {(() => {
              // Use the fetched detail (with output) when available; fall back to list item metadata
              const latestPreflight = latestPreflightDetailQuery.data || latestPreflightFromList
              const latestPreflightStatus = String(latestPreflight?.status || '').toLowerCase()
              const { parsed: preflightParsed, rawJson: preflightRawJson } = parseCommandOutput(
                latestPreflight?.output
              )

              if (!latestPreflight) {
                return (
                  <Text c="dimmed" fz={13}>
                    No preflight summary available yet. Click "Run Preflight Now" to collect one.
                  </Text>
                )
              }

              return (
                <>
                  <Group gap="sm" mb="sm">
                    <Badge styles={pillStyles} color={commandStatusColor(latestPreflight.status)} variant="filled">
                      {latestPreflight.status}
                    </Badge>
                    <Text fz={12} c="dimmed">
                      {latestPreflight.created_at ? new Date(latestPreflight.created_at).toLocaleString() : '—'}
                    </Text>
                  </Group>

                  {latestPreflightStatus === 'succeeded' ? (
                    preflightParsed || preflightRawJson ? (
                      <Card withBorder padding="sm" radius="sm" bg="white">
                        {preflightParsed ? (
                          <PreflightReportViewer data={preflightParsed} rawJson={preflightRawJson || '{}'} />
                        ) : (
                          <pre style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{preflightRawJson || '(none)'}</pre>
                        )}
                      </Card>
                    ) : (
                      <Text c="dimmed" fz={13}>
                        Preflight command succeeded but no output data is available yet.
                      </Text>
                    )
                  ) : latestPreflightStatus === 'failed' && latestPreflight.error ? (
                    <>
                      <Text fw={600} mb="xs" c="red">
                        Error
                      </Text>
                      <Card withBorder padding="sm" radius="sm" bg="white">
                        <pre style={{ whiteSpace: 'pre-wrap', margin: 0, color: '#d73937' }}>
                          {latestPreflight.error}
                        </pre>
                      </Card>
                    </>
                  ) : (
                    <Text c="dimmed" fz={13}>
                      Preflight command is {latestPreflight.status}…
                    </Text>
                  )}
                </>
              )
            })()}
          </Card>

          {/* COMMANDS SECTION (existing) */}
          <Card withBorder radius="md" shadow="sm" bg="gray.0">
            <Group justify="space-between" mb="sm">
              <Text fw={800}>Commands</Text>
              <Group gap="xs">
                <Button
                  size="xs"
                  variant="light"
                  disabled={!tenantId}
                  loading={enqueueTriggerRun.isPending}
                  onClick={() => enqueueTriggerRun.mutate()}
                >
                  Enqueue Trigger Run
                </Button>
                <Button
                  size="xs"
                  variant="light"
                  disabled={!tenantId}
                  loading={enqueueDiagnostics.isPending}
                  onClick={() => enqueueDiagnostics.mutate()}
                >
                  Collect Diagnostics
                </Button>
                <Button
                  size="xs"
                  variant="light"
                  disabled={!tenantId}
                  loading={enqueuePreflight.isPending}
                  onClick={() => enqueuePreflight.mutate()}
                >
                  Preflight Summary
                </Button>
                <Button
                  size="xs"
                  variant="light"
                  disabled={!tenantId}
                  onClick={() => setRunScriptOpen(true)}
                >
                  Run Library Script
                </Button>
              </Group>
            </Group>

            {commandsQuery.isError ? (
              <Text c="red" fz={13} mb="sm">
                Failed to load commands
              </Text>
            ) : null}

            {commandsQuery.isLoading ? (
              <Text c="dimmed" fz={13}>
                Loading commands…
              </Text>
            ) : commandList.length === 0 ? (
              <Text c="dimmed" fz={13}>
                No commands yet.
              </Text>
            ) : (
              <Table verticalSpacing="xs" highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Type</Table.Th>
                    <Table.Th>Status</Table.Th>
                    <Table.Th>Created</Table.Th>
                    <Table.Th>Expires</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {commandList.map((cmd) => (
                    <Table.Tr
                      key={cmd.id}
                      onClick={() => setSelectedCommandId(cmd.id)}
                      style={{ cursor: 'pointer', backgroundColor: cmd.id === selectedCommandId ? '#f6f6f6' : undefined }}
                    >
                      <Table.Td>
                        <Text fw={700}>{cmd.type}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Badge styles={pillStyles} color={commandStatusColor(cmd.status)} variant="filled">
                          {cmd.status}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        <Text fz={12}>{cmd.created_at ? new Date(cmd.created_at).toLocaleString() : '—'}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Text fz={12}>{cmd.expires_at ? new Date(cmd.expires_at).toLocaleString() : '—'}</Text>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            )}

            {selectedCommand ? (
              <Card withBorder radius="md" shadow="xs" mt="md">
                <Group justify="space-between" mb="sm">
                  <Text fw={700}>Command Detail</Text>
                  <Group gap="xs">
                    <Badge styles={pillStyles} color={commandStatusColor(selectedCommand.status)} variant="filled">
                      {selectedCommand.status}
                    </Badge>
                    {canCancel ? (
                      <Button
                        size="xs"
                        variant="light"
                        loading={cancelCommand.isPending}
                        onClick={() => selectedCommandId && cancelCommand.mutate(selectedCommandId)}
                      >
                        Cancel
                      </Button>
                    ) : null}
                    {canRetry ? (
                      <Button
                        size="xs"
                        variant="light"
                        loading={retryCommand.isPending}
                        onClick={() => selectedCommandId && retryCommand.mutate(selectedCommandId)}
                      >
                        Retry
                      </Button>
                    ) : null}
                  </Group>
                </Group>

                <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm" mb="sm">
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Created
                    </Text>
                    <Text fz={13}>{selectedCommand.created_at ? new Date(selectedCommand.created_at).toLocaleString() : '—'}</Text>
                  </Box>
                  <Box>
                    <Text c="gray.6" fz={11} tt="uppercase">
                      Expires
                    </Text>
                    <Text fz={13}>{selectedCommand.expires_at ? new Date(selectedCommand.expires_at).toLocaleString() : '—'}</Text>
                  </Box>
                </SimpleGrid>

                <Text fw={600} mb="xs">
                  Output
                </Text>
                <Card withBorder padding="sm" radius="sm" mb="sm" bg="white">
              {selectedCommand.type === 'one_off' &&
                  (selectedCommand.payload as any)?.op === 'preflight_summary' ? (
                  (() => {
                    const { parsed, rawJson } = parseCommandOutput(selectedCommand.output)
                    if (parsed) {
                      return <PreflightReportViewer data={parsed} rawJson={rawJson || '{}'} />
                    }
                    return <pre style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{rawJson || '(none)'}</pre>
                  })()
                ) : (
                  <pre style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{selectedCommand.output || '(none)'}</pre>
                )}
              </Card>

                <Text fw={600} mb="xs">
                  Error
                </Text>
                <Card withBorder padding="sm" radius="sm" bg="white">
                  <pre style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{selectedCommand.error || '(none)'}</pre>
                </Card>
              </Card>
            ) : null}
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="history" pt="md">
          <Text c="dimmed">Next: show recent runs here.</Text>
        </Tabs.Panel>

        <Tabs.Panel value="raw" pt="md">
          <Text fw={800} fz={20}>
            Device Debug (Raw)
          </Text>
          <Text c="dimmed" mb="sm">
            This page uses <code>GET /api/v1/admin/devices/{deviceId ?? '{id}'}/debug</code>
          </Text>

          {healthUnavailable ? (
            <div
              style={{
                border: '1px solid #F59E0B',
                backgroundColor: '#FFFBEB',
                color: '#92400E',
                padding: '12px',
                borderRadius: '8px',
                marginBottom: '16px',
              }}
            >
              <strong>Health data is not available on server.</strong> Ensure the device agent is running and has
              performed a heartbeat or run. On the device, run:{' '}
              <code> baseliner-agent health show --state-dir &lt;state-dir&gt;</code> and{' '}
              <code> baseliner-agent run-once --server &lt;server&gt</code>
            </div>
          ) : null}

          <h3>Summary</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data?.device, null, 2)}</pre>

          <h3>Assignments</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify((data as any)?.assignments, null, 2)}</pre>

          <h3>Effective policy</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify((data as any)?.effective_policy, null, 2)}</pre>

          <h3>Last run</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify((data as any)?.last_run, null, 2)}</pre>

          <h3>Last run items</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify((data as any)?.last_run_items, null, 2)}</pre>
        </Tabs.Panel>
      </Tabs>

      <RunLibraryScriptModal
        opened={runScriptOpen}
        onClose={() => setRunScriptOpen(false)}
        onSubmit={handleRunScript}
        deviceCount={1}
      />
    </Stack>
  )
}
