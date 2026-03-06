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
import { getRunDetail, type RunDetailResponse, type RunItemDetail } from '../../lib/api'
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
  const totalItems = data.items.length
  const failedItems = data.items.filter((item) => failureStatuses.has(String(item.status_validate ?? '').toLowerCase()))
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
    `Items: ${totalItems} total, ${failedItems.length} failed`,
    `Failed items: ${failedItems.length ? `${failedList}${failureSuffix}` : 'None'}`,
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
  const [logSearch, setLogSearch] = useState('')
  const [logLevel, setLogLevel] = useState<string | null>(null)

  const [debouncedLogSearch] = useDebouncedValue(logSearch, 250)

  useEffect(() => {
    if (!runId || !opened) return
    let mounted = true
    const load = async () => {
      setLoading(true)
      setError(null)
      try {
        const resp = await getRunDetail(runId)
        if (mounted) setData(resp)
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
    }
  }, [opened])

  const logItems = useMemo<LogEvent[]>(() => {
    if (!data) return []
    return data.logs.map((log) => ({
      id: log.id,
      ts: log.ts,
      level: log.level as LogEvent['level'],
      message: log.message,
      data: log.data,
      run_id: data.id,
      run_item_id: log.run_item_id ?? null,
      device_id: data.device_id,
    }))
  }, [data])

  const filteredLogs = useMemo(() => {
    if (!logItems.length) return []
    const searchTerm = debouncedLogSearch.trim().toLowerCase()
    return logItems.filter((log) => {
      if (logLevel && log.level !== logLevel) return false
      if (!searchTerm) return true
      const haystack = `${log.message} ${JSON.stringify(log.data)}`.toLowerCase()
      return haystack.includes(searchTerm)
    })
  }, [debouncedLogSearch, logItems, logLevel])

  const durationSeconds = useMemo(() => {
    if (!data?.started_at) return null
    const start = new Date(data.started_at).getTime()
    const end = data.ended_at ? new Date(data.ended_at).getTime() : Date.now()
    return Math.max(0, Math.round((end - start) / 1000))
  }, [data])

  const policyHash = resolvePolicyHash(data)
  const deviceLabel = data ? deviceNameById[data.device_id] ?? data.device_id : '—'

  const handleDownload = () => {
    if (!data) return
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `run-${data.id}.json`
    link.click()
    URL.revokeObjectURL(url)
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
                <Text fw={600} fz={13}>
                  Run items
                </Text>
                {data.items.length === 0 ? (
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
                        {data.items.map((item) => (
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
                {filteredLogs.length === 0 ? (
                  <Text c="dimmed">No logs match the selected filters.</Text>
                ) : (
                  <LogTable items={filteredLogs} deviceNameById={deviceNameById} />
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
                  <Button variant="light" onClick={handleDownload}>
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
