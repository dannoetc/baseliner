import { useEffect, useMemo, useState } from 'react'
import {
  ActionIcon,
  Badge,
  Button,
  CloseButton,
  Group,
  Loader,
  Select,
  Stack,
  Table,
  Text,
  Tooltip,
} from '@mantine/core'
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

const resolveValidationMode = (run: RunSummary) => {
  if (typeof run.validation_mode === 'string' && run.validation_mode) return run.validation_mode
  const value = run.summary?.validation_mode ?? run.summary?.validationMode
  return typeof value === 'string' && value ? value : null
}

const resolveDriftSuspected = (run: RunSummary) => {
  if (typeof run.drift_suspected === 'boolean') return run.drift_suspected
  const raw = run.summary?.drift_suspected ?? run.summary?.driftSuspected
  if (typeof raw === 'boolean') return raw
  return null
}

const TIME_RANGE_OPTIONS = [
  { value: '24h', label: 'Last 24h', ms: 24 * 60 * 60 * 1000 },
  { value: '7d', label: 'Last 7 days', ms: 7 * 24 * 60 * 60 * 1000 },
  { value: '30d', label: 'Last 30 days', ms: 30 * 24 * 60 * 60 * 1000 },
]

type TimeRangeValue = '24h' | '7d' | '30d'

const RUN_FILTER_KEYS = ['run_device_id', 'run_status', 'run_time_range', 'run_kind'] as const
const DEFAULT_TIME_RANGE: TimeRangeValue = '7d'

const normalizeTimeRange = (value: string | null): TimeRangeValue => {
  if (value === '24h' || value === '7d' || value === '30d') {
    return value
  }
  return DEFAULT_TIME_RANGE
}

export default function RunReportsTab() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [total, setTotal] = useState(0)
  const [selectedRun, setSelectedRun] = useState<string | null>(null)
  const { deviceNameById, deviceOptions } = useDeviceMap()

  const limit = 50

  const filters = useMemo(
    () => ({
      deviceId: searchParams.get('run_device_id'),
      status: searchParams.get('run_status'),
      timeRange: normalizeTimeRange(searchParams.get('run_time_range')),
      kind: searchParams.get('run_kind'),
    }),
    [searchParams],
  )

  const updateFilters = (patch: Partial<typeof filters>) => {
    const next = new URLSearchParams(searchParams)
    const merged = { ...filters, ...patch }

    if (merged.deviceId) next.set('run_device_id', merged.deviceId)
    else next.delete('run_device_id')

    if (merged.status) next.set('run_status', merged.status)
    else next.delete('run_status')

    if (merged.kind) next.set('run_kind', merged.kind)
    else next.delete('run_kind')

    if (merged.timeRange && merged.timeRange !== DEFAULT_TIME_RANGE) next.set('run_time_range', merged.timeRange)
    else next.delete('run_time_range')

    setSearchParams(next)
  }

  const resetFilters = () => {
    const next = new URLSearchParams(searchParams)
    RUN_FILTER_KEYS.forEach((key) => next.delete(key))
    setSearchParams(next)
  }

  const rangeStart = useMemo(() => {
    const entry = TIME_RANGE_OPTIONS.find((option) => option.value === filters.timeRange)
    if (!entry) return null
    return new Date(Date.now() - entry.ms)
  }, [filters.timeRange])

  const rangeStartIso = rangeStart?.toISOString()
  const rangeEndIso = new Date().toISOString()

  const runMatchesFilters = (run: RunSummary) => {
    if (filters.deviceId && run.device_id !== filters.deviceId) return false
    if (filters.status) {
      const normalized = String(run.status ?? '').toLowerCase()
      if (normalized !== filters.status.toLowerCase()) return false
    }
    if (filters.kind) {
      const normalizedKind = String(run.kind ?? '').toLowerCase()
      if (normalizedKind !== filters.kind.toLowerCase()) return false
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
        device_id: filters.deviceId || undefined,
        status: filters.status || undefined,
        kind: filters.kind || undefined,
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
  }, [filters.deviceId, filters.status, filters.timeRange, filters.kind])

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
          <Select
            label="Device"
            placeholder="All devices"
            clearable
            searchable
            value={filters.deviceId}
            data={deviceOptions}
            onChange={(value) => updateFilters({ deviceId: value })}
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
            value={filters.status}
            onChange={(value) => updateFilters({ status: value })}
            style={{ minWidth: 180 }}
          />
          <Select
            label="Time range"
            data={TIME_RANGE_OPTIONS.map((opt) => ({ value: opt.value, label: opt.label }))}
            value={filters.timeRange}
            onChange={(value) => updateFilters({ timeRange: normalizeTimeRange(value) })}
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
            value={filters.kind}
            onChange={(value) => updateFilters({ kind: value })}
            style={{ minWidth: 160 }}
          />
          <Button variant="subtle" onClick={resetFilters}>
            Reset filters
          </Button>
        </Group>
        <Group gap="xs">
          {filters.deviceId && (
            <Badge
              variant="light"
              rightSection={<CloseButton size="xs" onClick={() => updateFilters({ deviceId: null })} aria-label="Remove device filter" />}
            >
              Device: {deviceNameById[filters.deviceId] ?? filters.deviceId}
            </Badge>
          )}
          {filters.status && (
            <Badge
              variant="light"
              rightSection={<CloseButton size="xs" onClick={() => updateFilters({ status: null })} aria-label="Remove status filter" />}
            >
              Status: {filters.status}
            </Badge>
          )}
          {filters.timeRange !== DEFAULT_TIME_RANGE && (
            <Badge
              variant="light"
              rightSection={<CloseButton size="xs" onClick={() => updateFilters({ timeRange: DEFAULT_TIME_RANGE })} aria-label="Remove time range filter" />}
            >
              Time range: {TIME_RANGE_OPTIONS.find((opt) => opt.value === filters.timeRange)?.label ?? filters.timeRange}
            </Badge>
          )}
          {filters.kind && (
            <Badge
              variant="light"
              rightSection={<CloseButton size="xs" onClick={() => updateFilters({ kind: null })} aria-label="Remove kind filter" />}
            >
              Kind: {filters.kind}
            </Badge>
          )}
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
              const validationMode = resolveValidationMode(run)
              const driftSuspected = resolveDriftSuspected(run)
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
                    <Stack gap={2}>
                      <Text size="sm">
                        {okCount} ok / {failCount} fail
                      </Text>
                      {validationMode || driftSuspected != null ? (
                        <Text size="xs" c="dimmed">
                          {(validationMode ?? 'full').toUpperCase()}
                          {driftSuspected ? ' • drift suspected' : ''}
                        </Text>
                      ) : null}
                    </Stack>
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
