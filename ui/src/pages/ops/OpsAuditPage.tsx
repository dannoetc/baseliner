import { useMemo, useState } from 'react'
import {
  Alert,
  Badge,
  Button,
  Card,
  Code,
  Drawer,
  Group,
  ScrollArea,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useOpsContext } from '../../features/ops/context'
import * as adminApi from '../../lib/adminApi'

function isoHoursAgo(hours: number) {
  return new Date(Date.now() - hours * 60 * 60 * 1000).toISOString()
}

function applyPresetRange(hours: number) {
  const end = new Date()
  const start = new Date(end.getTime() - hours * 60 * 60 * 1000)
  return { from: start.toISOString(), to: end.toISOString() }
}

function compact(value: string | null | undefined, head = 10, tail = 6): string {
  const raw = String(value ?? '').trim()
  if (!raw) return '—'
  if (raw.length <= head + tail + 3) return raw
  return `${raw.slice(0, head)}…${raw.slice(-tail)}`
}

function actorLabel(actor: string): string {
  const value = String(actor || '')
  const idx = value.indexOf(':')
  if (idx <= 0) return compact(value, 8, 6)
  const prefix = value.slice(0, idx)
  const suffix = value.slice(idx + 1)
  return `${prefix}:${compact(suffix, 8, 6)}`
}

function subjectLabel(event: adminApi.AuditEvent): string {
  const context = event.context ?? {}
  const targetType = String((context.target_type as string) || '').trim()
  const targetId = String((context.target_id as string) || event.subject || '').trim()
  if (!targetId) return '—'
  if (targetType) return `${targetType}:${compact(targetId, 8, 6)}`
  return compact(targetId, 8, 6)
}

export default function OpsAuditPage() {
  const { selectedTenantId, tenantOptions } = useOpsContext()
  const [scope, setScope] = useState<'tenant' | 'cross'>('tenant')
  const [searchTenantId, setSearchTenantId] = useState<string | null>(selectedTenantId)
  const [action, setAction] = useState<string>('')
  const [actor, setActor] = useState<string>('')
  const [targetType, setTargetType] = useState<string>('')
  const [targetId, setTargetId] = useState<string>('')
  const [query, setQuery] = useState<string>('')
  const [from, setFrom] = useState<string>(isoHoursAgo(24))
  const [to, setTo] = useState<string>(new Date().toISOString())
  const [cursor, setCursor] = useState<string | null>(null)
  const [searchToken, setSearchToken] = useState(1)
  const [selectedEvent, setSelectedEvent] = useState<adminApi.AuditEvent | null>(null)

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to inspect audit trails.</Alert>
  }

  const effectiveTenantId = scope === 'tenant' ? selectedTenantId : searchTenantId
  const hasRange = Boolean(from.trim() && to.trim())
  const canSearch = Boolean(effectiveTenantId && hasRange)
  const queryKeyFilters = useMemo(
    () => ({
      tenantId: effectiveTenantId,
      action: action.trim() || null,
      actor: actor.trim() || null,
      targetType: targetType.trim() || null,
      targetId: targetId.trim() || null,
      q: query.trim() || null,
      from,
      to,
      cursor,
      searchToken,
    }),
    [effectiveTenantId, action, actor, targetType, targetId, query, from, to, cursor, searchToken]
  )

  const auditQ = useQuery({
    queryKey: ['admin', 'ops', 'audit', queryKeyFilters],
    queryFn: () =>
      adminApi.listAuditEvents(effectiveTenantId, {
        limit: 100,
        cursor,
        action: action.trim() || null,
        actor: actor.trim() || null,
        target_type: targetType.trim() || null,
        target_id: targetId.trim() || null,
        from,
        to,
        q: query.trim() || null,
      } as any),
    enabled: canSearch && searchToken > 0,
    staleTime: 10_000,
  })

  const items = auditQ.data?.items ?? []

  return (
    <>
      <SimpleGrid cols={{ base: 1, lg: 12 }} spacing="md">
        <Stack gap="md" style={{ gridColumn: 'span 8' }}>
          <Card withBorder>
            <Group justify="space-between" align="center">
              <Stack gap={2}>
                <Text fw={700}>Audit event stream</Text>
                <Text size="sm" c="dimmed">
                  Click any row to inspect full event context and request metadata.
                </Text>
              </Stack>
              <Group gap="xs">
                <Button
                  variant="default"
                  onClick={() => {
                    setCursor(null)
                    setSearchToken((value) => value + 1)
                  }}
                  disabled={!canSearch}
                >
                  Refresh
                </Button>
                <Button
                  variant="light"
                  onClick={() => {
                    if (!auditQ.data?.next_cursor) return
                    setCursor(auditQ.data.next_cursor)
                    setSearchToken((value) => value + 1)
                  }}
                  disabled={!auditQ.data?.next_cursor}
                >
                  Next page
                </Button>
              </Group>
            </Group>
          </Card>

          {auditQ.isError ? (
            <Alert color="red" title="Audit search failed">
              {adminApi.formatAdminError(auditQ.error)}
            </Alert>
          ) : null}

          <Card withBorder p={0}>
            <ScrollArea h={620} type="auto">
              <Table striped highlightOnHover withTableBorder stickyHeader style={{ tableLayout: 'fixed' }}>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th style={{ width: '21%' }}>Time</Table.Th>
                    <Table.Th style={{ width: '26%' }}>Actor</Table.Th>
                    <Table.Th style={{ width: '24%' }}>Action</Table.Th>
                    <Table.Th style={{ width: '29%' }}>Subject</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {items.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={4}>
                        <Text size="sm" c="dimmed" p="sm">
                          No events matched the current filters.
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : (
                    items.map((event) => (
                      <Table.Tr
                        key={event.id}
                        style={{ cursor: 'pointer' }}
                        onClick={() => setSelectedEvent(event)}
                      >
                        <Table.Td>{new Date(event.created_at).toLocaleString()}</Table.Td>
                        <Table.Td>
                          <Tooltip label={event.actor} withArrow openDelay={350}>
                            <Text size="sm" truncate>{actorLabel(event.actor)}</Text>
                          </Tooltip>
                        </Table.Td>
                        <Table.Td>
                          <Badge variant="light">{event.action}</Badge>
                        </Table.Td>
                        <Table.Td>
                          <Tooltip
                            label={
                              String(
                                (event.context?.target_type as string) || event.subject || '—'
                              ) +
                              ':' +
                              String((event.context?.target_id as string) || event.subject || '—')
                            }
                            withArrow
                            openDelay={350}
                          >
                            <Text size="sm" truncate>{subjectLabel(event)}</Text>
                          </Tooltip>
                        </Table.Td>
                      </Table.Tr>
                    ))
                  )}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          </Card>
        </Stack>

        <Stack gap="md" style={{ gridColumn: 'span 4' }}>
          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Search scope</Text>
            <SegmentedControl
              mt="xs"
              fullWidth
              value={scope}
              onChange={(value) => {
                const nextScope = value as 'tenant' | 'cross'
                setScope(nextScope)
                setCursor(null)
                if (nextScope === 'tenant') setSearchTenantId(selectedTenantId)
              }}
              data={[
                { value: 'tenant', label: 'Current tenant' },
                { value: 'cross', label: 'Cross-tenant' },
              ]}
            />
            <Select
              mt="sm"
              label="Tenant"
              data={tenantOptions}
              value={effectiveTenantId}
              onChange={scope === 'tenant' ? undefined : setSearchTenantId}
              disabled={scope === 'tenant'}
              searchable
            />
          </Card>

          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Filters</Text>
            <Stack gap="sm" mt="xs">
              <Group grow>
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => {
                    const range = applyPresetRange(1)
                    setFrom(range.from)
                    setTo(range.to)
                  }}
                >
                  Last 1h
                </Button>
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => {
                    const range = applyPresetRange(24)
                    setFrom(range.from)
                    setTo(range.to)
                  }}
                >
                  Last 24h
                </Button>
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => {
                    const range = applyPresetRange(24 * 7)
                    setFrom(range.from)
                    setTo(range.to)
                  }}
                >
                  Last 7d
                </Button>
              </Group>
              <TextInput label="Action" placeholder="policy.update" value={action} onChange={(e) => setAction(e.currentTarget.value)} />
              <TextInput label="Actor" placeholder="admin:abc123" value={actor} onChange={(e) => setActor(e.currentTarget.value)} />
              <Group grow>
                <TextInput label="Target type" placeholder="device" value={targetType} onChange={(e) => setTargetType(e.currentTarget.value)} />
                <TextInput label="Target id" placeholder="device-id" value={targetId} onChange={(e) => setTargetId(e.currentTarget.value)} />
              </Group>
              <TextInput label="Search text" placeholder="request path / summary / id" value={query} onChange={(e) => setQuery(e.currentTarget.value)} />
              <TextInput label="From (ISO)" value={from} onChange={(e) => setFrom(e.currentTarget.value)} />
              <TextInput label="To (ISO)" value={to} onChange={(e) => setTo(e.currentTarget.value)} />
              <Group grow>
                <Button
                  onClick={() => {
                    setCursor(null)
                    setSearchToken((value) => value + 1)
                  }}
                  disabled={!canSearch}
                >
                  Apply filters
                </Button>
                <Button
                  variant="default"
                  onClick={() => {
                    setAction('')
                    setActor('')
                    setTargetType('')
                    setTargetId('')
                    setQuery('')
                    setFrom(isoHoursAgo(24))
                    setTo(new Date().toISOString())
                    setCursor(null)
                    setSearchToken((value) => value + 1)
                  }}
                >
                  Reset
                </Button>
              </Group>
            </Stack>
          </Card>

          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Query status</Text>
            <Stack gap={6} mt="xs">
              <Group justify="space-between">
                <Text size="sm">Events returned</Text>
                <Badge variant="light">{items.length}</Badge>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Loading</Text>
                <Badge variant="light">{auditQ.isFetching ? 'yes' : 'no'}</Badge>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Next cursor</Text>
                <Text size="sm" c="dimmed">{auditQ.data?.next_cursor ? 'available' : 'none'}</Text>
              </Group>
            </Stack>
          </Card>
        </Stack>
      </SimpleGrid>

      <Drawer
        opened={!!selectedEvent}
        onClose={() => setSelectedEvent(null)}
        title="Audit event detail"
        position="right"
        size="xl"
      >
        {selectedEvent ? (
          <Stack gap="sm">
            <Group justify="space-between">
              <Text size="sm" c="dimmed">Timestamp</Text>
              <Text size="sm">{new Date(selectedEvent.created_at).toLocaleString()}</Text>
            </Group>
            <Group justify="space-between">
              <Text size="sm" c="dimmed">Actor</Text>
              <Code>{selectedEvent.actor}</Code>
            </Group>
            <Group justify="space-between">
              <Text size="sm" c="dimmed">Action</Text>
              <Badge variant="light">{selectedEvent.action}</Badge>
            </Group>
            <Group justify="space-between">
              <Text size="sm" c="dimmed">Subject</Text>
              <Text size="sm">{selectedEvent.subject ?? '—'}</Text>
            </Group>
            <Text fw={600} mt="xs">Raw context</Text>
            <Code block>{JSON.stringify(selectedEvent.context ?? {}, null, 2)}</Code>
          </Stack>
        ) : null}
      </Drawer>
    </>
  )
}
