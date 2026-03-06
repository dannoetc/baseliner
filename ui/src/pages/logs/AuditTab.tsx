import { useEffect, useMemo, useState } from 'react'
import {
  Accordion,
  ActionIcon,
  Badge,
  Button,
  Group,
  Menu,
  Tooltip,
  Loader,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useSearchParams } from 'react-router-dom'
import { IconArrowsMaximize, IconCopy, IconDotsVertical, IconExternalLink, IconFilter } from '@tabler/icons-react'
import { listAuditEvents, type AuditEvent } from '../../lib/api'
import QueryStateCard from '../../components/states/QueryStateCard'
import EventDetailModal from '../../components/logs/EventDetailModal'

const AUDIT_PRESET_STORAGE_KEY = 'audit.filter.presets.v1'

type AuditFilters = {
  start_ts: string
  end_ts: string
  actor_type: string
  actor_id: string
  action: string
  target_type: string
  target_id: string
  q: string
  limit: number
}

type AuditPresetValues = Pick<AuditFilters, 'start_ts' | 'end_ts' | 'actor_type' | 'actor_id' | 'action' | 'target_type' | 'target_id' | 'q'>

function toDatetimeLocal(value: Date) {
  const tzOffsetMs = value.getTimezoneOffset() * 60_000
  return new Date(value.getTime() - tzOffsetMs).toISOString().slice(0, 16)
}

function getDefaultAuditPresets(): Record<string, AuditPresetValues> {
  const now = new Date()
  const in24h = new Date(now)
  in24h.setHours(now.getHours() - 24)
  const in6h = new Date(now)
  in6h.setHours(now.getHours() - 6)
  return {
    'Last 24h errors': {
      start_ts: toDatetimeLocal(in24h),
      end_ts: toDatetimeLocal(now),
      actor_type: '',
      actor_id: '',
      action: 'error',
      target_type: '',
      target_id: '',
      q: '',
    },
    'My actor events': {
      start_ts: toDatetimeLocal(in6h),
      end_ts: toDatetimeLocal(now),
      actor_type: '',
      actor_id: 'me',
      action: '',
      target_type: '',
      target_id: '',
      q: '',
    },
  }
}


function pickStringValue(data: Record<string, unknown>, keys: string[]) {
  for (const key of keys) {
    const value = data[key]
    if (typeof value === 'string' && value.trim()) return value
  }
  return null
}

function summarizeAuditData(event: AuditEvent) {
  const data = event.data ?? {}
  const policyName = pickStringValue(data, ['policy_name', 'policyName'])
  const scriptId = pickStringValue(data, ['script_id', 'scriptId'])
  const result = pickStringValue(data, ['result', 'status', 'outcome'])
  const errorCode = pickStringValue(data, ['error_code', 'errorCode', 'code'])
  const actorIntent = pickStringValue(data, ['actor_intent', 'actorIntent', 'intent'])

  const summary = [
    policyName ? `Policy: ${policyName}` : null,
    scriptId ? `Script: ${scriptId}` : null,
    result ? `Result: ${result}` : null,
    errorCode ? `Error: ${errorCode}` : null,
    actorIntent ? `Intent: ${actorIntent}` : null,
  ]
    .filter(Boolean)
    .join(' • ')

  return {
    summary: summary || 'No summarized fields',
    policyName,
    scriptId,
    result,
    errorCode,
    actorIntent,
  }
}

function inferRangePreset(startTs: string, endTs: string) {
  if (!startTs || !endTs) return 'custom'
  const start = new Date(startTs).getTime()
  const end = new Date(endTs).getTime()
  if (!Number.isFinite(start) || !Number.isFinite(end)) return 'custom'
  const windowMs = end - start
  const now = Date.now()
  const nearNow = Math.abs(now - end) < 2 * 60_000
  if (!nearNow) return 'custom'
  if (Math.abs(windowMs - 15 * 60_000) < 2 * 60_000) return '15m'
  if (Math.abs(windowMs - 60 * 60_000) < 2 * 60_000) return '1h'
  if (Math.abs(windowMs - 24 * 60 * 60_000) < 2 * 60_000) return '24h'
  if (Math.abs(windowMs - 7 * 24 * 60 * 60_000) < 2 * 60_000) return '7d'
  return 'custom'
}

function formatActorLabel(actorType: string, actorId: string) {
  const full = `${actorType}:${actorId}`
  if (full.length <= 44) return full
  return `${full.slice(0, 20)}…${full.slice(-12)}`
}

export default function AuditTab() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [items, setItems] = useState<AuditEvent[]>([])
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<AuditEvent | null>(null)
  const [newPresetName, setNewPresetName] = useState('')
  const [savedPresets, setSavedPresets] = useState<Record<string, AuditPresetValues>>(() => {
    if (typeof window === 'undefined') return getDefaultAuditPresets()
    try {
      const raw = window.localStorage.getItem(AUDIT_PRESET_STORAGE_KEY)
      if (!raw) return getDefaultAuditPresets()
      const parsed = JSON.parse(raw) as Record<string, AuditPresetValues>
      return { ...getDefaultAuditPresets(), ...parsed }
    } catch {
      return getDefaultAuditPresets()
    }
  })

  const filters = useMemo<AuditFilters>(() => {
    return {
      start_ts: searchParams.get('audit_start_ts') ?? '',
      end_ts: searchParams.get('audit_end_ts') ?? '',
      actor_type: searchParams.get('audit_actor_type') ?? '',
      actor_id: searchParams.get('audit_actor_id') ?? '',
      action: searchParams.get('audit_action') ?? '',
      target_type: searchParams.get('audit_target_type') ?? '',
      target_id: searchParams.get('audit_target_id') ?? '',
      q: searchParams.get('audit_q') ?? '',
      limit: Number(searchParams.get('audit_limit') ?? 100),
    }
  }, [searchParams])
  const activePreset = searchParams.get('audit_preset') ?? ''
  const rangePreset = useMemo(() => inferRangePreset(filters.start_ts, filters.end_ts), [filters.start_ts, filters.end_ts])

  const updateFilters = (patch: Partial<typeof filters>) => {
    const next = new URLSearchParams(searchParams)
    const merged = { ...filters, ...patch }
    next.set('audit_start_ts', merged.start_ts)
    next.set('audit_end_ts', merged.end_ts)
    next.set('audit_actor_type', merged.actor_type)
    next.set('audit_actor_id', merged.actor_id)
    next.set('audit_action', merged.action)
    next.set('audit_target_type', merged.target_type)
    next.set('audit_target_id', merged.target_id)
    next.set('audit_q', merged.q)
    next.set('audit_limit', String(merged.limit))
    setSearchParams(next)
  }

  const applyRangePreset = (preset: string | null) => {
    if (!preset || preset === 'custom') return
    const now = new Date()
    const start = new Date(now)
    if (preset === '15m') start.setMinutes(now.getMinutes() - 15)
    if (preset === '1h') start.setHours(now.getHours() - 1)
    if (preset === '24h') start.setHours(now.getHours() - 24)
    if (preset === '7d') start.setDate(now.getDate() - 7)
    updateFilters({ start_ts: toDatetimeLocal(start), end_ts: toDatetimeLocal(now) })
  }

  const applySavedPreset = (preset: string | null) => {
    if (!preset) return
    const selected = savedPresets[preset]
    if (!selected) return
    const next = new URLSearchParams(searchParams)
    next.set('audit_start_ts', selected.start_ts)
    next.set('audit_end_ts', selected.end_ts)
    next.set('audit_actor_type', selected.actor_type)
    next.set('audit_actor_id', selected.actor_id)
    next.set('audit_action', selected.action)
    next.set('audit_target_type', selected.target_type)
    next.set('audit_target_id', selected.target_id)
    next.set('audit_q', selected.q)
    next.set('audit_limit', String(filters.limit))
    next.set('audit_preset', preset)
    setSearchParams(next)
  }

  const saveCurrentPreset = () => {
    const name = newPresetName.trim()
    if (!name) return
    const nextPreset: AuditPresetValues = {
      start_ts: filters.start_ts,
      end_ts: filters.end_ts,
      actor_type: filters.actor_type,
      actor_id: filters.actor_id,
      action: filters.action,
      target_type: filters.target_type,
      target_id: filters.target_id,
      q: filters.q,
    }
    const next = { ...savedPresets, [name]: nextPreset }
    setSavedPresets(next)
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(AUDIT_PRESET_STORAGE_KEY, JSON.stringify(next))
    }
    const params = new URLSearchParams(searchParams)
    params.set('audit_start_ts', filters.start_ts)
    params.set('audit_end_ts', filters.end_ts)
    params.set('audit_actor_type', filters.actor_type)
    params.set('audit_actor_id', filters.actor_id)
    params.set('audit_action', filters.action)
    params.set('audit_target_type', filters.target_type)
    params.set('audit_target_id', filters.target_id)
    params.set('audit_q', filters.q)
    params.set('audit_limit', String(filters.limit))
    params.set('audit_preset', name)
    setSearchParams(params)
    setNewPresetName('')
  }

  const [debouncedAction] = useDebouncedValue(filters.action, 300)
  const [debouncedActorId] = useDebouncedValue(filters.actor_id, 300)
  const [debouncedTargetId] = useDebouncedValue(filters.target_id, 300)
  const [debouncedQuery] = useDebouncedValue(filters.q, 300)

  const loadAudit = async (cursor?: string, append = false) => {
    setLoading(true)
    setError(null)
    try {
      const resp = await listAuditEvents({
        start_ts: filters.start_ts || undefined,
        end_ts: filters.end_ts || undefined,
        actor_type: filters.actor_type || undefined,
        actor_id: debouncedActorId || undefined,
        action: debouncedAction || undefined,
        target_type: filters.target_type || undefined,
        target_id: debouncedTargetId || undefined,
        q: debouncedQuery || undefined,
        limit: filters.limit,
        cursor,
      })
      setNextCursor(resp.next_cursor)
      setItems((prev) => (append ? [...prev, ...resp.items] : resp.items))
    } catch (err) {
      const status = (err as { status?: number })?.status
      if (status === 404) {
        setError('Audit API is not available for this environment.')
      } else {
        setError('Unable to load audit events.')
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setItems([])
    setNextCursor(undefined)
    loadAudit()
  }, [
    filters.start_ts,
    filters.end_ts,
    filters.actor_type,
    filters.target_type,
    debouncedActorId,
    debouncedAction,
    debouncedTargetId,
    debouncedQuery,
    filters.limit,
  ])

  const handleCopyEventId = async (eventId: string) => {
    try {
      await navigator.clipboard.writeText(eventId)
    } catch {
      // no-op
    }
  }

  const openRelatedResource = (event: AuditEvent) => {
    const policyId = pickStringValue(event.data ?? {}, ['policy_id', 'policyId'])
    const runId = pickStringValue(event.data ?? {}, ['run_id', 'runId'])
    const deviceId = pickStringValue(event.data ?? {}, ['device_id', 'deviceId'])

    if (event.target_type === 'run' && event.target_id) {
      window.open(`/runs/${event.target_id}`, '_blank', 'noopener,noreferrer')
      return
    }
    if (runId) {
      window.open(`/runs/${runId}`, '_blank', 'noopener,noreferrer')
      return
    }
    if (event.target_type === 'policy' && event.target_id) {
      window.open(`/policies/${event.target_id}`, '_blank', 'noopener,noreferrer')
      return
    }
    if (policyId) {
      window.open(`/policies/${policyId}`, '_blank', 'noopener,noreferrer')
      return
    }
    if (event.target_type === 'device' && event.target_id) {
      window.open(`/devices/${event.target_id}`, '_blank', 'noopener,noreferrer')
      return
    }
    if (deviceId) {
      window.open(`/devices/${deviceId}`, '_blank', 'noopener,noreferrer')
    }
  }

  const pinFilterValue = (field: 'q' | 'actor_id' | 'target_id' | 'action', value: string) => {
    if (!value) return
    updateFilters({ [field]: value } as Partial<typeof filters>)
  }

  const handleCopyJson = async () => {
    if (!expanded) return
    try {
      await navigator.clipboard.writeText(JSON.stringify(expanded, null, 2))
    } catch {
      // no-op
    }
  }

  return (
    <Stack gap="md">
      <Group grow>
        <Select
          label="Time range preset"
          value={rangePreset}
          onChange={applyRangePreset}
          data={[
            { value: 'custom', label: 'Custom range' },
            { value: '15m', label: 'Last 15 minutes' },
            { value: '1h', label: 'Last hour' },
            { value: '24h', label: 'Last 24 hours' },
            { value: '7d', label: 'Last 7 days' },
          ]}
        />
        <Select
          label="Saved preset"
          value={activePreset || null}
          data={Object.keys(savedPresets).map((preset) => ({ value: preset, label: preset }))}
          onChange={applySavedPreset}
          clearable
          placeholder="Choose a preset"
        />
        <TextInput
          label="Save current as"
          value={newPresetName}
          onChange={(e) => setNewPresetName(e.currentTarget.value)}
          placeholder="Preset name"
        />
        <Button variant="light" onClick={saveCurrentPreset} disabled={!newPresetName.trim()}>
          Save preset
        </Button>
      </Group>
      <Group grow>
        <TextInput
          label="Search"
          value={filters.q}
          onChange={(e) => updateFilters({ q: e.currentTarget.value })}
        />
        <TextInput
          label="Action / status"
          value={filters.action}
          onChange={(e) => updateFilters({ action: e.currentTarget.value })}
        />
      </Group>
      <Group grow>
        <TextInput
          label="Actor type"
          value={filters.actor_type}
          onChange={(e) => updateFilters({ actor_type: e.currentTarget.value })}
        />
        <TextInput
          label="Target type"
          value={filters.target_type}
          onChange={(e) => updateFilters({ target_type: e.currentTarget.value })}
        />
      </Group>
      <Accordion variant="contained">
        <Accordion.Item value="advanced-audit-filters">
          <Accordion.Control>Advanced filters</Accordion.Control>
          <Accordion.Panel>
            <Group grow>
              <TextInput
                label="Start time"
                type="datetime-local"
                value={filters.start_ts}
                onChange={(e) => updateFilters({ start_ts: e.currentTarget.value })}
              />
              <TextInput
                label="End time"
                type="datetime-local"
                value={filters.end_ts}
                onChange={(e) => updateFilters({ end_ts: e.currentTarget.value })}
              />
              <TextInput
                label="Actor ID"
                value={filters.actor_id}
                onChange={(e) => updateFilters({ actor_id: e.currentTarget.value })}
              />
              <TextInput
                label="Target ID"
                value={filters.target_id}
                onChange={(e) => updateFilters({ target_id: e.currentTarget.value })}
              />
            </Group>
          </Accordion.Panel>
        </Accordion.Item>
      </Accordion>
      <Group grow>
        <TextInput
          label="Limit"
          value={String(filters.limit)}
          type="number"
          onChange={(e) => updateFilters({ limit: Number(e.currentTarget.value) || 100 })}
        />
      </Group>

      {error ? (
        <QueryStateCard
          title="Unable to load audit events"
          message={`${error} Retry to try again.`}
          onRetry={() => loadAudit()}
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
        <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Timestamp</Table.Th>
              <Table.Th style={{ width: '260px' }}>Actor</Table.Th>
              <Table.Th>Action</Table.Th>
              <Table.Th>Target</Table.Th>
              <Table.Th>Request Path</Table.Th>
              <Table.Th>Summary</Table.Th>
              <Table.Th style={{ width: '164px' }} />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {items.map((event) => (
              <Table.Tr key={event.id} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setExpanded(event)}>
                <Table.Td>{new Date(event.ts).toLocaleString()}</Table.Td>
                <Table.Td>
                  <Tooltip label={`${event.actor_type}:${event.actor_id}`} withArrow>
                    <Text size="sm" ff="monospace" truncate style={{ maxWidth: 240 }}>
                      {formatActorLabel(event.actor_type, event.actor_id)}
                    </Text>
                  </Tooltip>
                </Table.Td>
                <Table.Td>{event.action}</Table.Td>
                <Table.Td>
                  {event.target_type ?? '—'}:{event.target_id ?? '—'}
                </Table.Td>
                <Table.Td>{event.request_path ?? '—'}</Table.Td>
                <Table.Td>
                  <Text fz={12} lineClamp={2} style={{ maxWidth: 280 }}>
                    {summarizeAuditData(event).summary}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Group gap="xs" wrap="nowrap">
                    <Tooltip label="Expand" withArrow>
                      <ActionIcon variant="light" aria-label="Expand audit event" onClick={() => setExpanded(event)}>
                        <IconArrowsMaximize size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="Open related" withArrow>
                      <ActionIcon variant="light" aria-label="Open related" onClick={() => openRelatedResource(event)}>
                        <IconExternalLink size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="Copy event ID" withArrow>
                      <ActionIcon variant="light" aria-label="Copy event ID" onClick={() => handleCopyEventId(event.id)}>
                        <IconCopy size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Menu withinPortal position="bottom-end">
                      <Menu.Target>
                        <ActionIcon variant="light" aria-label="Quick actions">
                          <IconDotsVertical size={16} />
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => pinFilterValue('q', event.id)}>
                          Pin by event ID
                        </Menu.Item>
                        <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => pinFilterValue('actor_id', event.actor_id)}>
                          Filter actor
                        </Menu.Item>
                        {event.target_id ? (
                          <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => pinFilterValue('target_id', event.target_id!)}>
                            Filter target
                          </Menu.Item>
                        ) : null}
                        <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => pinFilterValue('action', event.action)}>
                          Filter action
                        </Menu.Item>
                      </Menu.Dropdown>
                    </Menu>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}

      <Group justify="flex-end">
        <Button variant="light" disabled={!nextCursor || loading} onClick={() => loadAudit(nextCursor, true)}>
          Load more
        </Button>
      </Group>

      <EventDetailModal
        opened={!!expanded}
        onClose={() => setExpanded(null)}
        title="Audit Event"
        headline={expanded?.action ?? ''}
        meta={
          expanded
            ? `${expanded.actor_type}:${expanded.actor_id} • ${new Date(expanded.ts).toLocaleString()}`
            : ''
        }
        payload={expanded?.data ?? null}
        payloadLabel="Audit payload"
        onCopyJson={expanded ? handleCopyJson : undefined}
        headerRight={
          expanded ? (
            <Group gap={6}>
              <Badge variant="light" color="olive">
                {expanded.actor_type}
              </Badge>
              {expanded.target_type ? (
                <Badge variant="outline" color="gray">
                  {expanded.target_type}
                </Badge>
              ) : null}
            </Group>
          ) : null
        }
      />
    </Stack>
  )
}
