import { useEffect, useMemo, useState } from 'react'
import {
  ActionIcon,
  Button,
  Group,
  Loader,
  Modal,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useSearchParams } from 'react-router-dom'
import { IconArrowsMaximize } from '@tabler/icons-react'
import { listAuditEvents, type AuditEvent } from '../../lib/api'
import QueryStateCard from '../../components/states/QueryStateCard'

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
      actor_id: searchParams.get('audit_actor_id') ?? '',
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
    next.set('audit_actor_id', merged.actor_id)
    next.set('audit_action', merged.action)
    next.set('audit_target_type', merged.target_type)
    next.set('audit_target_id', merged.target_id)
    next.set('audit_q', merged.q)
    next.set('audit_limit', String(merged.limit))
    setSearchParams(next)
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
          label="Actor ID"
          value={filters.actor_id}
          onChange={(e) => updateFilters({ actor_id: e.currentTarget.value })}
        />
      </Group>
      <Group grow>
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
                    Technical details available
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
            <QueryStateCard
              title={expanded.action}
              message={`${expanded.actor_type}:${expanded.actor_id} • ${new Date(expanded.ts).toLocaleString()}`}
              technicalDetails={expanded.data}
            />
            <Group justify="flex-end">
              <Button variant="light" onClick={handleCopyJson}>
                Copy JSON
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  )
}
