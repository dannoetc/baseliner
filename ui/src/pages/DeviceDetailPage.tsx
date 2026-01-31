import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { enqueueDeviceCommand } from '../lib/adminApi'
import { notifications } from '@mantine/notifications'
import { loadSession } from '../lib/auth'

import {
  ActionIcon,
  Accordion,
  Badge,
  Box,
  Card,
  Divider,
  Group,
  Menu,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  ScrollArea,
  Loader,
  rem,
} from '@mantine/core'

import RunDetailDrawer from './RunDetailDrawer'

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

export type ParsedCommandOutput = {
  parsed: Record<string, unknown> | null
  rawJson: string
}

export function parseCommandOutput(input: unknown): ParsedCommandOutput {
  if (input === null || input === undefined) {
    return { parsed: null, rawJson: '' }
  }

  if (typeof input === 'string') {
    if (!input.trim()) {
      return { parsed: null, rawJson: '' }
    }

    try {
      const parsed = JSON.parse(input)
      if (typeof parsed === 'string') {
        try {
          const nested = JSON.parse(parsed)
          if (nested && typeof nested === 'object') {
            return { parsed: nested as Record<string, unknown>, rawJson: parsed }
          }
        } catch {
          // Fall through to treat as plain string
        }
        return { parsed: null, rawJson: parsed }
      }

      if (parsed && typeof parsed === 'object') {
        return { parsed: parsed as Record<string, unknown>, rawJson: input }
      }
    } catch {
      return { parsed: null, rawJson: input }
    }

    return { parsed: null, rawJson: input }
  }

  if (typeof input === 'object') {
    return { parsed: input as Record<string, unknown>, rawJson: JSON.stringify(input) }
  }

  return { parsed: null, rawJson: String(input) }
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

function asArray<T = any>(value: unknown, key?: string): T[] {
  if (Array.isArray(value)) return value as T[]
  if (key && value && typeof value === 'object' && Array.isArray((value as any)[key])) return (value as any)[key] as T[]
  return []
}

function normalizeStatus(raw?: string) {
  const s = String(raw ?? '').toLowerCase()
  if (['ok', 'pass', 'passed', 'success', 'succeeded'].includes(s)) return 'PASSED'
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

function runStatusColor(status?: string | null) {
  const s = String(status ?? '').toLowerCase()
  if (['succeeded', 'success', 'ok'].includes(s)) return 'olive'
  if (['failed', 'error'].includes(s)) return 'red'
  if (['running', 'in_progress'].includes(s)) return 'blue'
  return 'gray'
}

export default function DeviceDetailPage() {
  const { deviceId } = useParams()

  const debugQuery = useQuery({
    queryKey: ['deviceDebug', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.deviceDebug(deviceId!),
  })

  // Runs list for History tab
  const runsQuery = useQuery({
    queryKey: ['deviceRuns', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.listRuns({ device_id: deviceId, limit: 50, offset: 0 }),
  })

  useEffect(() => {
    if (debugQuery.data?.detail !== undefined) {
      console.debug('Device debug detail', debugQuery.data.detail)
    }
  }, [debugQuery.data?.detail])

  // State for run drawer
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)
  const [runDrawerOpen, setRunDrawerOpen] = useState(false)

  // Derived data (safe before early returns)
  const data = debugQuery.data
  const device = data?.device
  const tenantId = (device as any)?.tenant_id as string | undefined
  const health = device?.health ?? null
  const title = device?.hostname ?? device?.device_key ?? 'Device'
  const healthUnavailable = health === null
  const lastRunItems = (data?.last_run_items ?? []) as DeviceLastRunItem[]
  const tags = coerceStringArray((device as any)?.tags)

  // Assignments might come as an array (your debug response shows that)
  const assignments = asArray<DeviceAssignment>((data as any)?.assignments)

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

      return {
        policyName,
        status: overall,
        checks: items.length,
      }
    })
  }, [lastRunItems])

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

  // ✅ Enforce Now: enqueue a device command
  async function enforceNow() {
    if (!deviceId) return
    if (enforceLoading) return // prevents double-click spam

    setEnforceLoading(true)
    try {
      // 1) Prefer the tenant you’re currently operating under (from session)
      const sessionTenantId = loadSession()?.tenantId

      // 2) Fallback: use the device’s tenant_id from debug payload
      const deviceTenantId = (data as any)?.device?.tenant_id

      const tid = sessionTenantId ?? deviceTenantId

      if (!tid) {
        notifications.show({
          title: 'Missing tenant id',
          message: 'Could not determine tenantId (session + device debug). Cannot enqueue command.',
          color: 'red',
        })
        return
      }

      await enqueueDeviceCommand(tid, deviceId, { type: 'trigger_run' })

      notifications.show({
        title: 'Enforce queued',
        message: 'The device will run on its next check-in.',
      })

      // refresh both: history + debug panel summary
      runsQuery.refetch()
      debugQuery.refetch()
    } catch (e: any) {
      notifications.show({
        title: 'Enforce failed',
        message: e?.detail ? JSON.stringify(e.detail) : String(e),
        color: 'red',
      })
    } finally {
      setEnforceLoading(false)
    }
  }


  const runs = runsQuery.data?.items ?? []
  const [enforceLoading, setEnforceLoading] = useState(false)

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

        {/* Actions menu */}
        <Menu withinPortal position="bottom-end">
          <Menu.Target>
            <ActionIcon variant="subtle" size="lg" aria-label="Actions">
              ⋯
            </ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Label>Device actions</Menu.Label>
            <Menu.Item
              onClick={enforceNow}
              disabled={enforceLoading}
              rightSection={enforceLoading ? <Loader size="xs" /> : null}
            >
              {enforceLoading ? 'Enforcing…' : 'Enforce now'}
            </Menu.Item>

          </Menu.Dropdown>
        </Menu>
      </Group>

      {/* Tabs (Tasks merged into History) */}
      <Tabs defaultValue="overview">
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="policies">Policies</Tabs.Tab>
          <Tabs.Tab value="history">History</Tabs.Tab>
          <Tabs.Tab value="raw">Raw Data</Tabs.Tab>
        </Tabs.List>

        {/* OVERVIEW */}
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

              {/* Accordion */}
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
                          (The “effective policy” name may come from sources; runs often only have a hash.)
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
                    (History tab shows full list)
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
            </Stack>
          </SimpleGrid>
        </Tabs.Panel>

        {/* POLICIES */}
        <Tabs.Panel value="policies" pt="md">
          <Stack gap="lg">
            {/* Effective Policy */}
            <Card withBorder radius="md" shadow="sm" bg="gray.0">
              <Group justify="space-between" mb="sm">
                <Text fw={800}>Effective Policy</Text>
                <Badge styles={pillStyles} variant="filled" color="gray">
                  {effectivePolicyMode}
                </Badge>
              </Group>

              <Text fz={13}>
                <b>Name:</b> {effectivePolicyName}
              </Text>
              <Text fz={13} c="dimmed">
                The debug payload may not include a “final policy name” — sources and assignments are the reliable view.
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

        {/* HISTORY */}
        <Tabs.Panel value="history" pt="md">
          <Stack gap="lg">
            <Card withBorder radius="md" shadow="sm" bg="gray.0">
              <Group justify="space-between" mb="sm">
                <Text fw={800}>Run History</Text>
                <Text c="dimmed" fz={12}>
                  {runs.length} runs (latest 50)
                </Text>
              </Group>

              {runsQuery.isLoading ? (
                <Text c="dimmed">Loading runs…</Text>
              ) : runs.length === 0 ? (
                <Text c="dimmed">No runs found for this device.</Text>
              ) : (
                <ScrollArea h={420}>
                  <Table verticalSpacing="sm" highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Started</Table.Th>
                        <Table.Th>Kind</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Duration</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {runs.map((r: any) => (
                        <Table.Tr
                          key={r.id}
                          style={{ cursor: 'pointer' }}
                          onClick={() => {
                            setSelectedRunId(r.id)
                            setRunDrawerOpen(true)
                            const [enforceLoading, setEnforceLoading] = useState(false);
                          }}

                        >
                          <Table.Td>{r.started_at ? new Date(r.started_at).toLocaleString() : '—'}</Table.Td>
                          <Table.Td>{r.kind ?? '—'}</Table.Td>
                          <Table.Td>
                            <Badge variant="light" color={runStatusColor(r.status)}>
                              {r.status ?? '—'}
                            </Badge>
                          </Table.Td>
                          <Table.Td>
                            {typeof r.duration_ms === 'number'
                              ? r.duration_ms < 1000
                                ? `${r.duration_ms} ms`
                                : `${(r.duration_ms / 1000).toFixed(2)} s`
                              : '—'}
                          </Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              )}
            </Card>

            <RunDetailDrawer
              opened={runDrawerOpen}
              onClose={() => setRunDrawerOpen(false)}
              runId={selectedRunId}
              deviceId={deviceId ?? ''}
              onRetry={enforceNow}
            // onCancel is optional; leave it out until backend supports canceling runs directly
            />
          </Stack>
        </Tabs.Panel>

        {/* RAW */}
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
              performed a heartbeat or run. On the device, run: <code>baseliner-agent health show</code> and{' '}
              <code>baseliner-agent run-once</code>
            </div>
          ) : null}

          <h3>Summary</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.device, null, 2)}</pre>

          <h3>Assignments</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.assignments, null, 2)}</pre>

          <h3>Effective policy</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.effective_policy, null, 2)}</pre>

          <h3>Last run</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.last_run, null, 2)}</pre>

          <h3>Last run items</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.last_run_items, null, 2)}</pre>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
