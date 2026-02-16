import { useEffect, useMemo, useState } from 'react'
import {
  ActionIcon,
  Badge,
  Button,
  Group,
  Loader,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconCopy, IconExternalLink } from '@tabler/icons-react'
import { useSearchParams } from 'react-router-dom'
import { notifications } from '@mantine/notifications'
import { listRunsWithFilters, type RunSummary } from '../../lib/api'
import RunDetailModal from './RunDetailModal'
import { useDeviceMap } from './useDeviceMap'
import QueryStateCard from '../../components/states/QueryStateCard'

const STATUS_COLORS: Record<string, string> = {
  succeeded: 'green',
  success: 'green',
  ok: 'green',
  running: 'blue',
  in_progress: 'blue',
  failed: 'red',
  fail: 'red',
  partial: 'yellow',
  warning: 'yellow',
  unknown: 'gray',
}

const formatDuration = (started?: string | null, ended?: string | null) => {
  if (!started) return '—'
  const start = new Date(started).getTime()
  const end = ended ? new Date(ended).getTime() : Date.now()
  const seconds = Math.max(0, Math.round((end - start) / 1000))
  return `${seconds}s`
}

const getSummaryCount = (summary: Record<string, unknown> | undefined, key: string) => {
  if (!summary) return 0
  const val = summary[key]
  return typeof val === 'number' ? val : 0
}

const TIME_RANGE_OPTIONS = [
  { value: '24h', label: 'Last 24h', ms: 24 * 60 * 60 * 1000 },
  { value: '7d', label: 'Last 7 days', ms: 7 * 24 * 60 * 60 * 1000 },
  { value: '30d', label: 'Last 30 days', ms: 30 * 24 * 60 * 60 * 1000 },
]

type TimeRangeValue = '24h' | '7d' | '30d'

export default function RunReportsTab() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [total, setTotal] = useState(0)
  const [selectedRun, setSelectedRun] = useState<string | null>(null)
  const [deviceId, setDeviceId] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const [timeRange, setTimeRange] = useState<TimeRangeValue>('7d')
  const [kind, setKind] = useState<string | null>(null)
  const [deviceSearch, setDeviceSearch] = useState('')

  const [debouncedDeviceSearch] = useDebouncedValue(deviceSearch, 250)
  const { deviceNameById, deviceOptions } = useDeviceMap()

  const limit = 50

  const rangeStart = useMemo(() => {
    const entry = TIME_RANGE_OPTIONS.find((option) => option.value === timeRange)
    if (!entry) return null
    return new Date(Date.now() - entry.ms)
  }, [timeRange])

  const rangeStartIso = rangeStart?.toISOString()
  const rangeEndIso = new Date().toISOString()

  const filteredDeviceOptions = useMemo(() => {
    if (!debouncedDeviceSearch) return deviceOptions
    const term = debouncedDeviceSearch.toLowerCase()
    return deviceOptions.filter((opt) => opt.label.toLowerCase().includes(term))
  }, [debouncedDeviceSearch, deviceOptions])

  const runMatchesFilters = (run: RunSummary) => {
    if (deviceId && run.device_id !== deviceId) return false
    if (status) {
      const normalized = String(run.status ?? '').toLowerCase()
      if (normalized !== status.toLowerCase()) return false
    }
    if (kind) {
      const normalizedKind = String(run.kind ?? '').toLowerCase()
      if (normalizedKind !== kind.toLowerCase()) return false
    }
    if (rangeStart) {
      if (!run.started_at) return false
      const started = new Date(run.started_at)
      if (started < rangeStart) return false
    }
    return true
  }

  const loadRuns = async (reset = false) => {
    setLoading(true)
    setError(null)
    const currentOffset = reset ? 0 : offset
    try {
      const resp = await listRunsWithFilters({
        limit,
        offset: currentOffset,
        device_id: deviceId || undefined,
        status: status || undefined,
        kind: kind || undefined,
        start_ts: rangeStartIso,
        end_ts: rangeEndIso,
      })
      const filteredItems = resp.items.filter(runMatchesFilters)
      setRuns((prev) => (reset ? filteredItems : [...prev, ...filteredItems]))
      setOffset(currentOffset + resp.items.length)
      setTotal(resp.total ?? 0)
    } catch (err) {
      const statusCode = (err as { status?: number })?.status
      if (statusCode === 404) {
        setError('Runs API is not available for this environment.')
      } else {
        setError('Unable to load runs.')
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setRuns([])
    setOffset(0)
    loadRuns(true)
  }, [deviceId, status, timeRange, kind])

  useEffect(() => {
    const runId = searchParams.get('runId')
    setSelectedRun(runId)
  }, [searchParams])

  const canLoadMore = useMemo(() => runs.length > 0 && offset < total, [runs.length, offset, total])

  const handleOpenRun = (runId: string) => {
    setSelectedRun(runId)
    const params = new URLSearchParams(searchParams)
    params.set('tab', 'runs')
    params.set('runId', runId)
    setSearchParams(params)
  }

  const handleCloseRun = () => {
    setSelectedRun(null)
    const params = new URLSearchParams(searchParams)
    params.delete('runId')
    setSearchParams(params)
  }

  const handleCopyRunId = async (runId: string) => {
    try {
      await navigator.clipboard.writeText(runId)
      notifications.show({ message: 'Run ID copied to clipboard.' })
    } catch {
      notifications.show({ message: 'Unable to copy run ID.', color: 'red' })
    }
  }

  return (
    <Stack gap="md">
      <Stack gap="xs">
        <Group wrap="wrap" align="flex-end">
          <Stack gap={4} style={{ minWidth: 220 }}>
            <Text fw={600} fz={12} c="dimmed">
              Device search
            </Text>
            <TextInput
              placeholder="Search devices"
              value={deviceSearch}
              onChange={(e) => setDeviceSearch(e.currentTarget.value)}
            />
          </Stack>
          <Select
            label="Device"
            placeholder="All devices"
            clearable
            value={deviceId}
            data={filteredDeviceOptions}
            onChange={setDeviceId}
            style={{ minWidth: 260 }}
          />
          <Select
            label="Status"
            placeholder="All statuses"
            clearable
            data={[
              { value: 'succeeded', label: 'Success' },
              { value: 'failed', label: 'Failure' },
              { value: 'running', label: 'In progress' },
              { value: 'partial', label: 'Partial' },
            ]}
            value={status}
            onChange={setStatus}
            style={{ minWidth: 180 }}
          />
          <Select
            label="Time range"
            data={TIME_RANGE_OPTIONS.map((opt) => ({ value: opt.value, label: opt.label }))}
            value={timeRange}
            onChange={(value) => setTimeRange((value as TimeRangeValue) ?? '7d')}
            style={{ minWidth: 180 }}
          />
          <Select
            label="Kind"
            placeholder="All kinds"
            clearable
            data={[
              { value: 'apply', label: 'Apply' },
              { value: 'heartbeat', label: 'Heartbeat' },
            ]}
            value={kind}
            onChange={setKind}
            style={{ minWidth: 160 }}
          />
        </Group>
        <Text fz={12} c="dimmed">
          Showing {runs.length} of {total} runs loaded
        </Text>
      </Stack>

      {error ? (
        <QueryStateCard
          title="Unable to load runs"
          message={`${error} Retry to try again.`}
          onRetry={() => loadRuns(true)}
          technicalDetails={error}
        />
      ) : null}
      {loading && !runs.length && (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      )}

      {!loading && !runs.length && <Text c="dimmed">No items match current filters.</Text>}

      {runs.length > 0 && (
        <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Started</Table.Th>
              <Table.Th>Device</Table.Th>
              <Table.Th>Kind</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Duration</Table.Th>
              <Table.Th>Summary</Table.Th>
              <Table.Th>Logs</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {runs.map((run) => {
              const summary = run.summary || {}
              const okCount = getSummaryCount(summary, 'success') || getSummaryCount(summary, 'success_count')
              const failCount = getSummaryCount(summary, 'fail') || getSummaryCount(summary, 'fail_count')
              const statusValue = String(run.status ?? 'unknown').toLowerCase()
              return (
                <Table.Tr key={run.id} tabIndex={0}>
                  <Table.Td>{run.started_at ? new Date(run.started_at).toLocaleString() : '—'}</Table.Td>
                  <Table.Td>{run.device_id ? deviceNameById[run.device_id] ?? run.device_id : '—'}</Table.Td>
                  <Table.Td>{run.kind ?? '—'}</Table.Td>
                  <Table.Td>
                    <Badge variant="light" color={STATUS_COLORS[statusValue] ?? 'gray'}>
                      {run.status ?? 'unknown'}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{formatDuration(run.started_at, run.ended_at)}</Table.Td>
                  <Table.Td>
                    {okCount} ok / {failCount} fail
                  </Table.Td>
                  <Table.Td>{run.logs_count ?? '—'}</Table.Td>
                  <Table.Td>
                    <Group gap="xs" justify="flex-end">
                      <Tooltip label="Copy run ID" withArrow>
                        <ActionIcon variant="light" onClick={() => handleCopyRunId(run.id)} aria-label="Copy run ID">
                          <IconCopy size={16} />
                        </ActionIcon>
                      </Tooltip>
                      <Button size="xs" variant="light" leftSection={<IconExternalLink size={14} />} onClick={() => handleOpenRun(run.id)}>
                        Open
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      )}

      <Group justify="flex-end">
        <Button variant="light" disabled={!canLoadMore || loading} onClick={() => loadRuns()}>
          Load more
        </Button>
      </Group>

      <RunDetailModal runId={selectedRun} opened={!!selectedRun} onClose={handleCloseRun} deviceNameById={deviceNameById} />
    </Stack>
  )
}
