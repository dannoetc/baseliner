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
  Tooltip,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState, TableSkeleton } from '../components/States'
import { controlApi } from '../lib/api'

function formatActorLabel(actor: string): string {
  const trimmed = actor.trim()
  if (trimmed.length <= 36) return trimmed
  return `${trimmed.slice(0, 14)}…${trimmed.slice(-8)}`
}

export default function AuditPage() {
  const [searchParams, setSearchParams] = useSearchParams()

  // Read from URL or use defaults
  const [search, setSearch] = useState(searchParams.get('search') || '')
  const [action, setAction] = useState<string | null>(searchParams.get('action') || null)
  const [page, setPage] = useState(Number(searchParams.get('page')) || 1)
  const pageSize = 10

  // Debounce search to avoid excessive URL updates
  const [debouncedSearch] = useDebouncedValue(search, 300)

  // Sync state to URL
  useEffect(() => {
    const params = new URLSearchParams()
    if (debouncedSearch) params.set('search', debouncedSearch)
    if (action) params.set('action', action)
    if (page > 1) params.set('page', String(page))

    setSearchParams(params, { replace: true })
  }, [debouncedSearch, action, page, setSearchParams])

  const query = useQuery({
    queryKey: ['control', 'audit', debouncedSearch, action, page],
    queryFn: () =>
      controlApi.getAuditEntries({
        search: debouncedSearch,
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

      {query.isLoading && <TableSkeleton rows={pageSize} columns={4} />}
      {query.isError && (
        <ErrorState
          title="Failed to load audit entries"
          message="Unable to connect to the control plane API."
          errorCode={query.error instanceof Error ? query.error.name : undefined}
          details={query.error instanceof Error ? query.error.message : undefined}
          onRetry={() => void query.refetch()}
        />
      )}
      {query.isSuccess && (
        <Card padding="md">
          {query.data.items.length === 0 ? (
            <EmptyState
              title="No audit entries found"
              message={
                debouncedSearch || action
                  ? 'No entries matched your filters. Try adjusting your search criteria.'
                  : 'No audit entries recorded yet.'
              }
              isFiltered={Boolean(debouncedSearch || action)}
            />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th style={{ width: '240px' }}>Actor</Table.Th>
                  <Table.Th>Action</Table.Th>
                  <Table.Th>Instance</Table.Th>
                  <Table.Th>Timestamp</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {query.data.items.map((entry) => (
                  <Table.Tr key={entry.id}>
                    <Table.Td>
                      <Tooltip label={entry.actor} withArrow>
                        <Text size="sm" ff="monospace" truncate>
                          {formatActorLabel(entry.actor)}
                        </Text>
                      </Tooltip>
                    </Table.Td>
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
