import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Badge,
  Box,
  Button,
  Card,
  Divider,
  Group,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import {
  api,
  type DashboardWindow,
  type IncidentCenterActionQueueItem,
  type IncidentCenterIncident,
  type IncidentCenterIncidentDetailResponse,
  type IncidentCenterTimelineEvent,
  type IncidentSeverity,
  type IncidentWorkflowStatus,
  type RemediationCatalogItem,
} from '../lib/api'

const LIMIT = 200

const severityColor = (severity: string) => {
  if (severity === 'Critical') return 'red'
  if (severity === 'Warning') return 'orange'
  return 'gray'
}

const scoreColor = (score: number) => {
  if (score >= 130) return 'red'
  if (score >= 85) return 'orange'
  return 'olive'
}

const stateColor = (state: string) => {
  const value = String(state || '').toLowerCase()
  if (value === 'resolved' || value === 'closed') return 'green'
  if (value === 'suppressed') return 'blue'
  if (value === 'acknowledged' || value === 'monitoring') return 'yellow'
  if (value === 'new' || value === 'triaging') return 'red'
  return 'gray'
}

const formatDateTime = (value?: string | null) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  return dt.toLocaleString()
}

const formatRelativeTime = (value?: string | null) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  const mins = Math.round((Date.now() - dt.getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.round(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.round(hrs / 24)
  return `${days}d ago`
}

export default function IncidentCenterPage() {
  const [windowValue, setWindowValue] = useState<DashboardWindow>('24h')
  const [status, setStatus] = useState<IncidentWorkflowStatus>('all')
  const [severity, setSeverity] = useState<IncidentSeverity>('all')
  const [search, setSearch] = useState('')
  const [items, setItems] = useState<IncidentCenterIncident[]>([])
  const [summary, setSummary] = useState<Record<string, number>>({})
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null)
  const [detail, setDetail] = useState<IncidentCenterIncidentDetailResponse | null>(null)
  const [timeline, setTimeline] = useState<IncidentCenterTimelineEvent[]>([])
  const [queueItems, setQueueItems] = useState<IncidentCenterActionQueueItem[]>([])
  const [catalogItems, setCatalogItems] = useState<RemediationCatalogItem[]>([])
  const [activeTab, setActiveTab] = useState<string>('triage')
  const [assigneeInput, setAssigneeInput] = useState('')
  const [noteInput, setNoteInput] = useState('')
  const [suppressHours, setSuppressHours] = useState('4')
  const [creatingResourceType, setCreatingResourceType] = useState('device.health')
  const [creatingResourceId, setCreatingResourceId] = useState('')
  const [loading, setLoading] = useState(true)
  const [mutating, setMutating] = useState(false)
  const [error, setError] = useState('')

  const loadCore = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [incidentsResp, queueResp, catalogResp] = await Promise.all([
        api.listIncidentCenterIncidents({
          window: windowValue,
          status,
          severity,
          search: search.trim(),
          limit: LIMIT,
          offset: 0,
        }),
        api.getIncidentCenterActionQueue({ limit: 120 }),
        api.listRemediationCatalog(),
      ])
      setItems(incidentsResp.items || [])
      setSummary(incidentsResp.summary || {})
      setQueueItems(queueResp.items || [])
      setCatalogItems(catalogResp.items || [])
      if ((incidentsResp.items || []).length) {
        setSelectedIncidentId((current) =>
          incidentsResp.items.some((row) => row.incident_id === current)
            ? current
            : incidentsResp.items[0].incident_id
        )
      } else {
        setSelectedIncidentId(null)
      }
    } catch (err) {
      console.error('Failed to load Incident Center', err)
      setItems([])
      setSummary({})
      setQueueItems([])
      setCatalogItems([])
      setError('Unable to load Incident Center.')
    } finally {
      setLoading(false)
    }
  }, [windowValue, status, severity, search])

  useEffect(() => {
    loadCore()
  }, [loadCore])

  const selectedIncident = useMemo(
    () => items.find((item) => item.incident_id === selectedIncidentId) || items[0] || null,
    [items, selectedIncidentId]
  )

  useEffect(() => {
    if (!selectedIncident) {
      setDetail(null)
      setTimeline([])
      setAssigneeInput('')
      setNoteInput('')
      return
    }
    setAssigneeInput(selectedIncident.workflow.assignee || '')
    setNoteInput(selectedIncident.workflow.note || '')
    ;(async () => {
      try {
        const [detailResp, timelineResp] = await Promise.all([
          api.getIncidentCenterIncident(selectedIncident.incident_id, { window: windowValue }),
          api.getIncidentCenterTimeline(selectedIncident.incident_id, { window: windowValue }),
        ])
        setDetail(detailResp)
        setTimeline(timelineResp.items || [])
      } catch (err) {
        console.error('Failed to load selected incident detail', err)
        setDetail(null)
        setTimeline([])
      }
    })()
  }, [selectedIncident?.incident_id, windowValue])

  const applyIncidentAction = useCallback(
    async (
      actionType:
        | 'acknowledge'
        | 'assign'
        | 'suppress'
        | 'resolve'
        | 'reopen'
        | 'add_note'
        | 'execute_remediation',
      extra: Record<string, unknown> = {}
    ) => {
      if (!selectedIncident) return
      setMutating(true)
      setError('')
      try {
        await api.postIncidentCenterAction(
          selectedIncident.incident_id,
          {
            action_type: actionType,
            note: noteInput || undefined,
            ...extra,
          },
          { window: windowValue }
        )
        await loadCore()
      } catch (err) {
        console.error('Incident action failed', err)
        setError('Incident action failed.')
      } finally {
        setMutating(false)
      }
    },
    [selectedIncident, noteInput, windowValue, loadCore]
  )

  const createCatalogItem = useCallback(async () => {
    if (!creatingResourceType.trim() || !creatingResourceId.trim()) return
    setMutating(true)
    setError('')
    try {
      await api.createRemediationCatalogItem({
        resource_type: creatingResourceType.trim(),
        resource_id: creatingResourceId.trim(),
        enabled: true,
        fix_params_json: {},
      })
      setCreatingResourceId('')
      await loadCore()
    } catch (err) {
      console.error('Failed to create remediation catalog item', err)
      setError('Failed to create remediation catalog item.')
    } finally {
      setMutating(false)
    }
  }, [creatingResourceType, creatingResourceId, loadCore])

  const insights = useMemo(() => {
    const criticalOpen = items.filter(
      (item) =>
        String(item.severity).toLowerCase() === 'critical' &&
        ['new', 'triaging', 'acknowledged'].includes(String(item.state || '').toLowerCase())
    ).length
    const humanActionQueue = queueItems.filter((item) => item.item_type === 'human_action').length
    const enabledCatalog = catalogItems.filter((item) => item.enabled).length
    return { criticalOpen, humanActionQueue, enabledCatalog }
  }, [items, queueItems, catalogItems])

  return (
    <Stack gap="md">
      <Card withBorder radius="md" bg="gray.0">
        <Group justify="space-between" align="center" wrap="wrap">
          <Stack gap={2}>
            <Title order={3}>Incident & Remediation Center</Title>
            <Text size="sm" c="gray.7">
              Correlated incident triage, action queue, and reusable remediation operations.
            </Text>
          </Stack>
          <Group gap="xs" wrap="wrap">
            <Badge variant="light" color="red">{summary.critical || 0} critical</Badge>
            <Badge variant="light" color="orange">{summary.warning || 0} warning</Badge>
            <Badge variant="light" color="gray">{summary.open || 0} open</Badge>
            <Badge variant="light" color="blue">{summary.silenced || 0} silenced</Badge>
            <Button size="xs" variant="light" loading={loading || mutating} onClick={loadCore}>
              Refresh
            </Button>
          </Group>
        </Group>

        <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm" mt="md">
          <Select
            label="Window"
            value={windowValue}
            onChange={(value) => setWindowValue((value as DashboardWindow) || '24h')}
            data={[
              { value: '24h', label: '24h' },
              { value: '7d', label: '7d' },
            ]}
          />
          <Select
            label="Status"
            value={status}
            onChange={(value) => setStatus((value as IncidentWorkflowStatus) || 'all')}
            data={[
              { value: 'all', label: 'All' },
              { value: 'open', label: 'Open' },
              { value: 'acknowledged', label: 'Acknowledged' },
              { value: 'silenced', label: 'Silenced' },
              { value: 'resolved', label: 'Resolved' },
            ]}
          />
          <Select
            label="Severity"
            value={severity}
            onChange={(value) => setSeverity((value as IncidentSeverity) || 'all')}
            data={[
              { value: 'all', label: 'All' },
              { value: 'critical', label: 'Critical' },
              { value: 'warning', label: 'Warning' },
              { value: 'info', label: 'Info' },
            ]}
          />
          <TextInput
            label="Search"
            value={search}
            onChange={(event) => setSearch(event.currentTarget.value)}
            placeholder="Incident, host, details"
          />
        </SimpleGrid>
      </Card>

      {error ? (
        <Text size="sm" c="red.6">
          {error}
        </Text>
      ) : null}

      <Tabs value={activeTab} onChange={(value) => setActiveTab(value || 'triage')}>
        <Tabs.List>
          <Tabs.Tab value="triage">Triage Board</Tabs.Tab>
          <Tabs.Tab value="queue">Action Queue</Tabs.Tab>
          <Tabs.Tab value="catalog">Remediation Catalog</Tabs.Tab>
          <Tabs.Tab value="insights">Insights</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="triage" pt="md">
          <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
            <Card withBorder radius="md" bg="gray.0">
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Incident Stream</Text>
                <Badge variant="light">{items.length}</Badge>
              </Group>
              <ScrollArea h="calc(100vh - 360px)">
                <Stack gap="xs" pt={2}>
                  {loading ? (
                    <Text size="sm" c="dimmed">Loading incidents...</Text>
                  ) : items.length === 0 ? (
                    <Text size="sm" c="dimmed">No incidents for the current filters.</Text>
                  ) : (
                    items.map((item) => (
                      <Card
                        key={item.incident_id}
                        withBorder
                        radius="md"
                        p="xs"
                        bg={item.incident_id === selectedIncident?.incident_id ? 'olive.0' : 'gray.0'}
                        style={{ cursor: 'pointer' }}
                        onClick={() => setSelectedIncidentId(item.incident_id)}
                      >
                        <Group justify="space-between" align="flex-start" wrap="nowrap">
                          <Stack gap={2} style={{ minWidth: 0 }}>
                            <Group gap={6}>
                              <Badge size="xs" variant="light" color={severityColor(item.severity)}>
                                {item.severity}
                              </Badge>
                              <Badge size="xs" variant="light" color={stateColor(item.state)}>
                                {item.state}
                              </Badge>
                            </Group>
                            <Text fw={600}>{item.title}</Text>
                            <Text size="xs" c="gray.7">{item.detail}</Text>
                            <Text size="xs" c="gray.6">
                              Last event {formatRelativeTime(item.evidence.event_ts)} • Confidence {item.confidence_score}
                            </Text>
                          </Stack>
                          <Badge variant="light" color={scoreColor(item.priority_score)}>
                            {item.priority_score}
                          </Badge>
                        </Group>
                      </Card>
                    ))
                  )}
                </Stack>
              </ScrollArea>
            </Card>

            <Card withBorder radius="md" bg="gray.0">
              <Text fw={700} mb="xs">Incident Detail</Text>
              {selectedIncident ? (
                <Stack gap="xs">
                  <Group gap={6}>
                    <Badge variant="light" color={severityColor(selectedIncident.severity)}>
                      {selectedIncident.severity}
                    </Badge>
                    <Badge variant="light" color={stateColor(selectedIncident.state)}>
                      {selectedIncident.state}
                    </Badge>
                    <Badge variant="light" color={scoreColor(selectedIncident.priority_score)}>
                      Priority {selectedIncident.priority_score}
                    </Badge>
                  </Group>
                  <Text fw={700}>{selectedIncident.title}</Text>
                  <Text size="sm" c="gray.7">{selectedIncident.detail}</Text>
                  <Text size="xs" c="gray.6">Class: {selectedIncident.incident_class}</Text>
                  <Text size="xs" c="gray.6">Assignee: {selectedIncident.workflow.assignee || 'Unassigned'}</Text>
                  <Text size="xs" c="gray.6">
                    Last seen: {formatDateTime(selectedIncident.evidence.event_ts)}
                  </Text>
                  <Group gap="xs">
                    {selectedIncident.entity.device_id ? (
                      <Button component={Link} to={`/devices/${selectedIncident.entity.device_id}`} size="compact-xs" variant="light">
                        Open device
                      </Button>
                    ) : null}
                    {selectedIncident.entity.run_id ? (
                      <Button
                        component={Link}
                        to={`/logs?tab=runs&runId=${encodeURIComponent(selectedIncident.entity.run_id)}`}
                        size="compact-xs"
                        variant="light"
                      >
                        Open run
                      </Button>
                    ) : null}
                  </Group>

                  <Divider />
                  <Text fw={600} size="sm">Workflow Actions</Text>
                  <TextInput
                    label="Assignee"
                    placeholder="operator@company"
                    value={assigneeInput}
                    onChange={(event) => setAssigneeInput(event.currentTarget.value)}
                  />
                  <TextInput
                    label="Note"
                    placeholder="Add action context"
                    value={noteInput}
                    onChange={(event) => setNoteInput(event.currentTarget.value)}
                  />
                  <Select
                    label="Suppress for"
                    value={suppressHours}
                    onChange={(value) => setSuppressHours(value || '4')}
                    data={[
                      { value: '1', label: '1 hour' },
                      { value: '4', label: '4 hours' },
                      { value: '12', label: '12 hours' },
                      { value: '24', label: '24 hours' },
                    ]}
                  />
                  <SimpleGrid cols={2} spacing="xs">
                    <Button
                      size="xs"
                      variant="default"
                      loading={mutating}
                      onClick={() => applyIncidentAction('acknowledge')}
                    >
                      Acknowledge
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      loading={mutating}
                      onClick={() => applyIncidentAction('assign', { assignee: assigneeInput })}
                    >
                      Assign
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      loading={mutating}
                      onClick={() =>
                        applyIncidentAction('suppress', {
                          suppress_until: new Date(
                            Date.now() + Number(suppressHours) * 60 * 60 * 1000
                          ).toISOString(),
                        })
                      }
                    >
                      Suppress
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      loading={mutating}
                      onClick={() => applyIncidentAction('reopen')}
                    >
                      Reopen
                    </Button>
                    <Button
                      size="xs"
                      color="red"
                      loading={mutating}
                      onClick={() => applyIncidentAction('resolve')}
                    >
                      Resolve
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      loading={mutating}
                      onClick={() => applyIncidentAction('add_note')}
                    >
                      Save note
                    </Button>
                  </SimpleGrid>
                </Stack>
              ) : (
                <Text size="sm" c="dimmed">Select an incident from the stream.</Text>
              )}
            </Card>

            <Card withBorder radius="md" bg="gray.0">
              <Text fw={700} mb="xs">Recommendations & Timeline</Text>
              {detail?.recommendations?.length ? (
                <Stack gap="xs">
                  <Text size="sm" fw={600}>Recommended remediations</Text>
                  {detail.recommendations.map((row) => (
                    <Card key={`${row.remediation_id}-${row.resource_type}-${row.resource_id}`} withBorder radius="md" p="xs">
                      <Group justify="space-between" align="flex-start" wrap="nowrap">
                        <Stack gap={2} style={{ minWidth: 0 }}>
                          <Text fw={600}>{row.title}</Text>
                          <Text size="xs" c="gray.7">{row.reason}</Text>
                          <Text size="xs" c="gray.6">Confidence {row.confidence}%</Text>
                        </Stack>
                        <Button
                          size="xs"
                          color="green"
                          loading={mutating}
                          onClick={() =>
                            applyIncidentAction('execute_remediation', { remediation_id: row.remediation_id })
                          }
                        >
                          Run
                        </Button>
                      </Group>
                    </Card>
                  ))}
                </Stack>
              ) : (
                <Text size="sm" c="dimmed">No remediation recommendations available.</Text>
              )}

              <Divider my="sm" />
              <Text size="sm" fw={600} mb={6}>Timeline</Text>
              <ScrollArea h={240}>
                <Stack gap="xs">
                  {(timeline || []).length === 0 ? (
                    <Text size="sm" c="dimmed">No timeline events yet.</Text>
                  ) : (
                    timeline.map((event) => (
                      <Card key={`${event.type}-${event.ts}-${event.message}`} withBorder radius="md" p="xs">
                        <Group justify="space-between" align="flex-start">
                          <Stack gap={2}>
                            <Text size="sm" fw={600}>{event.message}</Text>
                            <Text size="xs" c="gray.6">{event.type}{event.actor ? ` • ${event.actor}` : ''}</Text>
                          </Stack>
                          <Text size="xs" c="gray.6">{formatDateTime(event.ts)}</Text>
                        </Group>
                      </Card>
                    ))
                  )}
                </Stack>
              </ScrollArea>
            </Card>
          </SimpleGrid>
        </Tabs.Panel>

        <Tabs.Panel value="queue" pt="md">
          <Card withBorder radius="md" bg="gray.0">
            <Group justify="space-between" mb="xs">
              <Text fw={700}>Action Queue</Text>
              <Badge variant="light">{queueItems.length}</Badge>
            </Group>
            {queueItems.length === 0 ? (
              <Text size="sm" c="dimmed">No queued actions right now.</Text>
            ) : (
              <Table withTableBorder highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Type</Table.Th>
                    <Table.Th>Title</Table.Th>
                    <Table.Th>Status</Table.Th>
                    <Table.Th>Updated</Table.Th>
                    <Table.Th>Scope</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {queueItems.map((row) => (
                    <Table.Tr key={row.item_id}>
                      <Table.Td>
                        <Badge size="xs" variant="light" color={row.item_type === 'human_action' ? 'orange' : row.item_type === 'critical_incident' ? 'red' : 'blue'}>
                          {row.item_type}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm" fw={600}>{row.title}</Text>
                        {row.reason ? <Text size="xs" c="gray.6">{row.reason}</Text> : null}
                      </Table.Td>
                      <Table.Td>
                        <Badge size="xs" variant="light" color={stateColor(row.status)}>
                          {row.status}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm">{formatDateTime(row.updated_at)}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="xs" c="gray.7">
                          {row.device_id ? `Device ${row.device_id.slice(0, 8)}...` : row.incident_id || row.playbook_run_id || '—'}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            )}
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="catalog" pt="md">
          <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
            <Card withBorder radius="md" bg="gray.0">
              <Text fw={700} mb="xs">New Remediation</Text>
              <Stack gap="xs">
                <Select
                  label="Resource Type"
                  value={creatingResourceType}
                  onChange={(value) => setCreatingResourceType(value || 'device.health')}
                  data={[
                    { value: 'device.health', label: 'device.health' },
                    { value: 'script.powershell', label: 'script.powershell' },
                    { value: 'software.library_item', label: 'software.library_item' },
                  ]}
                />
                <TextInput
                  label="Resource ID"
                  value={creatingResourceId}
                  onChange={(event) => setCreatingResourceId(event.currentTarget.value)}
                  placeholder="resource identifier"
                />
                <Button loading={mutating} onClick={createCatalogItem}>
                  Create remediation
                </Button>
              </Stack>
            </Card>

            <Card withBorder radius="md" bg="gray.0" style={{ gridColumn: 'span 2' }}>
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Remediation Catalog</Text>
                <Badge variant="light">{catalogItems.length}</Badge>
              </Group>
              {catalogItems.length === 0 ? (
                <Text size="sm" c="dimmed">No remediations defined.</Text>
              ) : (
                <Table withTableBorder highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Remediation</Table.Th>
                      <Table.Th>Executor</Table.Th>
                      <Table.Th>Risk</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Updated</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {catalogItems.map((row) => (
                      <Table.Tr key={row.remediation_id}>
                        <Table.Td>
                          <Text size="sm" fw={600}>{row.title}</Text>
                          <Text size="xs" c="gray.6">{row.remediation_id}</Text>
                        </Table.Td>
                        <Table.Td>
                          <Badge size="xs" variant="light">{row.executor_type}</Badge>
                        </Table.Td>
                        <Table.Td>
                          <Badge size="xs" variant="light" color={row.risk_level === 'high' ? 'red' : 'orange'}>
                            {row.risk_level}
                          </Badge>
                        </Table.Td>
                        <Table.Td>
                          <Badge size="xs" variant="light" color={row.enabled ? 'green' : 'gray'}>
                            {row.enabled ? 'enabled' : 'disabled'}
                          </Badge>
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm">{formatDateTime(row.updated_at)}</Text>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
            </Card>
          </SimpleGrid>
        </Tabs.Panel>

        <Tabs.Panel value="insights" pt="md">
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="md">
            <Card withBorder radius="md" bg="gray.0">
              <Text size="xs" c="gray.6">Critical Open</Text>
              <Title order={2} c="red.7">{insights.criticalOpen}</Title>
            </Card>
            <Card withBorder radius="md" bg="gray.0">
              <Text size="xs" c="gray.6">Human Action Queue</Text>
              <Title order={2} c="orange.7">{insights.humanActionQueue}</Title>
            </Card>
            <Card withBorder radius="md" bg="gray.0">
              <Text size="xs" c="gray.6">Enabled Remediations</Text>
              <Title order={2} c="olive.7">{insights.enabledCatalog}</Title>
            </Card>
            <Card withBorder radius="md" bg="gray.0">
              <Text size="xs" c="gray.6">Last Refresh</Text>
              <Title order={4}>{new Date().toLocaleTimeString()}</Title>
            </Card>
          </SimpleGrid>

          <Card withBorder radius="md" bg="gray.0" mt="md">
            <Text fw={700} mb={4}>Signal Posture</Text>
            <Text size="sm" c="gray.7">
              Incident Center currently correlates triage evidence, remediation run outcomes, and integration findings into a single operational stream.
              Use this page to drive assignment, suppression, and execution decisions without hopping across dashboards.
            </Text>
            <Box mt="sm">
              <Text size="xs" c="gray.6">Most recent incident event</Text>
              <Text size="sm">
                {items[0]?.evidence?.event_ts ? formatDateTime(items[0].evidence.event_ts) : '—'}
              </Text>
            </Box>
          </Card>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
