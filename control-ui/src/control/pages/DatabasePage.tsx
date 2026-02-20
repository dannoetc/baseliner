import {
  Anchor,
  Badge,
  Button,
  Card,
  Drawer,
  Grid,
  Group,
  SegmentedControl,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi, type InstanceDatabaseStats } from '../lib/api'

type StatusFilter = 'all' | 'healthy' | 'degraded' | 'offline' | 'unknown'
type SortField = 'slug' | 'status' | 'size' | 'connections' | 'cache'
type SortDirection = 'asc' | 'desc'

function statusColor(status: InstanceDatabaseStats['status']) {
  if (status === 'healthy') return 'green'
  if (status === 'degraded') return 'yellow'
  if (status === 'offline') return 'red'
  return 'gray'
}

function formatBytes(value?: number | null) {
  if (!value || value <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let size = value
  let unitIndex = 0
  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024
    unitIndex += 1
  }
  return `${size.toFixed(size >= 100 || unitIndex === 0 ? 0 : 1)} ${units[unitIndex]}`
}

function compareRows(
  left: InstanceDatabaseStats,
  right: InstanceDatabaseStats,
  field: SortField,
  direction: SortDirection
) {
  const factor = direction === 'asc' ? 1 : -1
  const statusRank: Record<InstanceDatabaseStats['status'], number> = {
    offline: 0,
    degraded: 1,
    unknown: 2,
    healthy: 3,
  }
  if (field === 'slug') return left.slug.localeCompare(right.slug) * factor
  if (field === 'status') return (statusRank[left.status] - statusRank[right.status]) * factor
  if (field === 'size') return ((left.sizeBytes ?? 0) - (right.sizeBytes ?? 0)) * factor
  if (field === 'connections') return ((left.numBackends ?? 0) - (right.numBackends ?? 0)) * factor
  return ((left.cacheHitRatio ?? 0) - (right.cacheHitRatio ?? 0)) * factor
}

export default function DatabasePage() {
  const [filter, setFilter] = useState<StatusFilter>('all')
  const [search, setSearch] = useState('')
  const [sortField, setSortField] = useState<SortField>('size')
  const [sortDirection, setSortDirection] = useState<SortDirection>('desc')
  const [selected, setSelected] = useState<InstanceDatabaseStats | null>(null)

  const overviewQuery = useQuery({
    queryKey: ['control', 'database', 'overview'],
    queryFn: () => controlApi.getDashboardDatabase(true),
  })
  const instancesQuery = useQuery({
    queryKey: ['control', 'database', 'instances'],
    queryFn: () => controlApi.getDatabaseInstances(false),
  })

  const rows = instancesQuery.data ?? []

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return rows
      .filter((row) => (filter === 'all' ? true : row.status === filter))
      .filter((row) =>
        q.length === 0
          ? true
          : row.slug.toLowerCase().includes(q) ||
              row.databaseName.toLowerCase().includes(q) ||
              row.databaseHost.toLowerCase().includes(q)
      )
      .sort((left, right) => compareRows(left, right, sortField, sortDirection))
  }, [filter, rows, search, sortDirection, sortField])

  if (overviewQuery.isLoading || instancesQuery.isLoading) {
    return <LoadingState message="Loading tenant database status..." />
  }
  if (overviewQuery.isError || instancesQuery.isError || !overviewQuery.data || !instancesQuery.data) {
    return <ErrorState message="Unable to load database status." />
  }

  const overview = overviewQuery.data

  return (
    <Stack gap="md">
      <PageHeader
        title="Databases"
        description="Tenant Postgres health, utilization, and performance rollup."
        rightSection={
          <Group>
            <Badge color="gray" variant="light">
              checked {new Date(overview.checkedAt).toLocaleTimeString()}
            </Badge>
            <Button
              size="xs"
              variant="light"
              onClick={() => {
                void overviewQuery.refetch()
                void instancesQuery.refetch()
              }}
            >
              Refresh
            </Button>
          </Group>
        }
      />

      <SummaryChips
        items={[
          { label: 'Total', value: overview.totalDatabases },
          { label: 'Healthy', value: overview.healthyDatabases },
          { label: 'Degraded', value: overview.degradedDatabases },
          { label: 'Offline', value: overview.offlineDatabases },
          { label: 'Unknown', value: overview.unknownDatabases },
          { label: 'Size (GiB)', value: Number((overview.totalSizeBytes / (1024 ** 3)).toFixed(2)) },
        ]}
      />

      <Card padding="md">
        <Stack gap="sm">
          <Group justify="space-between" align="flex-end" wrap="wrap">
            <SegmentedControl
              size="xs"
              value={filter}
              onChange={(value) => setFilter(value as StatusFilter)}
              data={[
                { label: 'All', value: 'all' },
                { label: 'Healthy', value: 'healthy' },
                { label: 'Degraded', value: 'degraded' },
                { label: 'Offline', value: 'offline' },
                { label: 'Unknown', value: 'unknown' },
              ]}
            />
            <TextInput
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
              placeholder="Search slug, database, host"
              w={360}
            />
          </Group>

          <Group gap={8}>
            <SegmentedControl
              size="xs"
              value={sortField}
              onChange={(value) => setSortField(value as SortField)}
              data={[
                { label: 'Size', value: 'size' },
                { label: 'Connections', value: 'connections' },
                { label: 'Cache', value: 'cache' },
                { label: 'Status', value: 'status' },
                { label: 'Slug', value: 'slug' },
              ]}
            />
            <SegmentedControl
              size="xs"
              value={sortDirection}
              onChange={(value) => setSortDirection(value as SortDirection)}
              data={[
                { label: 'Desc', value: 'desc' },
                { label: 'Asc', value: 'asc' },
              ]}
            />
          </Group>

          <CompactTable>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Tenant</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Database</Table.Th>
                <Table.Th>Size</Table.Th>
                <Table.Th>Connections</Table.Th>
                <Table.Th>Cache Hit</Table.Th>
                <Table.Th>Txn Commit</Table.Th>
                <Table.Th>Txn Rollback</Table.Th>
                <Table.Th>Error</Table.Th>
                <Table.Th>Details</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {filteredRows.map((row) => (
                <Table.Tr key={row.instanceId}>
                  <Table.Td>
                    <Stack gap={0}>
                      <Anchor component={Link} to={`/instances/${row.instanceId}`} size="sm" fw={600}>
                        {row.slug}
                      </Anchor>
                      <Text size="xs" c="dimmed">
                        {row.instanceId}
                      </Text>
                    </Stack>
                  </Table.Td>
                  <Table.Td>
                    <Badge color={statusColor(row.status)} variant="light">
                      {row.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <Stack gap={0}>
                      <Text size="sm">{row.databaseName}</Text>
                      <Text size="xs" c="dimmed">
                        {row.databaseHost}
                        {row.databasePort ? `:${row.databasePort}` : ''}
                      </Text>
                    </Stack>
                  </Table.Td>
                  <Table.Td>{formatBytes(row.sizeBytes)}</Table.Td>
                  <Table.Td>{row.numBackends ?? '-'}</Table.Td>
                  <Table.Td>
                    {row.cacheHitRatio == null ? '-' : `${(row.cacheHitRatio * 100).toFixed(1)}%`}
                  </Table.Td>
                  <Table.Td>{row.xactCommit ?? '-'}</Table.Td>
                  <Table.Td>{row.xactRollback ?? '-'}</Table.Td>
                  <Table.Td>
                    <Text size="xs" c={row.lastError ? 'red' : 'dimmed'}>
                      {row.lastError || '-'}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Button size="xs" variant="light" onClick={() => setSelected(row)}>
                      Inspect
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </CompactTable>
        </Stack>
      </Card>

      <Drawer
        opened={selected !== null}
        onClose={() => setSelected(null)}
        title={selected ? `Database detail: ${selected.slug}` : 'Database detail'}
        position="right"
        size="lg"
      >
        {selected ? (
          <Stack gap="md">
            <Group justify="space-between">
              <Stack gap={0}>
                <Text fw={700} size="lg">
                  {selected.databaseName}
                </Text>
                <Text size="sm" c="dimmed">
                  {selected.databaseHost}
                  {selected.databasePort ? `:${selected.databasePort}` : ''}
                </Text>
              </Stack>
              <Badge color={statusColor(selected.status)} variant="light">
                {selected.status}
              </Badge>
            </Group>

            <Group gap={8}>
              <Button component={Link} to={`/instances/${selected.instanceId}`} size="xs" variant="light">
                Open Instance
              </Button>
              <Button
                size="xs"
                variant="light"
                onClick={() => {
                  void overviewQuery.refetch()
                  void instancesQuery.refetch()
                }}
              >
                Refresh Stats
              </Button>
            </Group>

            <Grid>
              <Grid.Col span={6}>
                <Card withBorder padding="sm">
                  <Text size="xs" c="dimmed">
                    Size
                  </Text>
                  <Text fw={600}>{formatBytes(selected.sizeBytes)}</Text>
                </Card>
              </Grid.Col>
              <Grid.Col span={6}>
                <Card withBorder padding="sm">
                  <Text size="xs" c="dimmed">
                    Backends
                  </Text>
                  <Text fw={600}>{selected.numBackends ?? '-'}</Text>
                </Card>
              </Grid.Col>
              <Grid.Col span={6}>
                <Card withBorder padding="sm">
                  <Text size="xs" c="dimmed">
                    Cache Hit
                  </Text>
                  <Text fw={600}>
                    {selected.cacheHitRatio == null ? '-' : `${(selected.cacheHitRatio * 100).toFixed(2)}%`}
                  </Text>
                </Card>
              </Grid.Col>
              <Grid.Col span={6}>
                <Card withBorder padding="sm">
                  <Text size="xs" c="dimmed">
                    User
                  </Text>
                  <Text fw={600}>{selected.databaseUser}</Text>
                </Card>
              </Grid.Col>
            </Grid>

            <Card withBorder padding="sm">
              <Stack gap={6}>
                <Text fw={600}>Transaction Counters</Text>
                <Group justify="space-between">
                  <Text size="sm">Commits</Text>
                  <Text size="sm" fw={600}>
                    {selected.xactCommit ?? '-'}
                  </Text>
                </Group>
                <Group justify="space-between">
                  <Text size="sm">Rollbacks</Text>
                  <Text size="sm" fw={600}>
                    {selected.xactRollback ?? '-'}
                  </Text>
                </Group>
                <Group justify="space-between">
                  <Text size="sm">Blocks Read</Text>
                  <Text size="sm" fw={600}>
                    {selected.blksRead ?? '-'}
                  </Text>
                </Group>
                <Group justify="space-between">
                  <Text size="sm">Blocks Hit</Text>
                  <Text size="sm" fw={600}>
                    {selected.blksHit ?? '-'}
                  </Text>
                </Group>
                <Group justify="space-between">
                  <Text size="sm">Deadlocks</Text>
                  <Text size="sm" fw={600}>
                    {selected.deadlocks ?? '-'}
                  </Text>
                </Group>
              </Stack>
            </Card>

            <Card withBorder padding="sm">
              <Stack gap={6}>
                <Text fw={600}>Health Metadata</Text>
                <Group justify="space-between">
                  <Text size="sm">Last Checked</Text>
                  <Text size="sm" fw={600}>
                    {selected.lastCheckedAt ? new Date(selected.lastCheckedAt).toLocaleString() : '-'}
                  </Text>
                </Group>
                <Group justify="space-between">
                  <Text size="sm">Stats Reset</Text>
                  <Text size="sm" fw={600}>
                    {selected.statsReset ? new Date(selected.statsReset).toLocaleString() : '-'}
                  </Text>
                </Group>
                <Text size="sm" c={selected.lastError ? 'red' : 'dimmed'}>
                  {selected.lastError || 'No active database errors.'}
                </Text>
              </Stack>
            </Card>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  )
}
