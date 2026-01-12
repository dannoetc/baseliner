import { useEffect, useMemo, useState } from 'react'
import {
  ActionIcon,
  Alert,
  Button,
  Group,
  Loader,
  Modal,
  Stack,
  Table,
  Text,
  TextInput,
  Code,
  ScrollArea
} from '@mantine/core'
import { useSearchParams } from 'react-router-dom'
import { IconArrowsMaximize } from '@tabler/icons-react'
import { apiFetch } from '../../lib/api'

export type AuditEvent = {
  id: string
  ts: string
  actor_type: string
  actor_id: string
  action: string
  target_type?: string | null
  target_id?: string | null
  request_path?: string | null
  correlation_id?: string | null
  remote_addr?: string | null
  data: Record<string, unknown>
}

type AuditListResponse = {
  items: AuditEvent[]
  limit: number
  next_cursor?: string
}

export default function AuditTab() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [items, setItems] = useState<AuditEvent[]>([])
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<AuditEvent | null>(null)

  const filters = useMemo(() => {
    return {
      start_ts: searchParams.get('audit_start_ts') ?? '',
      end_ts: searchParams.get('audit_end_ts') ?? '',
      actor_type: searchParams.get('audit_actor_type') ?? '',
      action: searchParams.get('audit_action') ?? '',
      target_type: searchParams.get('audit_target_type') ?? '',
      target_id: searchParams.get('audit_target_id') ?? '',
      q: searchParams.get('audit_q') ?? '',
      limit: Number(searchParams.get('audit_limit') ?? 100)
    }
  }, [searchParams])

  const updateFilters = (patch: Partial<typeof filters>) => {
    const next = new URLSearchParams(searchParams)
    const merged = { ...filters, ...patch }
    next.set('audit_start_ts', merged.start_ts)
    next.set('audit_end_ts', merged.end_ts)
    next.set('audit_actor_type', merged.actor_type)
    next.set('audit_action', merged.action)
    next.set('audit_target_type', merged.target_type)
    next.set('audit_target_id', merged.target_id)
    next.set('audit_q', merged.q)
    next.set('audit_limit', String(merged.limit))
    setSearchParams(next)
  }

  const loadAudit = async (cursor?: string, append = false) => {
    setLoading(true)
    setError(null)
    try {
      const params = new URLSearchParams()
      if (filters.start_ts) params.set('start_ts', filters.start_ts)
      if (filters.end_ts) params.set('end_ts', filters.end_ts)
      if (filters.actor_type) params.set('actor_type', filters.actor_type)
      if (filters.action) params.set('action', filters.action)
      if (filters.target_type) params.set('target_type', filters.target_type)
      if (filters.target_id) params.set('target_id', filters.target_id)
      if (filters.q) params.set('q', filters.q)
      params.set('limit', String(filters.limit))
      if (cursor) params.set('cursor', cursor)

      const resp = await apiFetch<AuditListResponse>(`/api/v1/admin/audit?${params.toString()}`)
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
    loadAudit()
  }, [filters.start_ts, filters.end_ts, filters.actor_type, filters.action, filters.target_type, filters.target_id, filters.q, filters.limit])

  return (
    <Stack gap="md">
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
          label="Actor type"
          value={filters.actor_type}
          onChange={(e) => updateFilters({ actor_type: e.currentTarget.value })}
        />
        <TextInput
          label="Action"
          value={filters.action}
          onChange={(e) => updateFilters({ action: e.currentTarget.value })}
        />
      </Group>
      <Group grow>
        <TextInput
          label="Target type"
          value={filters.target_type}
          onChange={(e) => updateFilters({ target_type: e.currentTarget.value })}
        />
        <TextInput
          label="Target ID"
          value={filters.target_id}
          onChange={(e) => updateFilters({ target_id: e.currentTarget.value })}
        />
        <TextInput
          label="Search"
          value={filters.q}
          onChange={(e) => updateFilters({ q: e.currentTarget.value })}
        />
        <TextInput
          label="Limit"
          value={String(filters.limit)}
          type="number"
          onChange={(e) => updateFilters({ limit: Number(e.currentTarget.value) || 100 })}
        />
      </Group>

      {error && <Alert color="red">{error}</Alert>}
      {loading && !items.length && (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      )}
      {!loading && !items.length && <Text c="dimmed">No audit events found.</Text>}

      {items.length > 0 && (
        <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Timestamp</Table.Th>
              <Table.Th>Actor</Table.Th>
              <Table.Th>Action</Table.Th>
              <Table.Th>Target</Table.Th>
              <Table.Th>Request Path</Table.Th>
              <Table.Th>Data</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {items.map((event) => (
              <Table.Tr key={event.id} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setExpanded(event)}>
                <Table.Td>{new Date(event.ts).toLocaleString()}</Table.Td>
                <Table.Td>
                  {event.actor_type}:{event.actor_id}
                </Table.Td>
                <Table.Td>{event.action}</Table.Td>
                <Table.Td>
                  {event.target_type ?? '—'}:{event.target_id ?? '—'}
                </Table.Td>
                <Table.Td>{event.request_path ?? '—'}</Table.Td>
                <Table.Td>
                  <Text fz={12} lineClamp={2} style={{ maxWidth: 200 }}>
                    {JSON.stringify(event.data)}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <ActionIcon variant="light" aria-label="Expand audit event" onClick={() => setExpanded(event)}>
                    <IconArrowsMaximize size={16} />
                  </ActionIcon>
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

      <Modal opened={!!expanded} onClose={() => setExpanded(null)} title="Audit Event" size="lg">
        {expanded && (
          <Stack gap="xs">
            <Text fw={600}>{expanded.action}</Text>
            <Text fz={12} c="dimmed">
              {expanded.actor_type}:{expanded.actor_id} • {new Date(expanded.ts).toLocaleString()}
            </Text>
            <ScrollArea h={320}>
              <Code block>{JSON.stringify(expanded.data, null, 2)}</Code>
            </ScrollArea>
          </Stack>
        )}
      </Modal>
    </Stack>
  )
}
