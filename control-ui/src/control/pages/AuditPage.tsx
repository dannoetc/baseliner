import {
  Button,
  Card,
  Group,
  Pagination,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function AuditPage() {
  const [search, setSearch] = useState('')
  const [action, setAction] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const pageSize = 10

  const query = useQuery({
    queryKey: ['control', 'audit', search, action, page],
    queryFn: () =>
      controlApi.getAuditEntries({
        search,
        action: action || undefined,
        page,
        pageSize,
      }),
  })

  return (
    <Stack gap="md">
      <PageHeader
        title="Audit & activity"
        description="Operator actions and feed events."
        rightSection={
          <Button variant="light" onClick={() => void query.refetch()}>
            Refresh
          </Button>
        }
      />

      {query.data ? (
        <SummaryChips
          items={[
            { label: 'Total', value: query.data.total },
            {
              label: 'Instance Sync',
              value: query.data.items.filter((entry) => entry.action === 'instance.sync').length,
            },
            {
              label: 'Freeze/Unfreeze',
              value: query.data.items.filter((entry) => entry.action.includes('freeze')).length,
            },
            {
              label: 'Feed Publish',
              value: query.data.items.filter((entry) => entry.action === 'feed.publish').length,
            },
            {
              label: 'With Instance',
              value: query.data.items.filter((entry) => Boolean(entry.instanceId)).length,
            },
            {
              label: 'Current Page',
              value: query.data.items.length,
            },
          ]}
        />
      ) : null}

      <Card padding="md">
        <SimpleGrid cols={{ base: 1, md: 3 }} spacing="sm">
          <TextInput
            label="Search"
            placeholder="Actor, action, instance"
            value={search}
            onChange={(event) => setSearch(event.currentTarget.value)}
          />
          <Select
            label="Action"
            data={['instance.sync', 'instance.freeze', 'feed.publish']}
            value={action}
            onChange={setAction}
            clearable
          />
        </SimpleGrid>
      </Card>

      {query.isLoading && <LoadingState message="Loading audit entries..." />}
      {query.isError && <ErrorState message="Unable to load audit entries." />}
      {query.isSuccess && (
        <Card padding="md">
          {query.data.items.length === 0 ? (
            <EmptyState message="No audit entries matched your filters." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Actor</Table.Th>
                  <Table.Th>Action</Table.Th>
                  <Table.Th>Instance</Table.Th>
                  <Table.Th>Timestamp</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {query.data.items.map((entry) => (
                  <Table.Tr key={entry.id}>
                    <Table.Td>{entry.actor}</Table.Td>
                    <Table.Td>{entry.action}</Table.Td>
                    <Table.Td>{entry.instanceName ?? '—'}</Table.Td>
                    <Table.Td>{new Date(entry.timestamp).toLocaleString()}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
          <Group justify="space-between" mt="md">
            <Text size="sm" c="dimmed">
              {query.data.total} entries
            </Text>
            <Pagination
              total={Math.max(1, Math.ceil(query.data.total / pageSize))}
              value={page}
              onChange={setPage}
            />
          </Group>
        </Card>
      )}
    </Stack>
  )
}
