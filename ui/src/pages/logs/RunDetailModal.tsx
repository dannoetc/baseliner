import { useEffect, useMemo, useState } from 'react'
import {
  Anchor,
  Alert,
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Loader,
  Modal,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import LogTable from '../../components/LogTable'
import type { LogEvent } from '../../api/logs'
import {
  getRunDetail,
  listRunItems,
  listRunLogs,
  type RunDetailResponse,
  type RunItemDetail,
} from '../../lib/api'
import classes from './RunDetailModal.module.css'
import modalClasses from '../../styles/modalChrome.module.css'

const statusColor: Record<string, string> = {
  succeeded: 'green',
  success: 'green',
  ok: 'green',
  running: 'blue',
  in_progress: 'blue',
  failed: 'red',
  fail: 'red',
  partial: 'yellow',
  warning: 'yellow',
}

const failureStatuses = new Set(['failed', 'fail', 'error'])
const RUN_ITEMS_PAGE_LIMIT = 100
const RUN_LOGS_PAGE_LIMIT = 100

const formatTimestamp = (value?: string | null) => {
  if (!value) return '—'
  return new Date(value).toLocaleString()
}

const formatDuration = (started?: string | null, ended?: string | null) => {
  if (!started) return '—'
  const start = new Date(started).getTime()
  const end = ended ? new Date(ended).getTime() : Date.now()
  const seconds = Math.max(0, Math.round((end - start) / 1000))
  return `${seconds}s`
}

const resolvePolicyHash = (data: RunDetailResponse | null) => {
  if (!data) return null
  const summaryHash = data.summary?.effective_policy_hash
  if (typeof summaryHash === 'string' && summaryHash) return summaryHash
  const snapshotHash = data.policy_snapshot?.effective_policy_hash
  if (typeof snapshotHash === 'string' && snapshotHash) return snapshotHash
  const policyHash = data.policy_snapshot?.hash
  if (typeof policyHash === 'string' && policyHash) return policyHash
  return null
}

const resolveValidationMode = (data: RunDetailResponse | null) => {
  if (!data) return null
  const mode = data.validation_mode ?? data.summary?.validation_mode ?? data.summary?.validationMode
  return typeof mode === 'string' && mode ? mode : null
}

const resolveDriftSuspected = (data: RunDetailResponse | null) => {
  if (!data) return null
  const raw =
    data.drift_suspected ?? data.summary?.drift_suspected ?? data.summary?.driftSuspected ?? null
  if (typeof raw === 'boolean') return raw
  if (typeof raw === 'number') return raw !== 0
  if (typeof raw === 'string') {
    const normalized = raw.trim().toLowerCase()
    if (['true', '1', 'yes'].includes(normalized)) return true
    if (['false', '0', 'no'].includes(normalized)) return false
  }
  return null
}

const resolveLastFullSweepAt = (data: RunDetailResponse | null) => {
  if (!data) return null
  const value = data.last_full_sweep_at ?? data.summary?.last_full_sweep_at ?? data.summary?.lastFullSweepAt
  return typeof value === 'string' && value ? value : null
}

const resolveStateHash = (data: RunDetailResponse | null) => {
  if (!data) return null
  const value =
    data.last_observed_state_hash ??
    data.summary?.last_observed_state_hash ??
    data.summary?.lastObservedStateHash ??
    data.summary?.observed_state_hash ??
    data.summary?.observedStateHash
  return typeof value === 'string' && value ? value : null
}

const truncateHash = (value?: string | null) => {
  if (!value) return '—'
  if (value.length <= 16) return value
  return `${value.slice(0, 8)}...${value.slice(-8)}`
}

const resolveItemMessage = (item: RunItemDetail) => {
  const error = item.error ?? {}
  const message = (error as { message?: string }).message
  if (message) return message
  const detail = (error as { detail?: string }).detail
  if (detail) return detail
  return ''
}

const buildSummaryText = (
  data: RunDetailResponse,
  deviceLabel: string,
  policyHash: string | null
) => {
  const totalItems = data.items_total ?? data.items.length
  const summaryFailedCount = Number(data.summary?.items_failed ?? data.summary?.failed_items ?? 0)
  const previewFailedItems = data.items.filter((item) =>
    failureStatuses.has(String(item.status_validate ?? '').toLowerCase())
  )
  const failedCount = Number.isFinite(summaryFailedCount) && summaryFailedCount > 0
    ? summaryFailedCount
    : previewFailedItems.length
  const failedItems = previewFailedItems
  const failedList = failedItems
    .map((item) => `${item.resource_type}:${item.resource_id}`)
    .slice(0, 20)
    .join(', ')
  const failureSuffix = failedItems.length > 20 ? ` (+${failedItems.length - 20} more)` : ''
  return [
    `Run ${data.id}`,
    `Device: ${deviceLabel}`,
    `Status: ${data.status}`,
    `Started: ${formatTimestamp(data.started_at)}`,
    `Ended: ${formatTimestamp(data.ended_at)}`,
    `Duration: ${formatDuration(data.started_at, data.ended_at)}`,
    `Policy hash: ${policyHash ?? 'Not reported'}`,
    `Validation mode: ${resolveValidationMode(data) ?? 'full'}`,
    `Drift suspected: ${
      resolveDriftSuspected(data) == null ? 'Not reported' : resolveDriftSuspected(data) ? 'Yes' : 'No'
    }`,
    `Last full sweep: ${formatTimestamp(resolveLastFullSweepAt(data))}`,
    `Observed state hash: ${resolveStateHash(data) ?? 'Not reported'}`,
    `Items: ${totalItems} total, ${failedCount} failed`,
    `Failed items preview: ${failedItems.length ? `${failedList}${failureSuffix}` : 'None'}`,
  ].join('\n')
}

export default function RunDetailModal({
  runId,
  opened,
  onClose,
  deviceNameById = {},
}: {
  runId: string | null
  opened: boolean
  onClose: () => void
  deviceNameById?: Record<string, string>
}) {
  const [data, setData] = useState<RunDetailResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [downloading, setDownloading] = useState(false)
  const [itemRows, setItemRows] = useState<RunItemDetail[]>([])
  const [itemTotal, setItemTotal] = useState(0)
  const [itemOffset, setItemOffset] = useState(0)
  const [itemsLoading, setItemsLoading] = useState(false)
  const [logsLoading, setLogsLoading] = useState(false)
  const [logRows, setLogRows] = useState<LogEvent[]>([])
  const [logTotal, setLogTotal] = useState(0)
  const [logOffset, setLogOffset] = useState(0)
  const [logSearch, setLogSearch] = useState('')
  const [logLevel, setLogLevel] = useState<string | null>(null)

  const [debouncedLogSearch] = useDebouncedValue(logSearch, 250)

  useEffect(() => {
    if (!runId || !opened) return
    let mounted = true
    const load = async () => {
      setLoading(true)
      setError(null)
      setData(null)
      try {
        const resp = await getRunDetail(runId)
        if (mounted) {
          setData(resp)
          setItemRows(resp.items || [])
          setItemTotal(resp.items_total ?? resp.items.length)
          setLogRows(
            (resp.logs || []).map((log) => ({
              id: log.id,
              ts: log.ts,
              level: log.level as LogEvent['level'],
              message: log.message,
              data: log.data,
              run_id: resp.id,
              run_item_id: log.run_item_id ?? null,
              device_id: resp.device_id,
            }))
          )
          setLogTotal(resp.logs_total ?? resp.logs.length)
        }
      } catch (err) {
        if (mounted) setError('Unable to load run detail.')
      } finally {
        if (mounted) setLoading(false)
      }
    }
    load()
    return () => {
      mounted = false
    }
  }, [runId, opened])

  useEffect(() => {
    if (!opened) {
      setLogSearch('')
      setLogLevel(null)
      setItemOffset(0)
      setLogOffset(0)
    }
  }, [opened])

  useEffect(() => {
    setItemOffset(0)
    setLogOffset(0)
  }, [runId])

  useEffect(() => {
    if (!runId || !opened) return
    let mounted = true
    const loadItems = async () => {
      setItemsLoading(true)
      try {
        const resp = await listRunItems(runId, {
          limit: RUN_ITEMS_PAGE_LIMIT,
          offset: itemOffset,
        })
        if (!mounted) return
        setItemRows(resp.items || [])
        setItemTotal(resp.total || 0)
      } catch {
        if (mounted) setError('Unable to load run items.')
      } finally {
        if (mounted) setItemsLoading(false)
      }
    }
    loadItems()
    return () => {
      mounted = false
    }
  }, [itemOffset, opened, runId])

  useEffect(() => {
    if (!runId || !opened) return
    let mounted = true
    const loadLogs = async () => {
      setLogsLoading(true)
      try {
        const resp = await listRunLogs(runId, {
          q: debouncedLogSearch || undefined,
          level: logLevel || undefined,
          limit: RUN_LOGS_PAGE_LIMIT,
          offset: logOffset,
        })
        if (!mounted || !data) return
        setLogRows(
          (resp.items || []).map((log) => ({
            id: log.id,
            ts: log.ts,
            level: log.level as LogEvent['level'],
            message: log.message,
            data: log.data,
            run_id: data.id,
            run_item_id: log.run_item_id ?? null,
            device_id: data.device_id,
          }))
        )
        setLogTotal(resp.total || 0)
      } catch {
        if (mounted) setError('Unable to load run logs.')
      } finally {
        if (mounted) setLogsLoading(false)
      }
    }
    loadLogs()
    return () => {
      mounted = false
    }
  }, [data, debouncedLogSearch, logLevel, logOffset, opened, runId])

  useEffect(() => {
    setLogOffset(0)
  }, [debouncedLogSearch, logLevel, runId])

  const durationSeconds = useMemo(() => {
    if (!data?.started_at) return null
    const start = new Date(data.started_at).getTime()
    const end = data.ended_at ? new Date(data.ended_at).getTime() : Date.now()
    return Math.max(0, Math.round((end - start) / 1000))
  }, [data])

  const itemsFailedCount = useMemo(() => {
    if (!data) return 0
    const summaryFailed = Number(data.summary?.items_failed ?? data.summary?.failed_items ?? 0)
    if (Number.isFinite(summaryFailed) && summaryFailed > 0) return summaryFailed
    return itemRows.filter((item) => failureStatuses.has(String(item.status_validate ?? '').toLowerCase())).length
  }, [data, itemRows])

  const policyHash = resolvePolicyHash(data)
  const deviceLabel = data ? deviceNameById[data.device_id] ?? data.device_id : '—'
  const validationMode = resolveValidationMode(data)
  const driftSuspected = resolveDriftSuspected(data)
  const lastFullSweepAt = resolveLastFullSweepAt(data)
  const stateHash = resolveStateHash(data)

  const handleDownload = async () => {
    if (!data) return
    setDownloading(true)
    try {
      const allItems: RunItemDetail[] = []
      let nextItemOffset = 0
      while (true) {
        const page = await listRunItems(data.id, { limit: RUN_ITEMS_PAGE_LIMIT, offset: nextItemOffset })
        allItems.push(...(page.items || []))
        nextItemOffset += page.items.length
        if (!page.items.length || nextItemOffset >= page.total) break
      }

      const allLogs: LogEvent[] = []
      let nextLogOffset = 0
      while (true) {
        const page = await listRunLogs(data.id, { limit: RUN_LOGS_PAGE_LIMIT, offset: nextLogOffset })
        const mapped = (page.items || []).map((log) => ({
          id: log.id,
          ts: log.ts,
          level: log.level as LogEvent['level'],
          message: log.message,
          data: log.data,
          run_id: data.id,
          run_item_id: log.run_item_id ?? null,
          device_id: data.device_id,
        }))
        allLogs.push(...mapped)
        nextLogOffset += page.items.length
        if (!page.items.length || nextLogOffset >= page.total) break
      }

      const downloadPayload = {
        ...data,
        items: allItems,
        logs: allLogs,
        items_truncated: false,
        logs_truncated: false,
      }
      const blob = new Blob([JSON.stringify(downloadPayload, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `run-${data.id}.json`
      link.click()
      URL.revokeObjectURL(url)
    } catch {
      notifications.show({ message: 'Unable to build full run export.', color: 'red' })
    } finally {
      setDownloading(false)
    }
  }

  const handleCopySummary = async () => {
    if (!data) return
    try {
      const summary = buildSummaryText(data, deviceLabel, policyHash)
      await navigator.clipboard.writeText(summary)
      notifications.show({ message: 'Run summary copied to clipboard.' })
    } catch {
      notifications.show({ message: 'Unable to copy summary.', color: 'red' })
    }
  }

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Run Detail"
      size="72rem"
      padding="lg"
      classNames={{ body: `${modalClasses.modalBody} ${classes.modalBody}` }}
      centered
    >
      {loading && (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      )}
      {error && <Alert color="red">{error}</Alert>}
      {data && (
        <Stack gap="md" className={`${modalClasses.shell} ${classes.shell}`}>
          <Card withBorder radius="md" className={`${modalClasses.headerCard} ${classes.heroCard}`}>
            <Group justify="space-between" align="flex-start">
              <Stack gap={2}>
                <Text className={classes.heroTitle}>{data.id}</Text>
                <Text className={modalClasses.headerMeta}>
                  {deviceLabel} • {formatTimestamp(data.started_at)}
                </Text>
                <Text className={modalClasses.headerMeta}>
                  Ended: {formatTimestamp(data.ended_at)} • Duration: {formatDuration(data.started_at, data.ended_at)}
                </Text>
              </Stack>
              <Group>
                <Badge color={statusColor[String(data.status ?? 'unknown').toLowerCase()] ?? 'gray'} variant="light">
                  {data.status}
                </Badge>
                <Badge variant="outline">
                  {data.items_total ?? data.items.length} items
                </Badge>
                <Badge variant="outline">
                  {data.logs_total ?? data.logs.length} logs
                </Badge>
                {durationSeconds !== null && <Badge variant="outline">{durationSeconds}s</Badge>}
              </Group>
            </Group>
          </Card>

          <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
            <Text className={modalClasses.sectionTitle}>Policy</Text>
            <Text className={modalClasses.headerMeta}>
              Effective policy hash: {policyHash ?? 'Not reported'}
            </Text>
          </Card>

          <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
            <Text className={modalClasses.sectionTitle}>Execution posture</Text>
            <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm" mt="sm">
              <Stack gap={2} className={modalClasses.summaryTile}>
                <Text className={modalClasses.summaryLabel}>Validation mode</Text>
                <Text className={modalClasses.summaryValue}>{validationMode ?? 'full'}</Text>
              </Stack>
              <Stack gap={2} className={modalClasses.summaryTile}>
                <Text className={modalClasses.summaryLabel}>Drift suspected</Text>
                <Text className={modalClasses.summaryValue}>
                  {driftSuspected == null ? '—' : driftSuspected ? 'Yes' : 'No'}
                </Text>
              </Stack>
              <Stack gap={2} className={modalClasses.summaryTile}>
                <Text className={modalClasses.summaryLabel}>Last full sweep</Text>
                <Text className={modalClasses.summaryValue}>
                  {lastFullSweepAt ? formatTimestamp(lastFullSweepAt) : '—'}
                </Text>
              </Stack>
              <Stack gap={2} className={modalClasses.summaryTile}>
                <Text className={modalClasses.summaryLabel}>State hash</Text>
                <Text className={modalClasses.summaryValue}>{truncateHash(stateHash)}</Text>
              </Stack>
            </SimpleGrid>
          </Card>

          <Divider />

          <Tabs defaultValue="results">
            <Tabs.List className={`${modalClasses.tabsList} ${classes.tabsList}`}>
              <Tabs.Tab value="results">Results</Tabs.Tab>
              <Tabs.Tab value="remediation">Remediation timeline</Tabs.Tab>
              <Tabs.Tab value="logs">Logs</Tabs.Tab>
              <Tabs.Tab value="evidence">Evidence</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="results" pt="md">
              <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
              <Stack gap={6}>
                <Group justify="space-between" align="center">
                  <Stack gap={2}>
                    <Text fw={600} fz={13}>
                      Run items
                    </Text>
                    <Text size="xs" c="dimmed">
                      Showing {itemRows.length === 0 ? 0 : itemOffset + 1}-{Math.min(itemOffset + itemRows.length, itemTotal)} of {itemTotal}
                    </Text>
                  </Stack>
                  <Group gap="xs">
                    <Badge variant="light" color={itemsFailedCount > 0 ? 'red' : 'gray'}>
                      {itemsFailedCount} failed
                    </Badge>
                    <Button
                      size="xs"
                      variant="default"
                      disabled={itemOffset === 0 || itemsLoading}
                      onClick={() => setItemOffset((current) => Math.max(0, current - RUN_ITEMS_PAGE_LIMIT))}
                    >
                      Prev
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      disabled={itemOffset + itemRows.length >= itemTotal || itemsLoading}
                      onClick={() => setItemOffset((current) => current + RUN_ITEMS_PAGE_LIMIT)}
                    >
                      Next
                    </Button>
                  </Group>
                </Group>
                {itemsLoading ? (
                  <Group justify="center" py="md"><Loader size="sm" /></Group>
                ) : itemRows.length === 0 ? (
                  <Text c="dimmed">No run items recorded for this run.</Text>
                ) : (
                  <ScrollArea h={320} className={`${modalClasses.tableViewport} ${classes.tableViewport}`}>
                    <Table withTableBorder verticalSpacing="sm" horizontalSpacing="sm">
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Resource</Table.Th>
                          <Table.Th>Validate</Table.Th>
                          <Table.Th>Changed</Table.Th>
                          <Table.Th>Message</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {itemRows.map((item) => (
                          <Table.Tr key={item.id}>
                            <Table.Td>
                              <Stack gap={0}>
                                <Text fw={600} fz={12}>
                                  {item.resource_type}:{item.resource_id}
                                </Text>
                                <Text fz={11} c="dimmed">
                                  {item.name ?? '—'}
                                </Text>
                              </Stack>
                            </Table.Td>
                            <Table.Td>{item.status_validate}</Table.Td>
                            <Table.Td>{item.changed ? 'Yes' : 'No'}</Table.Td>
                            <Table.Td>
                              <Text fz={12} lineClamp={2}>
                                {resolveItemMessage(item) || '—'}
                              </Text>
                            </Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                  </ScrollArea>
                )}
              </Stack>
              </Card>
            </Tabs.Panel>

            <Tabs.Panel value="remediation" pt="md">
              <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
              <Stack gap="sm">
                {data.automation_suppressed ? (
                  <Alert color="yellow" variant="light">
                    Maintenance/audit window is active. Automatic remediation is currently suppressed.
                  </Alert>
                ) : null}
                {(data.remediation_timeline || []).length === 0 ? (
                  <Text c="dimmed">No automated remediation attempts were recorded for this run.</Text>
                ) : (
                  <>
                    <Table withTableBorder verticalSpacing="xs" horizontalSpacing="sm">
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Resource</Table.Th>
                          <Table.Th>Outcome</Table.Th>
                          <Table.Th>Reason</Table.Th>
                          <Table.Th>Human action</Table.Th>
                          <Table.Th>Links</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {(data.remediation_timeline || []).map((timeline) => (
                          <Table.Tr key={timeline.id}>
                            <Table.Td>
                              <Text fz={12}>{timeline.resource_type}:{timeline.resource_id}</Text>
                            </Table.Td>
                            <Table.Td>
                              <Badge
                                color={statusColor[String(timeline.status ?? 'unknown').toLowerCase()] ?? 'gray'}
                                variant="light"
                              >
                                {timeline.status}
                              </Badge>
                            </Table.Td>
                            <Table.Td>
                              <Text fz={12}>{timeline.terminal_reason || timeline.trigger_reason || '—'}</Text>
                            </Table.Td>
                            <Table.Td>
                              <Text fz={12}>
                                {timeline.human_action_required
                                  ? (timeline.human_action_hint || 'Manual intervention required.')
                                  : 'No action required.'}
                              </Text>
                            </Table.Td>
                            <Table.Td>
                              <Group gap={8}>
                                {timeline.evidence_run_id ? (
                                  <Anchor
                                    fz={12}
                                    href={`/api/v1/admin/runs/${timeline.evidence_run_id}/evidence.json`}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                  >
                                    Evidence
                                  </Anchor>
                                ) : null}
                                {timeline.diagnostic_command_id ? (
                                  <Text fz={12} c="dimmed">diag:{timeline.diagnostic_command_id.slice(0, 8)}</Text>
                                ) : null}
                              </Group>
                            </Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>

                    <Text size="xs" c="dimmed">
                      Step-by-step execution log
                    </Text>
                    <ScrollArea h={260} className={`${modalClasses.tableViewport} ${classes.tableViewport}`}>
                    <Table withTableBorder verticalSpacing="sm" horizontalSpacing="sm">
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Resource</Table.Th>
                          <Table.Th>Step</Table.Th>
                          <Table.Th>Status</Table.Th>
                          <Table.Th>Started</Table.Th>
                          <Table.Th>Ended</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {(data.remediation_timeline || []).flatMap((timeline) =>
                          (timeline.steps || []).map((step) => (
                            <Table.Tr key={`${timeline.id}:${step.id}`}>
                              <Table.Td>
                                <Text fz={12}>
                                  {timeline.resource_type}:{timeline.resource_id}
                                </Text>
                              </Table.Td>
                              <Table.Td>
                                <Text fz={12}>
                                  {step.step_ordinal}. {step.step_type}
                                </Text>
                              </Table.Td>
                              <Table.Td>{step.status}</Table.Td>
                              <Table.Td>{formatTimestamp(step.started_at)}</Table.Td>
                              <Table.Td>{formatTimestamp(step.ended_at)}</Table.Td>
                            </Table.Tr>
                          ))
                        )}
                      </Table.Tbody>
                    </Table>
                    </ScrollArea>
                  </>
                )}
              </Stack>
              </Card>
            </Tabs.Panel>

            <Tabs.Panel value="logs" pt="md">
              <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
              <Stack gap="sm">
                <Group grow>
                  <TextInput
                    label="Search logs"
                    placeholder="Search messages or JSON"
                    value={logSearch}
                    onChange={(e) => setLogSearch(e.currentTarget.value)}
                  />
                  <Select
                    label="Severity"
                    placeholder="All levels"
                    clearable
                    data={[
                      { value: 'debug', label: 'Debug' },
                      { value: 'info', label: 'Info' },
                      { value: 'warning', label: 'Warning' },
                      { value: 'error', label: 'Error' },
                    ]}
                    value={logLevel}
                    onChange={setLogLevel}
                  />
                </Group>
                <Group justify="space-between" align="center">
                  <Text size="xs" c="dimmed">
                    Showing {logRows.length === 0 ? 0 : logOffset + 1}-{Math.min(logOffset + logRows.length, logTotal)} of {logTotal}
                  </Text>
                  <Group gap="xs">
                    <Button
                      size="xs"
                      variant="default"
                      disabled={logOffset === 0 || logsLoading}
                      onClick={() => setLogOffset((current) => Math.max(0, current - RUN_LOGS_PAGE_LIMIT))}
                    >
                      Prev
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      disabled={logOffset + logRows.length >= logTotal || logsLoading}
                      onClick={() => setLogOffset((current) => current + RUN_LOGS_PAGE_LIMIT)}
                    >
                      Next
                    </Button>
                  </Group>
                </Group>
                {logsLoading ? (
                  <Group justify="center" py="md"><Loader size="sm" /></Group>
                ) : logRows.length === 0 ? (
                  <Text c="dimmed">No logs match the selected filters.</Text>
                ) : (
                  <LogTable items={logRows} deviceNameById={deviceNameById} />
                )}
              </Stack>
              </Card>
            </Tabs.Panel>

            <Tabs.Panel value="evidence" pt="md">
              <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
              <Stack gap="sm">
                <Text fz={13} c="dimmed">
                  Download or copy evidence from this run for reporting and audits.
                </Text>
                <Group>
                  <Button variant="light" onClick={() => void handleDownload()} loading={downloading}>
                    Download JSON
                  </Button>
                  <Button variant="default" onClick={handleCopySummary}>
                    Copy summary
                  </Button>
                </Group>
              </Stack>
              </Card>
            </Tabs.Panel>
          </Tabs>
        </Stack>
      )}
    </Modal>
  )
}
