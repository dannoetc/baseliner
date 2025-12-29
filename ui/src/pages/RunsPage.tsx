import { Badge, Card, Group, Table, Text, Title } from '@mantine/core'

const runs = [
  { id: 'run_001', host: 'DESKTOP-FTVVO4A', started: '2 min ago', status: 'Healthy', duration: '14s' },
  { id: 'run_002', host: 'srv-linux-01', started: '18 min ago', status: 'Healthy', duration: '11s' },
  { id: 'run_003', host: 'macbook-air', started: '3h ago', status: 'Stale', duration: '—' },
  { id: 'run_004', host: 'dev-win-02', started: '1d ago', status: 'Unknown', duration: '—' }
]

export default function RunsPage() {
  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <Title order={2} m={0} fz={18} c="#1F2937">
          Runs
        </Title>
        <Text fz={12} c="dimmed">
          Placeholder until we add /api/v1/admin/runs
        </Text>
      </Group>

      <Table verticalSpacing="sm" horizontalSpacing="sm" highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Run</Table.Th>
            <Table.Th>Host</Table.Th>
            <Table.Th>Status</Table.Th>
            <Table.Th>Started</Table.Th>
            <Table.Th>Duration</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {runs.map((r) => (
            <Table.Tr key={r.id}>
              <Table.Td>
                <Text fw={600} fz={13} c="#1F2937">
                  {r.id}
                </Text>
              </Table.Td>
              <Table.Td>{r.host}</Table.Td>
              <Table.Td>
                <Badge variant="light" color={r.status === 'Healthy' ? 'green' : r.status === 'Stale' ? 'yellow' : 'gray'}>
                  {r.status}
                </Badge>
              </Table.Td>
              <Table.Td>{r.started}</Table.Td>
              <Table.Td>{r.duration}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Card>
  )
}
