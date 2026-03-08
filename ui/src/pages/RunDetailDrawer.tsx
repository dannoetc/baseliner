import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Badge,
  Button,
  Card,
  Divider,
  Drawer,
  Group,
  Loader,
  SimpleGrid,
  ScrollArea,
  Spoiler,
  Stack,
  Table,
  Tabs,
  Text,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { apiFetch } from '../lib/api'

type RunItemDetail = {
  id: string
  created_at: string
  status: string
  outcome?: string | null
  result?: string | null
  message?: string | null
  resource_type?: string | null
  resource_id?: string | null
  resource_name?: string | null
  duration_ms?: number | null
  changed?: boolean | null
  reboot_required?: boolean | null
}

type RunLogDetail = {
  id?: string
  ts?: string | null
  level?: string | null
  message?: string | null
  data?: Record<string, unknown> | null
}

type RunDetailResponse = {
  id: string
  status?: string | null
  kind?: string | null
  started_at?: string | null
  ended_at?: string | null
  duration_ms?: number | null
  agent_version?: string | null
  correlation_id?: string | null
  effective_policy_hash?: string | null
  summary?: Record<string, unknown> | null
  items?: RunItemDetail[]
  policy_snapshot?: Record<string, unknown> | null
  logs?: RunLogDetail[]
  validation_mode?: string | null
  drift_suspected?: boolean | null
  last_full_sweep_at?: string | null
  last_observed_state_hash?: string | null
  proof_records?: Array<{
    proof_record_id: string
    framework: string
    control_id: string
    control_title?: string | null
    status: string
    event_at: string
    exposure_duration_seconds?: number | null
  }>
  proof_summary?: Record<string, unknown> | null
}

type Props = {
  opened: boolean
  onClose: () => void
  runId: string | null
  deviceId: string
  onRetry: () => Promise<void>
  onCancel?: () => Promise<void>
}

function asArray<T = unknown>(value: unknown, key?: string): T[] {
  if (Array.isArray(value)) return value as T[]
  if (key && value && typeof value === 'object' && Array.isArray((value as Record<string, unknown>)[key])) {
    return (value as Record<string, unknown>)[key] as T[]
  }
  return []
}

function statusColor(status?: string | null) {
  const s = String(status ?? '').toLowerCase()
  if (['succeeded', 'success', 'ok'].includes(s)) return 'olive'
  if (['running', 'in_progress', 'pending'].includes(s)) return 'blue'
  if (['failed', 'error', 'expired', 'canceled'].includes(s)) return 'red'
  if (['warning'].includes(s)) return 'orange'
  return 'gray'
}

function statusLabel(status?: string | null) {
  return String(status ?? 'unknown').replace(/_/g, ' ').toUpperCase()
}

function formatTime(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString()
}

function formatDurationMs(value?: number | null) {
  if (!value || value <= 0) return '—'
  if (value < 1000) return `${value} ms`
  return `${(value / 1000).toFixed(2)} s`
}

function formatExposure(seconds?: number | null) {
  if (!seconds || seconds <= 0) return '—'
  if (seconds < 60) return `${seconds}s`
  const mins = Math.floor(seconds / 60)
  const hrs = Math.floor(mins / 60)
  if (hrs > 0) return `${hrs}h ${mins % 60}m`
  return `${mins}m`
}

function resolvePolicyHash(run?: RunDetailResponse | null) {
  if (!run) return null
  if (run.effective_policy_hash) return run.effective_policy_hash
  const summaryHash = run.summary?.effective_policy_hash
  if (typeof summaryHash === 'string' && summaryHash) return summaryHash
  const snapshotHash = run.policy_snapshot?.effective_policy_hash
  if (typeof snapshotHash === 'string' && snapshotHash) return snapshotHash
  const policyHash = run.policy_snapshot?.hash
  if (typeof policyHash === 'string' && policyHash) return policyHash
  return null
}

function truncateHash(value?: string | null) {
  if (!value) return '—'
  if (value.length <= 16) return value
  return `${value.slice(0, 8)}...${value.slice(-8)}`
}

export default function RunDetailDrawer({
  opened,
  onClose,
  runId,
  deviceId,
  onRetry,
  onCancel,
}: Props) {
  const runQuery = useQuery({
    queryKey: ['runDetail', runId],
    enabled: !!runId && opened,
    queryFn: () => apiFetch<RunDetailResponse>(`/api/v1/admin/runs/${runId}`),
    retry: false,
  })

  const run = runQuery.data
  const policyHash = resolvePolicyHash(run)
  const items = asArray<RunItemDetail>(run?.items, 'items')
  const logs = asArray<RunLogDetail>(run?.logs, 'logs')
  const proofRecords = asArray<{
    proof_record_id: string
    framework: string
    control_id: string
    control_title?: string | null
    status: string
    event_at: string
    exposure_duration_seconds?: number | null
  }>(run?.proof_records, 'proof_records')
  const failedItems = items.filter((item) => ['failed', 'error', 'fail'].includes(String(item.status).toLowerCase()))

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      size="xl"
      padding="lg"
      title={
        <Group justify="space-between" w="100%" wrap="nowrap">
          <Stack gap={0}>
            <Text fw={800}>Run details</Text>
            <Text fz={12} c="dimmed">
              {runId ?? '—'}
            </Text>
          </Stack>
          <Badge color={statusColor(run?.status)} variant="light">
            {statusLabel(run?.status)}
          </Badge>
        </Group>
      }
    >
      {runQuery.isLoading ? (
        <Group justify="center" py="xl">
          <Loader />
        </Group>
      ) : runQuery.isError ? (
        <Text c="red">Unable to load run details.</Text>
      ) : run ? (
        <Stack gap="md">
          <Card withBorder radius="md" bg="gray.0">
            <Group justify="space-between" align="flex-start">
              <Stack gap={2}>
                <Text fw={700}>{run.kind ?? 'apply'}</Text>
                <Text size="xs" c="dimmed">
                  Device {deviceId}
                </Text>
                <Text size="xs" c="dimmed">
                  Started {formatTime(run.started_at)} • Ended {formatTime(run.ended_at)}
                </Text>
              </Stack>
              <Group gap={6}>
                <Badge variant="outline" color="gray">
                  {formatDurationMs(run.duration_ms)}
                </Badge>
                <Badge variant="outline" color={failedItems.length > 0 ? 'red' : 'olive'}>
                  {failedItems.length} failed items
                </Badge>
              </Group>
            </Group>

            <Divider my="sm" />
            <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
              <div>
                <Text size="xs" c="dimmed">
                  Agent version
                </Text>
                <Text size="sm" fw={600}>
                  {run.agent_version ?? '—'}
                </Text>
              </div>
              <div>
                <Text size="xs" c="dimmed">
                  Correlation ID
                </Text>
                <Text size="sm" fw={600}>
                  {run.correlation_id ?? '—'}
                </Text>
              </div>
              <div>
                <Text size="xs" c="dimmed">
                  Effective policy hash
                </Text>
                <Text size="sm" fw={600}>
                  {policyHash ?? '—'}
                </Text>
              </div>
            </SimpleGrid>

            <Divider my="sm" />
            <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
              <div>
                <Text size="xs" c="dimmed">
                  Validation mode
                </Text>
                <Text size="sm" fw={600}>
                  {run.validation_mode ?? 'full'}
                </Text>
              </div>
              <div>
                <Text size="xs" c="dimmed">
                  Drift suspected
                </Text>
                <Text size="sm" fw={600}>
                  {run.drift_suspected == null ? '—' : run.drift_suspected ? 'Yes' : 'No'}
                </Text>
              </div>
              <div>
                <Text size="xs" c="dimmed">
                  Last full sweep
                </Text>
                <Text size="sm" fw={600}>
                  {formatTime(run.last_full_sweep_at)}
                </Text>
              </div>
              <div>
                <Text size="xs" c="dimmed">
                  State hash
                </Text>
                <Text size="sm" fw={600}>
                  {truncateHash(run.last_observed_state_hash)}
                </Text>
              </div>
            </SimpleGrid>

            {proofRecords.length ? (
              <>
                <Divider my="sm" />
                <Stack gap="xs">
                  <Group justify="space-between">
                    <Text size="sm" fw={700}>
                      Proof of Control
                    </Text>
                    <Badge variant="outline" color="teal">
                      {proofRecords.length} records
                    </Badge>
                  </Group>
                  <Table striped>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Control</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Exposure</Table.Th>
                        <Table.Th>Event</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {proofRecords.slice(0, 6).map((record) => (
                        <Table.Tr key={record.proof_record_id}>
                          <Table.Td>
                            <Text size="sm">
                              {record.framework} {record.control_id}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {record.control_title || 'Control snapshot'}
                            </Text>
                          </Table.Td>
                          <Table.Td>
                            <Badge color={record.status === 'noncompliant' ? 'red' : 'green'} variant="light">
                              {record.status.replaceAll('_', ' ')}
                            </Badge>
                          </Table.Td>
                          <Table.Td>{formatExposure(record.exposure_duration_seconds)}</Table.Td>
                          <Table.Td>{formatTime(record.event_at)}</Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </Stack>
              </>
            ) : null}

            <Group justify="flex-end" mt="md">
              <Button
                size="xs"
                variant="light"
                onClick={() => {
                  void onRetry()
                    .then(() => {
                      notifications.show({
                        title: 'Retry queued',
                        message: 'A new run was queued for this device.',
                      })
                    })
                    .catch((error: unknown) => {
                      notifications.show({
                        title: 'Retry failed',
                        message: error instanceof Error ? error.message : String(error),
                        color: 'red',
                      })
                    })
                }}
              >
                Retry run
              </Button>
              <Button
                size="xs"
                variant="default"
                disabled={!onCancel}
                onClick={() => {
                  if (!onCancel) return
                  void onCancel()
                    .then(() => {
                      notifications.show({
                        title: 'Cancel requested',
                        message: 'Cancel was sent for this run (if supported).',
                      })
                    })
                    .catch((error: unknown) => {
                      notifications.show({
                        title: 'Cancel failed',
                        message: error instanceof Error ? error.message : String(error),
                        color: 'red',
                      })
                    })
                }}
              >
                Cancel
              </Button>
            </Group>
          </Card>

          <Tabs defaultValue="items">
            <Tabs.List>
              <Tabs.Tab value="items">Items</Tabs.Tab>
              <Tabs.Tab value="logs">Logs</Tabs.Tab>
              <Tabs.Tab value="raw">Raw</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="items" pt="md">
              <Card withBorder radius="md" bg="gray.0">
                <Group justify="space-between" mb="sm">
                  <Text fw={700}>Run items</Text>
                  <Text size="xs" c="dimmed">
                    {items.length} total
                  </Text>
                </Group>
                {items.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    No run items recorded for this run.
                  </Text>
                ) : (
                  <ScrollArea h={340}>
                    <Table verticalSpacing="sm" highlightOnHover>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Resource</Table.Th>
                          <Table.Th>Status</Table.Th>
                          <Table.Th>Changed</Table.Th>
                          <Table.Th>Reboot</Table.Th>
                          <Table.Th>Duration</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {items.map((item) => (
                          <Table.Tr key={item.id}>
                            <Table.Td>
                              <Stack gap={0}>
                                <Text fw={700} size="sm">
                                  {item.resource_name ?? item.resource_id ?? '—'}
                                </Text>
                                <Text size="xs" c="dimmed">
                                  {item.resource_type ?? '—'}
                                </Text>
                              </Stack>
                            </Table.Td>
                            <Table.Td>
                              <Badge variant="light" color={statusColor(item.status)}>
                                {statusLabel(item.status)}
                              </Badge>
                            </Table.Td>
                            <Table.Td>{item.changed ? 'Yes' : 'No'}</Table.Td>
                            <Table.Td>{item.reboot_required ? 'Yes' : 'No'}</Table.Td>
                            <Table.Td>{formatDurationMs(item.duration_ms)}</Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                  </ScrollArea>
                )}
              </Card>
            </Tabs.Panel>

            <Tabs.Panel value="logs" pt="md">
              <Card withBorder radius="md" bg="gray.0">
                {logs.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    No logs available.
                  </Text>
                ) : (
                  <ScrollArea h={420}>
                    <Stack gap="xs">
                      {logs.map((log, idx) => (
                        <Card key={`${log.id ?? idx}`} withBorder radius="sm" p="sm">
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Stack gap={2}>
                              <Text size="sm" fw={600}>
                                {log.message || 'No message'}
                              </Text>
                              <Text size="xs" c="dimmed">
                                {formatTime(log.ts)}
                              </Text>
                            </Stack>
                            <Badge variant="light" color={statusColor(log.level)}>
                              {statusLabel(log.level)}
                            </Badge>
                          </Group>
                          {log.data && Object.keys(log.data).length > 0 ? (
                            <Spoiler maxHeight={120} showLabel="Show data" hideLabel="Hide data">
                              <pre
                                style={{
                                  margin: 0,
                                  marginTop: 8,
                                  whiteSpace: 'pre-wrap',
                                  fontFamily:
                                    'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace',
                                  fontSize: 11,
                                }}
                              >
                                {JSON.stringify(log.data, null, 2)}
                              </pre>
                            </Spoiler>
                          ) : null}
                        </Card>
                      ))}
                    </Stack>
                  </ScrollArea>
                )}
              </Card>
            </Tabs.Panel>

            <Tabs.Panel value="raw" pt="md">
              <Card withBorder radius="md" bg="gray.0">
                <Text fw={700} mb="sm">
                  Raw run JSON
                </Text>
                <ScrollArea h={520}>
                  <pre
                    style={{
                      margin: 0,
                      whiteSpace: 'pre-wrap',
                      fontFamily:
                        'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace',
                      fontSize: 11,
                    }}
                  >
                    {JSON.stringify(run, null, 2)}
                  </pre>
                </ScrollArea>
              </Card>
            </Tabs.Panel>
          </Tabs>
        </Stack>
      ) : null}
    </Drawer>
  )
}
