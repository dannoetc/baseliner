import { useEffect, useMemo, useState } from 'react'
import { Alert, Badge, Button, Group, Loader, Stack, Table, Text } from '@mantine/core'
import {
  apiFetch,
  DEFAULT_DEVICE_LIMIT,
  fetchDevicesWithFallback,
  type ApiError,
} from '../../lib/api'
import RunDetailModal from './RunDetailModal'

type RunSummary = {
  id: string
  device_id: string | null
  kind?: string | null
  status?: string | null
  started_at?: string | null
  ended_at?: string | null
  summary?: Record<string, unknown>
  logs_count?: number | null
}

type RunsListResponse = {
  items: RunSummary[]
  limit: number
  offset: number
  total: number
}

const STATUS_COLORS: Record<string, string> = {
  ok: 'green',
  warning: 'yellow',
  fail: 'red',
  unknown: 'gray'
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

export default function RunReportsTab() {
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [total, setTotal] = useState(0)
  const [selectedRun, setSelectedRun] = useState<string | null>(null)
  const [deviceNameById, setDeviceNameById] = useState<Record<string, string>>({})

  const limit = 50

  const loadRuns = async (reset = false) => {
    setLoading(true)
    setError(null)
    try {
      const resp = await apiFetch<RunsListResponse>(`/api/v1/admin/runs?limit=${limit}&offset=${reset ? 0 : offset}`)
      setRuns((prev) => (reset ? resp.items : [...prev, ...resp.items]))
      setOffset((prev) => (reset ? resp.items.length : prev + resp.items.length))
      setTotal(resp.total ?? 0)
    } catch (err) {
      const status = (err as { status?: number })?.status
      if (status === 404) {
        setError('Runs API is not available for this environment.')
      } else {
        setError('Unable to load runs.')
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadRuns(true)
  }, [])

  useEffect(() => {
    let active = true
    const loadDevices = async () => {
      try {
        const resp = await fetchDevicesWithFallback({ limit: DEFAULT_DEVICE_LIMIT, offset: 0 })
        const map: Record<string, string> = {}
        ;(resp?.items || []).forEach((device: any) => {
          if (device?.id) {
            map[device.id] = device.hostname || device.device_key || device.id
          }
        })
        if (active) setDeviceNameById(map)
      } catch (err) {
        const apiErr = err as ApiError
        console.error('Failed to load devices', err, apiErr?.detail)
      }
    }
    loadDevices()
    return () => {
      active = false
    }
  }, [])

  const canLoadMore = useMemo(() => runs.length > 0 && runs.length < total, [runs.length, total])

  return (
    <Stack gap="md">
      {error && <Alert color="red">{error}</Alert>}
      {loading && !runs.length && (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      )}

      {!loading && !runs.length && <Text c="dimmed">No runs found.</Text>}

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
              return (
                <Table.Tr key={run.id} tabIndex={0}>
                  <Table.Td>{run.started_at ? new Date(run.started_at).toLocaleString() : '—'}</Table.Td>
                  <Table.Td>
                    {run.device_id ? deviceNameById[run.device_id] ?? run.device_id : '—'}
                  </Table.Td>
                  <Table.Td>{run.kind ?? '—'}</Table.Td>
                  <Table.Td>
                    <Badge variant="light" color={STATUS_COLORS[run.status ?? 'unknown'] ?? 'gray'}>
                      {run.status ?? 'unknown'}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{formatDuration(run.started_at, run.ended_at)}</Table.Td>
                  <Table.Td>
                    {okCount} ok / {failCount} fail
                  </Table.Td>
                  <Table.Td>{run.logs_count ?? '—'}</Table.Td>
                  <Table.Td>
                    <Button size="xs" variant="light" onClick={() => setSelectedRun(run.id)}>
                      View Run
                    </Button>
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

      <RunDetailModal
        runId={selectedRun}
        opened={!!selectedRun}
        onClose={() => setSelectedRun(null)}
        deviceNameById={deviceNameById}
      />
    </Stack>
  )
}
