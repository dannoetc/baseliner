import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  ScrollArea,
  Stack,
  Table,
  Tabs,
  Text,
} from '@mantine/core'

import {
  getDeviceCommand,
  listDeviceCommandEvents,
  type DeviceCommandEventRecord,
} from '../../lib/adminApi'

type Props = {
  opened: boolean
  onClose: () => void
  tenantId: string | null
  commandId: string | null
  actionLoading?: string | null
  onRetry: (commandId: string) => Promise<void>
  onCancel: (commandId: string) => Promise<void>
}

function statusColor(status?: string | null) {
  const s = String(status ?? '').toLowerCase()
  if (['succeeded', 'success', 'ok'].includes(s)) return 'olive'
  if (['pending', 'leased', 'running', 'in_progress'].includes(s)) return 'blue'
  if (['failed', 'error', 'expired', 'canceled'].includes(s)) return 'red'
  return 'gray'
}

function statusLabel(status?: string | null) {
  return String(status ?? 'unknown').replace(/_/g, ' ').toUpperCase()
}

function durationLabel(start?: string | null, end?: string | null): string {
  if (!start) return '—'
  const startTs = new Date(start).getTime()
  const endTs = end ? new Date(end).getTime() : Date.now()
  if (Number.isNaN(startTs) || Number.isNaN(endTs) || endTs < startTs) return '—'
  const seconds = Math.round((endTs - startTs) / 1000)
  return `${seconds}s`
}

function renderTransportEvidence(events: DeviceCommandEventRecord[]) {
  return events.filter((event) =>
    ['upload', 'complete', 'watchdog', 'transport'].includes(String(event.phase || '').toLowerCase())
  )
}

export default function CommandExecutionModal({
  opened,
  onClose,
  tenantId,
  commandId,
  actionLoading,
  onRetry,
  onCancel,
}: Props) {
  const commandQuery = useQuery({
    queryKey: ['deviceCommandDetail', tenantId, commandId],
    enabled: opened && !!tenantId && !!commandId,
    queryFn: () => getDeviceCommand(tenantId!, commandId!),
    refetchInterval: (query) => {
      const status = String(query.state.data?.status ?? '').toLowerCase()
      if (status === 'pending' || status === 'leased') return 2000
      return false
    },
  })

  const eventsQuery = useQuery({
    queryKey: ['deviceCommandEvents', tenantId, commandId],
    enabled: opened && !!tenantId && !!commandId,
    queryFn: () => listDeviceCommandEvents(tenantId!, commandId!, { limit: 500 }),
    refetchInterval: (query) => {
      const hasTerminal = (query.state.data?.items || []).some((event) =>
        ['complete', 'watchdog'].includes(String(event.phase || '').toLowerCase())
      )
      return hasTerminal ? false : 2000
    },
  })

  const command = commandQuery.data ?? null
  const events = eventsQuery.data?.items ?? []
  const transportEvents = useMemo(() => renderTransportEvidence(events), [events])
  const parsedOutput = useMemo(() => {
    const raw = command?.output ?? ''
    if (!raw) return null
    try {
      const parsed = JSON.parse(raw)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed as Record<string, any>
      }
    } catch {
      return null
    }
    return null
  }, [command?.output])

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Command Execution"
      size="xl"
      centered
      padding="lg"
    >
      {commandQuery.isLoading ? (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      ) : command ? (
        <Stack gap="md">
          <Group justify="space-between" align="flex-start">
            <Stack gap={2}>
              <Text fw={700}>{command.id}</Text>
              <Text size="xs" c="dimmed">
                {command.type} • created {new Date(command.created_at).toLocaleString()}
              </Text>
              <Text size="xs" c="dimmed">
                Duration: {durationLabel(command.started_at || command.leased_at, command.finished_at || command.completed_at)}
              </Text>
            </Stack>
            <Group gap="xs">
              <Badge variant="light" color={statusColor(command.status)}>
                {statusLabel(command.status)}
              </Badge>
              {command.progress_state ? (
                <Badge variant="outline" color={command.progress_state === 'stalled' ? 'red' : 'gray'}>
                  {statusLabel(command.progress_state)}
                </Badge>
              ) : null}
            </Group>
          </Group>

          <Group justify="flex-end">
            {(command.status === 'failed' || command.status === 'expired') && (
              <Button
                size="xs"
                variant="default"
                onClick={() => void onRetry(command.id)}
                loading={actionLoading === 'Retry command'}
              >
                Retry
              </Button>
            )}
            {(command.status === 'pending' || command.status === 'leased') && (
              <Button
                size="xs"
                color="red"
                variant="light"
                onClick={() => void onCancel(command.id)}
                loading={actionLoading === 'Cancel command'}
              >
                Cancel
              </Button>
            )}
          </Group>

          <Tabs defaultValue="timeline">
            <Tabs.List>
              <Tabs.Tab value="summary">Summary</Tabs.Tab>
              <Tabs.Tab value="timeline">Execution timeline</Tabs.Tab>
              <Tabs.Tab value="output">Endpoint output</Tabs.Tab>
              <Tabs.Tab value="transport">Transport diagnostics</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="summary" pt="md">
              <Stack gap={4}>
                <Text size="sm">
                  <b>Last progress:</b>{' '}
                  {command.last_progress_message || 'No progress reported yet.'}
                </Text>
                <Text size="sm">
                  <b>Lease window:</b>{' '}
                  {command.leased_at ? new Date(command.leased_at).toLocaleString() : '—'} →{' '}
                  {command.lease_expires_at ? new Date(command.lease_expires_at).toLocaleString() : '—'}
                </Text>
                <Text size="sm">
                  <b>Started:</b>{' '}
                  {command.started_at ? new Date(command.started_at).toLocaleString() : '—'}
                </Text>
                <Text size="sm">
                  <b>Finished:</b>{' '}
                  {command.finished_at ? new Date(command.finished_at).toLocaleString() : '—'}
                </Text>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="timeline" pt="md">
              {eventsQuery.isLoading ? (
                <Text c="dimmed" size="sm">
                  Loading progress events...
                </Text>
              ) : events.length === 0 ? (
                <Text c="dimmed" size="sm">
                  No execution timeline events yet.
                </Text>
              ) : (
                <ScrollArea h={300}>
                  <Table withTableBorder verticalSpacing="xs">
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Time</Table.Th>
                        <Table.Th>Phase</Table.Th>
                        <Table.Th>Level</Table.Th>
                        <Table.Th>Message</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {events.map((event) => (
                        <Table.Tr key={event.id}>
                          <Table.Td>{new Date(event.created_at).toLocaleString()}</Table.Td>
                          <Table.Td>{event.phase}</Table.Td>
                          <Table.Td>
                            <Badge size="xs" variant="light" color={statusColor(event.level)}>
                              {statusLabel(event.level)}
                            </Badge>
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={2}>
                              <Text size="sm">{event.message}</Text>
                              {event.data && Object.keys(event.data).length ? (
                                <Text size="xs" c="dimmed">
                                  {JSON.stringify(event.data)}
                                </Text>
                              ) : null}
                            </Stack>
                          </Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              )}
            </Tabs.Panel>

            <Tabs.Panel value="output" pt="md">
              <Stack gap="sm">
                {parsedOutput ? (
                  <Stack gap={4}>
                    <Text size="sm">
                      <b>Exit code:</b> {String(parsedOutput.exit_code ?? '—')}
                    </Text>
                    {parsedOutput.stdout ? (
                      <Text size="xs" ff="monospace">
                        stdout: {String(parsedOutput.stdout)}
                      </Text>
                    ) : null}
                    {parsedOutput.stderr ? (
                      <Text size="xs" ff="monospace">
                        stderr: {String(parsedOutput.stderr)}
                      </Text>
                    ) : null}
                  </Stack>
                ) : (
                  <Text size="sm" c="dimmed">
                    Structured output not available.
                  </Text>
                )}
                <Text size="sm" fw={600}>
                  Raw output
                </Text>
                <ScrollArea h={120}>
                  <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{command.output ?? '—'}</pre>
                </ScrollArea>
                <Text size="sm" fw={600}>
                  Error
                </Text>
                <ScrollArea h={100}>
                  <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{command.error ?? '—'}</pre>
                </ScrollArea>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="transport" pt="md">
              {transportEvents.length === 0 ? (
                <Text size="sm" c="dimmed">
                  No transport diagnostics captured yet.
                </Text>
              ) : (
                <Stack gap="xs">
                  {transportEvents.map((event) => (
                    <Group key={event.id} justify="space-between" wrap="nowrap">
                      <Text size="sm">
                        {new Date(event.created_at).toLocaleString()} • {event.message}
                      </Text>
                      <Badge size="xs" variant="outline" color={statusColor(event.level)}>
                        {statusLabel(event.phase)}
                      </Badge>
                    </Group>
                  ))}
                </Stack>
              )}
            </Tabs.Panel>
          </Tabs>
        </Stack>
      ) : (
        <Text c="dimmed" size="sm">
          Command details unavailable.
        </Text>
      )}
    </Modal>
  )
}
