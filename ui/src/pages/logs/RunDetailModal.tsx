import { useEffect, useMemo, useState } from 'react'
import { Alert, Badge, Group, Loader, Modal, Stack, Table, Text } from '@mantine/core'
import { apiFetch } from '../../lib/api'
import LogTable from '../../components/LogTable'
import type { LogEvent } from '../../api/logs'

type RunItemDetail = {
  id: string
  ordinal: number
  resource_type: string
  resource_id: string
  name?: string | null
  changed: boolean
  reboot_required: boolean
  status_detect: string
  status_remediate: string
  status_validate: string
}

type LogEventDetail = {
  id: string
  ts: string
  level: 'debug' | 'info' | 'warning' | 'error'
  message: string
  data: Record<string, unknown>
  run_item_id?: string | null
}

type RunDetailResponse = {
  id: string
  device_id: string
  kind?: string | null
  correlation_id?: string | null
  started_at: string
  ended_at?: string | null
  status: string
  summary: Record<string, unknown>
  items: RunItemDetail[]
  logs: LogEventDetail[]
}

const statusColor: Record<string, string> = {
  ok: 'green',
  warning: 'yellow',
  fail: 'red'
}

export default function RunDetailModal({
  runId,
  opened,
  onClose,
  deviceNameById = {},
}: {
  runId: string | null
  opened: boolean
  onClose: () => void
  deviceNameById?: Record<string, string>
}) {
  const [data, setData] = useState<RunDetailResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!runId || !opened) return
    let mounted = true
    const load = async () => {
      setLoading(true)
      setError(null)
      try {
        const resp = await apiFetch<RunDetailResponse>(`/api/v1/admin/runs/${runId}`)
        if (mounted) setData(resp)
      } catch (err) {
        if (mounted) setError('Unable to load run detail.')
      } finally {
        if (mounted) setLoading(false)
      }
    }
    load()
    return () => {
      mounted = false
    }
  }, [runId, opened])

  const logItems = useMemo<LogEvent[]>(() => {
    if (!data) return []
    return data.logs.map((log) => ({
      id: log.id,
      ts: log.ts,
      level: log.level,
      message: log.message,
      data: log.data,
      run_id: data.id,
      run_item_id: log.run_item_id ?? null,
      device_id: data.device_id
    }))
  }, [data])

  const durationSeconds = useMemo(() => {
    if (!data?.started_at) return null
    const start = new Date(data.started_at).getTime()
    const end = data.ended_at ? new Date(data.ended_at).getTime() : Date.now()
    return Math.max(0, Math.round((end - start) / 1000))
  }, [data])

  return (
    <Modal opened={opened} onClose={onClose} title="Run Detail" size="xl">
      {loading && (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      )}
      {error && <Alert color="red">{error}</Alert>}
      {data && (
        <Stack gap="md">
          <Group justify="space-between">
            <Stack gap={2}>
              <Text fw={600}>{data.id}</Text>
              <Text fz={12} c="dimmed">
                {deviceNameById[data.device_id] ?? data.device_id} • {new Date(data.started_at).toLocaleString()}
              </Text>
            </Stack>
            <Group>
              <Badge color={statusColor[data.status] ?? 'gray'} variant="light">
                {data.status}
              </Badge>
              {durationSeconds !== null && <Badge variant="outline">{durationSeconds}s</Badge>}
            </Group>
          </Group>

          <Stack gap={4}>
            <Text fw={600} fz={13}>
              Run Items
            </Text>
            <Table withTableBorder verticalSpacing="sm" horizontalSpacing="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Order</Table.Th>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Resource</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Changed</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {data.items.map((item) => (
                  <Table.Tr key={item.id}>
                    <Table.Td>{item.ordinal}</Table.Td>
                    <Table.Td>{item.name ?? item.resource_id}</Table.Td>
                    <Table.Td>{item.resource_type}</Table.Td>
                    <Table.Td>{item.status_validate}</Table.Td>
                    <Table.Td>{item.changed ? 'Yes' : 'No'}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Stack>

          <Stack gap={4}>
            <Text fw={600} fz={13}>
              Logs
            </Text>
            <LogTable items={logItems} deviceNameById={deviceNameById} />
          </Stack>
        </Stack>
      )}
    </Modal>
  )
}
