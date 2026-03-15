import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Badge,
  Box,
  Button,
  Card,
  Group,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import {
  api,
  type DashboardWindow,
  type IncidentItem,
  type IncidentPatchRequest,
  type IncidentSeverity,
  type IncidentWorkflowStatus,
} from '../lib/api'

const LIMIT = 200

const scoreColor = (score: number) => {
  if (score >= 125) return 'red'
  if (score >= 80) return 'orange'
  return 'olive'
}

const severityColor = (severity: IncidentItem['severity']) => {
  if (severity === 'Critical') return 'red'
  if (severity === 'Warning') return 'orange'
  return 'gray'
}

const formatRelativeTime = (value?: string | null) => {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const diffMinutes = Math.round((Date.now() - date.getTime()) / 60000)
  if (diffMinutes < 1) return 'just now'
  if (diffMinutes < 60) return `${diffMinutes}m ago`
  const diffHours = Math.round(diffMinutes / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  const diffDays = Math.round(diffHours / 24)
  return `${diffDays}d ago`
}

export default function IncidentsPage() {
  const [windowValue, setWindowValue] = useState<DashboardWindow>('24h')
  const [status, setStatus] = useState<IncidentWorkflowStatus>('all')
  const [severity, setSeverity] = useState<IncidentSeverity>('all')
  const [assignee, setAssignee] = useState('all')
  const [silenced, setSilenced] = useState<'all' | 'yes' | 'no'>('all')
  const [sort, setSort] = useState<'priority_desc' | 'priority_asc' | 'event_desc' | 'event_asc'>('priority_desc')
  const [search, setSearch] = useState('')
  const [items, setItems] = useState<IncidentItem[]>([])
  const [summary, setSummary] = useState<Record<string, number>>({})
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null)
  const [assigneeInput, setAssigneeInput] = useState('')
  const [workflowNote, setWorkflowNote] = useState('')
  const [silenceHours, setSilenceHours] = useState('4')
  const [loading, setLoading] = useState(true)
  const [mutating, setMutating] = useState(false)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [listResp, summaryResp] = await Promise.all([
        api.listIncidents({
          window: windowValue,
          status,
          severity,
          assignee,
          silenced,
          search: search.trim(),
          sort,
          limit: LIMIT,
          offset: 0,
        }),
        api.getIncidentSummary({
          window: windowValue,
          status,
          severity,
          assignee,
          silenced,
          search: search.trim(),
          sort,
        }),
      ])
      setItems(listResp.items || [])
      setSummary(summaryResp.summary || {})
      if (listResp.items?.length) {
        setSelectedIncidentId((current) =>
          listResp.items.some((item) => item.incident_id === current)
            ? current
            : listResp.items[0].incident_id
        )
      } else {
        setSelectedIncidentId(null)
      }
    } catch (err) {
      console.error('Failed to load incidents', err)
      setItems([])
      setSummary({})
      setSelectedIncidentId(null)
      setError('Unable to load incidents.')
    } finally {
      setLoading(false)
    }
  }, [windowValue, status, severity, assignee, silenced, search, sort])

  useEffect(() => {
    loadData()
  }, [loadData])

  const selectedIncident = useMemo(
    () => items.find((item) => item.incident_id === selectedIncidentId) || items[0] || null,
    [items, selectedIncidentId]
  )

  useEffect(() => {
    if (!selectedIncident) {
      setAssigneeInput('')
      setWorkflowNote('')
      return
    }
    setAssigneeInput(selectedIncident.workflow.assignee || '')
    setWorkflowNote(selectedIncident.workflow.note || '')
  }, [selectedIncident?.incident_id])

  const applyAction = useCallback(
    async (action: IncidentPatchRequest['action'], extra: Omit<IncidentPatchRequest, 'action'> = {}) => {
      if (!selectedIncident) return
      setMutating(true)
      setError('')
      try {
        await api.updateIncident(
          selectedIncident.incident_id,
          {
            action,
            ...extra,
          },
          { window: windowValue }
        )
        await loadData()
        setSelectedIncidentId(selectedIncident.incident_id)
      } catch (err) {
        console.error('Failed incident action', err)
        setError('Incident workflow update failed.')
      } finally {
        setMutating(false)
      }
    },
    [selectedIncident, windowValue, loadData]
  )

  return (
    <Stack gap="lg">
      <Card withBorder shadow="sm" radius="md" bg="gray.0">
        <Group justify="space-between" align="center" wrap="wrap" gap="sm">
          <Stack gap={2}>
            <Text fw={700} size="lg">Incidents</Text>
            <Text size="sm" c="gray.7">
              Dedicated workflow for alerts: assign, silence, resolve, and reopen.
            </Text>
          </Stack>
          <Group gap="xs" wrap="wrap">
            <Badge variant="light" color="red">{summary.critical || 0} critical</Badge>
            <Badge variant="light" color="orange">{summary.warning || 0} warning</Badge>
            <Badge variant="light" color="gray">{summary.open || 0} open</Badge>
            <Badge variant="light" color="blue">{summary.silenced || 0} silenced</Badge>
            <Button size="xs" variant="light" onClick={loadData} loading={loading || mutating}>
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
          <Select
            label="Sort"
            value={sort}
            onChange={(value) =>
              setSort((value as 'priority_desc' | 'priority_asc' | 'event_desc' | 'event_asc') || 'priority_desc')
            }
            data={[
              { value: 'priority_desc', label: 'Priority ↓' },
              { value: 'priority_asc', label: 'Priority ↑' },
              { value: 'event_desc', label: 'Event time ↓' },
              { value: 'event_asc', label: 'Event time ↑' },
            ]}
          />
        </SimpleGrid>

        <Group mt="sm" gap="sm" wrap="wrap">
          <Select
            label="Assignee"
            value={assignee}
            onChange={(value) => setAssignee(value || 'all')}
            data={[
              { value: 'all', label: 'All assignees' },
              { value: 'me', label: 'Assigned to me' },
              { value: 'unassigned', label: 'Unassigned' },
            ]}
            style={{ width: 220 }}
          />
          <Select
            label="Silenced"
            value={silenced}
            onChange={(value) => setSilenced((value as 'all' | 'yes' | 'no') || 'all')}
            data={[
              { value: 'all', label: 'All' },
              { value: 'yes', label: 'Silenced' },
              { value: 'no', label: 'Not silenced' },
            ]}
            style={{ width: 180 }}
          />
          <TextInput
            label="Search"
            value={search}
            onChange={(event) => setSearch(event.currentTarget.value)}
            placeholder="Host, detail, incident id"
            style={{ flex: 1, minWidth: 240 }}
          />
        </Group>
      </Card>

      {error ? (
        <Text size="sm" c="red.6">{error}</Text>
      ) : null}

      <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
        <Card withBorder radius="md" bg="gray.0">
          <Text fw={700} mb="xs">Incident Stream ({items.length})</Text>
          <ScrollArea h="calc(100vh - 320px)">
            <Stack gap="xs" pt={2}>
              {loading ? (
                <Text size="sm" c="gray.6">Loading incidents...</Text>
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
                        <Group gap="xs" wrap="nowrap">
                          <Badge color={severityColor(item.severity)} variant="light">{item.severity}</Badge>
                          <Text fw={600} style={{ overflowWrap: 'anywhere' }}>{item.title}</Text>
                        </Group>
                        <Text size="xs" c="gray.7">{item.detail}</Text>
                        <Text size="xs" c="gray.6">Last event {formatRelativeTime(item.evidence.event_ts)}</Text>
                      </Stack>
                      <Badge variant="light" color={scoreColor(item.priority_score)}>
                        Score {item.priority_score}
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
              <Group gap="xs">
                <Badge color={severityColor(selectedIncident.severity)} variant="light">{selectedIncident.severity}</Badge>
                <Text fw={700}>{selectedIncident.title}</Text>
                <Badge variant="light" color={scoreColor(selectedIncident.priority_score)}>
                  Score {selectedIncident.priority_score}
                </Badge>
              </Group>
              <Text size="sm" c="gray.7">{selectedIncident.detail}</Text>
              <Text size="xs" c="gray.6">Status: {selectedIncident.workflow.status}</Text>
              <Text size="xs" c="gray.6">Last event: {formatRelativeTime(selectedIncident.evidence.event_ts)}</Text>
              <Text size="xs" c="gray.6">Failed runs (24h): {selectedIncident.evidence.failed_runs_24h || 0}</Text>
              <Text size="xs" c="gray.6">Stale minutes: {selectedIncident.evidence.stale_minutes ?? '—'}</Text>
              <Text size="xs" c="gray.6">
                Assignee: {selectedIncident.workflow.assignee || 'Unassigned'}
                {selectedIncident.workflow.silenced_until ? ` • Silenced until ${selectedIncident.workflow.silenced_until}` : ''}
              </Text>
              <Group gap="xs" mt="xs">
                {selectedIncident.entity.device_id ? (
                  <Button
                    component={Link}
                    to={`/devices/${selectedIncident.entity.device_id}`}
                    size="compact-xs"
                    variant="light"
                  >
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
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">Select an incident.</Text>
          )}
        </Card>

        <Card withBorder radius="md" bg="gray.0">
          <Text fw={700} mb="xs">Workflow</Text>
          {selectedIncident ? (
            <Stack gap="xs">
              <TextInput
                label="Assignee"
                placeholder="operator@company"
                value={assigneeInput}
                onChange={(event) => setAssigneeInput(event.currentTarget.value)}
              />
              <TextInput
                label="Note"
                placeholder="Add incident context"
                value={workflowNote}
                onChange={(event) => setWorkflowNote(event.currentTarget.value)}
              />
              <Select
                label="Silence"
                value={silenceHours}
                onChange={(value) => setSilenceHours(value || '4')}
                data={[
                  { value: '1', label: '1 hour' },
                  { value: '4', label: '4 hours' },
                  { value: '12', label: '12 hours' },
                  { value: '24', label: '24 hours' },
                ]}
              />
              <SimpleGrid cols={2} spacing="xs" mt="xs">
                <Button
                  size="xs"
                  variant="default"
                  loading={mutating}
                  onClick={() => applyAction('acknowledge', { note: workflowNote })}
                >
                  Acknowledge
                </Button>
                <Button
                  size="xs"
                  variant="default"
                  loading={mutating}
                  onClick={() => applyAction('reopen', { note: workflowNote })}
                >
                  Reopen
                </Button>
                <Button
                  size="xs"
                  variant="default"
                  loading={mutating}
                  onClick={() =>
                    applyAction('assign', {
                      assignee_user_id: assigneeInput,
                      note: workflowNote,
                    })
                  }
                >
                  Assign
                </Button>
                <Button
                  size="xs"
                  variant="default"
                  loading={mutating}
                  onClick={() =>
                    applyAction('silence', {
                      silenced_until: new Date(Date.now() + Number(silenceHours) * 60 * 60 * 1000).toISOString(),
                      note: workflowNote,
                    })
                  }
                >
                  Silence
                </Button>
                <Button
                  size="xs"
                  variant="default"
                  loading={mutating}
                  onClick={() => applyAction('unsilence', { note: workflowNote })}
                >
                  Unsilence
                </Button>
                <Button
                  size="xs"
                  color="red"
                  loading={mutating}
                  onClick={() => applyAction('resolve', { note: workflowNote })}
                >
                  Resolve
                </Button>
              </SimpleGrid>
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">No incident selected.</Text>
          )}
        </Card>
      </SimpleGrid>
    </Stack>
  )
}
