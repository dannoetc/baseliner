import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Badge, Card, Group, Table, Text, Title } from '@mantine/core'
import { api } from '../lib/api'

function fmt(ts?: string | null) {
  if (!ts) return ''
  try {
    return new Date(ts).toLocaleString()
  } catch {
    return ts
  }
}

export default function DevicesPage() {
  const q = useQuery({
    queryKey: ['devices'],
    queryFn: () => api.listDevices({ limit: 100, offset: 0, include_health: true })
  })

  if (q.isLoading) return <Text>Loading…</Text>
  if (q.isError) return <pre>{JSON.stringify(q.error, null, 2)}</pre>

  const items: any[] = q.data?.items || []

  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <Title order={2} m={0} fz={18} c="#1F2937">
          Devices
        </Title>
        <Text fz={12} c="dimmed">
          Showing {items.length} devices (limit=100)
        </Text>
      </Group>

      <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Hostname</Table.Th>
            <Table.Th>OS</Table.Th>
            <Table.Th>Status</Table.Th>
            <Table.Th>Last seen</Table.Th>
            <Table.Th>Health</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {items.map((d) => (
            <Table.Tr key={d.id}>
              <Table.Td>
                <Text component={Link} to={`/devices/${d.id}`} fw={600} c="olive" style={{ textDecoration: 'none' }}>
                  {d.hostname || d.device_key || d.id}
                </Text>
              </Table.Td>
              <Table.Td>{[d.os, d.os_version].filter(Boolean).join(' ')}</Table.Td>
              <Table.Td>{d.status}</Table.Td>
              <Table.Td>{fmt(d.last_seen_at)}</Table.Td>
              <Table.Td>
                {d.health?.status ? (
                  <Badge variant="light" color={(d.health.status || '').toLowerCase() === 'unhealthy' ? 'red' : 'green'}>
                    {d.health.status}
                  </Badge>
                ) : (
                  <Text fz={12} c="dimmed">
                    —
                  </Text>
                )}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Card>
  )
}
