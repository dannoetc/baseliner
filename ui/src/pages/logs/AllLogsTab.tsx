import { useEffect, useMemo, useState } from 'react'
import { Badge, Button, Group, Loader, Stack, Text } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useSearchParams } from 'react-router-dom'
import LogFilters, { type LogFilterValues } from '../../components/LogFilters'
import LogTable from '../../components/LogTable'
import { getLog, getLogs, tailLogs, type LogEvent, type LogLevel } from '../../api/logs'
import RunDetailModal from './RunDetailModal'
import { useDeviceMap } from './useDeviceMap'
import QueryStateCard from '../../components/states/QueryStateCard'
import EventDetailModal from '../../components/logs/EventDetailModal'

const DEFAULT_LIMIT = 100
const LOG_PRESET_STORAGE_KEY = 'logs.filter.presets.v1'

type LogPresetValues = Pick<LogFilterValues, 'start_ts' | 'end_ts' | 'levels' | 'device_id' | 'q' | 'run_id' | 'run_item_id' | 'correlation_id'>

function getDefaultLogPresets(): Record<string, LogPresetValues> {
  const now = new Date()
  const in24h = new Date(now)
  in24h.setHours(now.getHours() - 24)
  const mine = new Date(now)
  mine.setHours(now.getHours() - 6)
  const toLocal = (d: Date) => {
    const tzOffsetMs = d.getTimezoneOffset() * 60_000
    return new Date(d.getTime() - tzOffsetMs).toISOString().slice(0, 16)
  }

  return {
    'Last 24h errors': {
      start_ts: toLocal(in24h),
      end_ts: toLocal(now),
      levels: ['error'],
      device_id: '',
      q: '',
      run_id: '',
      run_item_id: '',
      correlation_id: '',
    },
    'My actor events': {
      start_ts: toLocal(mine),
      end_ts: toLocal(now),
      levels: [],
      device_id: '',
      q: 'actor',
      run_id: '',
      run_item_id: '',
      correlation_id: '',
    },
  }
}

function parseLevels(value: string | null): LogLevel[] {
  if (!value) return []
  return value.split(',').filter(Boolean) as LogLevel[]
}

function buildLevels(value: LogLevel[]) {
  return value.length ? value.join(',') : ''
}

export default function AllLogsTab({ initialItems, disableFetch }: { initialItems?: LogEvent[]; disableFetch?: boolean }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const [items, setItems] = useState<LogEvent[]>(initialItems ?? [])
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [detailLog, setDetailLog] = useState<LogEvent | null>(null)
  const [runModalId, setRunModalId] = useState<string | null>(null)
  const [savedPresets, setSavedPresets] = useState<Record<string, LogPresetValues>>(() => {
    if (typeof window === 'undefined') return getDefaultLogPresets()
    try {
      const raw = window.localStorage.getItem(LOG_PRESET_STORAGE_KEY)
      if (!raw) return getDefaultLogPresets()
      const parsed = JSON.parse(raw) as Record<string, LogPresetValues>
      return { ...getDefaultLogPresets(), ...parsed }
    } catch {
      return getDefaultLogPresets()
    }
  })
  const { deviceNameById } = useDeviceMap()

  const filterValues = useMemo<LogFilterValues>(() => {
    return {
      start_ts: searchParams.get('log_start_ts') ?? '',
      end_ts: searchParams.get('log_end_ts') ?? '',
      levels: parseLevels(searchParams.get('log_level')),
      run_id: searchParams.get('log_run_id') ?? '',
      run_item_id: searchParams.get('log_run_item_id') ?? '',
      device_id: searchParams.get('log_device_id') ?? '',
      correlation_id: searchParams.get('log_correlation_id') ?? '',
      q: searchParams.get('log_q') ?? '',
      limit: Number(searchParams.get('log_limit') ?? DEFAULT_LIMIT),
      live: searchParams.get('log_live') === '1'
    }
  }, [searchParams])

  const [debouncedSearch] = useDebouncedValue(filterValues.q, 250)
  const activePreset = searchParams.get('log_preset') ?? ''

  const updateFilters = (next: LogFilterValues) => {
    const params = new URLSearchParams(searchParams)
    params.set('log_start_ts', next.start_ts)
    params.set('log_end_ts', next.end_ts)
    params.set('log_level', buildLevels(next.levels))
    params.set('log_run_id', next.run_id)
    params.set('log_run_item_id', next.run_item_id)
    params.set('log_device_id', next.device_id)
    params.set('log_correlation_id', next.correlation_id)
    params.set('log_q', next.q)
    params.set('log_limit', String(next.limit))
    if (next.live) {
      params.set('log_live', '1')
    } else {
      params.delete('log_live')
    }
    if (!next.start_ts && !next.end_ts && !next.device_id && !next.q && !next.levels.length && !next.run_id && !next.run_item_id && !next.correlation_id) {
      params.delete('log_preset')
    }
    setSearchParams(params)
  }

  const applyPreset = (preset: string) => {
    const selected = savedPresets[preset]
    if (!selected) return
    const params = new URLSearchParams(searchParams)
    params.set('log_start_ts', selected.start_ts)
    params.set('log_end_ts', selected.end_ts)
    params.set('log_level', buildLevels(selected.levels))
    params.set('log_run_id', selected.run_id)
    params.set('log_run_item_id', selected.run_item_id)
    params.set('log_device_id', selected.device_id)
    params.set('log_correlation_id', selected.correlation_id)
    params.set('log_q', selected.q)
    params.set('log_limit', String(filterValues.limit))
    params.delete('log_live')
    params.set('log_preset', preset)
    setSearchParams(params)
  }

  const savePreset = (name: string) => {
    const nextPreset: LogPresetValues = {
      start_ts: filterValues.start_ts,
      end_ts: filterValues.end_ts,
      levels: filterValues.levels,
      device_id: filterValues.device_id,
      q: filterValues.q,
      run_id: filterValues.run_id,
      run_item_id: filterValues.run_item_id,
      correlation_id: filterValues.correlation_id,
    }
    const next = { ...savedPresets, [name]: nextPreset }
    setSavedPresets(next)
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(LOG_PRESET_STORAGE_KEY, JSON.stringify(next))
    }
    const params = new URLSearchParams(searchParams)
    params.set('log_start_ts', filterValues.start_ts)
    params.set('log_end_ts', filterValues.end_ts)
    params.set('log_level', buildLevels(filterValues.levels))
    params.set('log_run_id', filterValues.run_id)
    params.set('log_run_item_id', filterValues.run_item_id)
    params.set('log_device_id', filterValues.device_id)
    params.set('log_correlation_id', filterValues.correlation_id)
    params.set('log_q', filterValues.q)
    params.set('log_limit', String(filterValues.limit))
    params.set('log_preset', name)
    setSearchParams(params)
  }

  const loadLogs = async (cursor?: string, append = false) => {
    setLoading(true)
    setError(null)
    try {
      const resp = await getLogs({
        run_id: filterValues.run_id || undefined,
        run_item_id: filterValues.run_item_id || undefined,
        device_id: filterValues.device_id || undefined,
        correlation_id: filterValues.correlation_id || undefined,
        level: filterValues.levels.length ? filterValues.levels : undefined,
        q: debouncedSearch || undefined,
        start_ts: filterValues.start_ts || undefined,
        end_ts: filterValues.end_ts || undefined,
        limit: filterValues.limit,
        cursor
      })

      setNextCursor(resp.next_cursor)
      setItems((prev) => (append ? [...prev, ...resp.items] : resp.items))
    } catch (err) {
      const status = (err as { status?: number })?.status
      if (status === 404) {
        setError('Logs API is not available for this environment.')
      } else {
        setError('Unable to load logs.')
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (disableFetch) return
    if (filterValues.live) return
    loadLogs()
  }, [
    disableFetch,
    filterValues.live,
    filterValues.run_id,
    filterValues.run_item_id,
    filterValues.device_id,
    filterValues.correlation_id,
    filterValues.levels,
    filterValues.start_ts,
    filterValues.end_ts,
    filterValues.limit,
    debouncedSearch
  ])

  useEffect(() => {
    if (!filterValues.live || disableFetch) return
    const stop = tailLogs(
      {
        run_id: filterValues.run_id || undefined,
        run_item_id: filterValues.run_item_id || undefined,
        device_id: filterValues.device_id || undefined,
        correlation_id: filterValues.correlation_id || undefined,
        level: filterValues.levels.length ? filterValues.levels : undefined,
        q: debouncedSearch || undefined,
        start_ts: filterValues.start_ts || undefined,
        end_ts: filterValues.end_ts || undefined,
        limit: filterValues.limit
      },
      (events) => {
        setItems((prev) => {
          const existing = new Set(prev.map((item) => item.id))
          const newItems = events.filter((event) => !existing.has(event.id))
          return [...newItems.reverse(), ...prev]
        })
      },
      (message) => {
        setError(message)
      }
    )

    return () => stop()
  }, [
    disableFetch,
    filterValues.live,
    filterValues.run_id,
    filterValues.run_item_id,
    filterValues.device_id,
    filterValues.correlation_id,
    filterValues.levels,
    filterValues.start_ts,
    filterValues.end_ts,
    filterValues.limit,
    debouncedSearch
  ])

  useEffect(() => {
    const logId = searchParams.get('log_id')
    if (!logId) return
    let active = true
    const load = async () => {
      try {
        const resp = await getLog(logId)
        if (active) setDetailLog(resp)
      } catch {
        if (active) setDetailLog(null)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [searchParams])

  const runIdOptions = useMemo(() => {
    const ids = new Set(items.map((item) => item.run_id).filter(Boolean))
    return Array.from(ids)
  }, [items])

  const deviceIdOptions = useMemo(() => {
    const ids = new Set(items.map((item) => item.device_id).filter(Boolean) as string[])
    return Array.from(ids)
  }, [items])

  const buildLogLink = (event: LogEvent) => {
    const url = new URL(window.location.href)
    url.searchParams.set('tab', 'logs')
    url.searchParams.set('log_id', event.id)
    return url.toString()
  }

  const closeDetail = () => {
    setDetailLog(null)
    const params = new URLSearchParams(searchParams)
    params.delete('log_id')
    setSearchParams(params)
  }

  useEffect(() => {
    const runId = searchParams.get('runId')
    setRunModalId(runId)
  }, [searchParams])

  const handleRunClose = () => {
    setRunModalId(null)
    const params = new URLSearchParams(searchParams)
    params.delete('runId')
    setSearchParams(params)
  }

  return (
    <Stack gap="md">
      <LogFilters
        value={filterValues}
        onChange={updateFilters}
        activePreset={activePreset}
        presetOptions={Object.keys(savedPresets)}
        onApplyPreset={applyPreset}
        onSavePreset={savePreset}
        runIdOptions={runIdOptions}
        deviceIdOptions={deviceIdOptions}
      />

      {error ? (
        <QueryStateCard
          title="Unable to load logs"
          message={`${error} Retry to try again.`}
          onRetry={() => loadLogs()}
          technicalDetails={error}
        />
      ) : null}
      {loading && !items.length && (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      )}

      {!loading && !items.length && <Text c="dimmed">No items match current filters.</Text>}

      {items.length > 0 && (
        <LogTable
          items={items}
          onViewRun={(runId) => {
            setRunModalId(runId)
            const params = new URLSearchParams(searchParams)
            params.set('runId', runId)
            setSearchParams(params)
          }}
          buildLogLink={buildLogLink}
          deviceNameById={deviceNameById}
        />
      )}

      <Group justify="space-between">
        <Text fz={12} c="dimmed">
          {items.length} log entries
        </Text>
        <Button variant="light" disabled={!nextCursor || filterValues.live || loading} onClick={() => loadLogs(nextCursor, true)}>
          Load more
        </Button>
      </Group>

      <EventDetailModal
        opened={!!detailLog}
        onClose={closeDetail}
        title="Log Detail"
        headline={detailLog?.message ?? ''}
        meta={
          detailLog
            ? `${detailLog.level.toUpperCase()} • ${new Date(detailLog.ts).toLocaleString()} • ${detailLog.id}`
            : ''
        }
        payload={detailLog?.data ?? null}
        payloadLabel="Log payload"
        headerRight={
          detailLog ? (
            <Badge variant="light" color={detailLog.level === 'error' ? 'red' : detailLog.level === 'warning' ? 'orange' : detailLog.level === 'info' ? 'blue' : 'gray'}>
              {detailLog.level.toUpperCase()}
            </Badge>
          ) : null
        }
      />

      <RunDetailModal
        runId={runModalId}
        opened={!!runModalId}
        onClose={handleRunClose}
        deviceNameById={deviceNameById}
      />
    </Stack>
  )
}
