import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Badge, Button, Card, Group, Table, Text, Title } from '@mantine/core'
import { api } from '../lib/api'

export default function PoliciesPage() {
  const nav = useNavigate()
  const q = useQuery({
    queryKey: ['policies'],
    queryFn: () => api.listPolicies({ limit: 200, offset: 0, include_inactive: true })
  })

  if (q.isLoading) return <Text>Loading…</Text>
  if (q.isError) return <pre>{JSON.stringify(q.error, null, 2)}</pre>

  const items: any[] = q.data?.items || []

  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <div>
          <Title order={2} m={0} fz={18} c="#1F2937">
            Policies
          </Title>
          <Text fz={12} c="dimmed">
            Create/edit happens via POST /api/v1/admin/policies
          </Text>
        </div>
        <Button color="olive" onClick={() => nav('/policies/new')}>
          New policy
        </Button>
      </Group>

      <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Name</Table.Th>
            <Table.Th>Active</Table.Th>
            <Table.Th>Updated</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {items.map((p) => (
            <Table.Tr key={p.id}>
              <Table.Td>
                <Text component={Link} to={`/policies/${p.id}`} fw={600} c="olive" style={{ textDecoration: 'none' }}>
                  {p.name}
                </Text>
              </Table.Td>
              <Table.Td>
                <Badge variant="light" color={p.is_active ? 'green' : 'gray'}>
                  {p.is_active ? 'Active' : 'Inactive'}
                </Badge>
              </Table.Td>
              <Table.Td>{p.updated_at ? new Date(p.updated_at).toLocaleString() : ''}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Card>
  )
}
