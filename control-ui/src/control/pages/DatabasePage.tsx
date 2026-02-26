import {
  Anchor,
  Badge,
  Box,
  Button,
  Card,
  Grid,
  Group,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi, type InstanceDatabaseStats } from '../lib/api'

type StatusFilter = 'all' | 'healthy' | 'degraded' | 'offline' | 'unknown'
type SortField = 'slug' | 'status' | 'size' | 'connections' | 'cache'
type SortDirection = 'asc' | 'desc'

function statusColor(status: InstanceDatabaseStats['status']) {
  if (status === 'healthy') return 'olive'
  if (status === 'degraded') return 'orange'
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
  const isLargeLayout = useMediaQuery('(min-width: 1200px)')
  const [filter, setFilter] = useState<StatusFilter>('all')
  const [search, setSearch] = useState('')
  const [sortField, setSortField] = useState<SortField>('size')
  const [sortDirection, setSortDirection] = useState<SortDirection>('desc')
  const [selectedInstanceId, setSelectedInstanceId] = useState<string | null>(null)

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

  useEffect(() => {
    if (filteredRows.length === 0) {
      setSelectedInstanceId(null)
      return
    }
    if (!selectedInstanceId || !filteredRows.some((row) => row.instanceId === selectedInstanceId)) {
      setSelectedInstanceId(filteredRows[0].instanceId)
    }
  }, [filteredRows, selectedInstanceId])

  const selected = useMemo(
    () => rows.find((row) => row.instanceId === selectedInstanceId) ?? null,
    [rows, selectedInstanceId]
  )

  const paneMinHeight = isLargeLayout ? 620 : 460

  const selectByOffset = (offset: number) => {
    if (filteredRows.length === 0) return
    const current = selectedInstanceId
      ? filteredRows.findIndex((row) => row.instanceId === selectedInstanceId)
      : 0
    const safeCurrent = current < 0 ? 0 : current
    const next = Math.min(filteredRows.length - 1, Math.max(0, safeCurrent + offset))
    setSelectedInstanceId(filteredRows[next].instanceId)
  }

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
          { label: 'Size (GiB)', value: Number((overview.totalSizeBytes / 1024 ** 3).toFixed(2)) },
        ]}
      />

      <Card padding="md">
        <Grid gutter="lg" align="end">
          <Grid.Col span={{ base: 12, md: 6, lg: 5 }}>
            <TextInput
              label="Search"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
              placeholder="Slug, database, host"
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, lg: 2 }}>
            <Select
              label="Status"
              value={filter}
              onChange={(value) => setFilter((value as StatusFilter | null) ?? 'all')}
              data={[
                { value: 'all', label: 'All' },
                { value: 'healthy', label: 'Healthy' },
                { value: 'degraded', label: 'Degraded' },
                { value: 'offline', label: 'Offline' },
                { value: 'unknown', label: 'Unknown' },
              ]}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, lg: 2 }}>
            <Select
              label="Sort by"
              value={sortField}
              onChange={(value) => setSortField((value as SortField | null) ?? 'size')}
              data={[
                { value: 'size', label: 'Size' },
                { value: 'connections', label: 'Connections' },
                { value: 'cache', label: 'Cache hit' },
                { value: 'status', label: 'Status' },
                { value: 'slug', label: 'Slug' },
              ]}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, lg: 2 }}>
            <Select
              label="Direction"
              value={sortDirection}
              onChange={(value) => setSortDirection((value as SortDirection | null) ?? 'desc')}
              data={[
                { value: 'desc', label: 'Desc' },
                { value: 'asc', label: 'Asc' },
              ]}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, lg: 1 }}>
            <Button
              variant="light"
              fullWidth
              onClick={() => {
                setFilter('all')
                setSearch('')
                setSortField('size')
                setSortDirection('desc')
              }}
            >
              Reset
            </Button>
          </Grid.Col>
        </Grid>
      </Card>

      {filteredRows.length === 0 ? (
        <Card padding="md">
          <EmptyState
            title="No databases found"
            message={
              filter !== 'all' || search.trim().length > 0
                ? 'No databases matched your filters.'
                : 'No tenant databases have been discovered yet.'
            }
            isFiltered={filter !== 'all' || search.trim().length > 0}
          />
        </Card>
      ) : (
        <Card padding="md">
          <Grid gutter="md" align="stretch">
            <Grid.Col span={{ base: 12, lg: 7 }} style={{ display: 'flex' }}>
              <Card withBorder padding="sm" radius="md" style={{ flex: 1, minHeight: paneMinHeight }}>
                <Stack gap="xs" h="100%">
                  <Text size="xs" c="dimmed">
                    Tip: use Up/Down + Enter to inspect rows.
                  </Text>
                  <Box style={{ flex: 1, minHeight: 0 }}>
                    <ScrollArea h="100%">
                      <CompactTable>
                        <Table.Thead>
                          <Table.Tr>
                            <Table.Th>Tenant</Table.Th>
                            <Table.Th>Status</Table.Th>
                            <Table.Th>Database</Table.Th>
                            <Table.Th>Size</Table.Th>
                            <Table.Th>Connections</Table.Th>
                            <Table.Th>Cache Hit</Table.Th>
                          </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                          {filteredRows.map((row) => {
                            const active = row.instanceId === selectedInstanceId
                            return (
                              <Table.Tr
                                key={row.instanceId}
                                onClick={() => setSelectedInstanceId(row.instanceId)}
                                tabIndex={0}
                                aria-selected={active}
                                onKeyDown={(event) => {
                                  if (event.key === 'Enter' || event.key === ' ') {
                                    event.preventDefault()
                                    setSelectedInstanceId(row.instanceId)
                                  }
                                  if (event.key === 'ArrowDown') {
                                    event.preventDefault()
                                    selectByOffset(1)
                                  }
                                  if (event.key === 'ArrowUp') {
                                    event.preventDefault()
                                    selectByOffset(-1)
                                  }
                                }}
                                style={{
                                  cursor: 'pointer',
                                  background: active ? 'var(--mantine-color-olive-0)' : 'transparent',
                                }}
                              >
                                <Table.Td>
                                  <Anchor
                                    component={Link}
                                    to={`/instances/${row.instanceId}`}
                                    size="md"
                                    fw={700}
                                    c="olive.9"
                                    underline="never"
                                  >
                                    {row.slug}
                                  </Anchor>
                                  <Text size="xs" c="dimmed">
                                    {row.instanceId}
                                  </Text>
                                </Table.Td>
                                <Table.Td>
                                  <Badge color={statusColor(row.status)} variant="light">
                                    {row.status}
                                  </Badge>
                                </Table.Td>
                                <Table.Td>
                                  <Text size="sm">{row.databaseName}</Text>
                                  <Text size="xs" c="dimmed">
                                    {row.databaseHost}
                                    {row.databasePort ? `:${row.databasePort}` : ''}
                                  </Text>
                                </Table.Td>
                                <Table.Td>{formatBytes(row.sizeBytes)}</Table.Td>
                                <Table.Td>{row.numBackends ?? '-'}</Table.Td>
                                <Table.Td>
                                  {row.cacheHitRatio == null ? '-' : `${(row.cacheHitRatio * 100).toFixed(1)}%`}
                                </Table.Td>
                              </Table.Tr>
                            )
                          })}
                        </Table.Tbody>
                      </CompactTable>
                    </ScrollArea>
                  </Box>
                  <Text size="sm" c="dimmed">
                    {filteredRows.length} databases
                  </Text>
                </Stack>
              </Card>
            </Grid.Col>

            <Grid.Col
              span={{ base: 12, lg: 5 }}
              style={isLargeLayout ? { position: 'sticky', top: 84, alignSelf: 'flex-start' } : undefined}
            >
              <Card withBorder padding="md" radius="md" style={{ minHeight: paneMinHeight }}>
                {!selected ? (
                  <EmptyState message="Select a database row to inspect details." />
                ) : (
                  <Stack gap="sm">
                    <Group justify="space-between" align="flex-start">
                      <Stack gap={2}>
                        <Text fw={700}>{selected.slug}</Text>
                        <Text size="sm" c="dimmed">
                          {selected.instanceId}
                        </Text>
                      </Stack>
                      <Badge color={statusColor(selected.status)} variant="light">
                        {selected.status}
                      </Badge>
                    </Group>

                    <SimpleGrid cols={2} spacing="sm">
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">
                          Database
                        </Text>
                        <Text fw={700} size="sm">
                          {selected.databaseName}
                        </Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">
                          User
                        </Text>
                        <Text fw={700} size="sm">
                          {selected.databaseUser}
                        </Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">
                          Size
                        </Text>
                        <Text fw={700} size="sm">
                          {formatBytes(selected.sizeBytes)}
                        </Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">
                          Connections
                        </Text>
                        <Text fw={700} size="sm">
                          {selected.numBackends ?? '-'}
                        </Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">
                          Cache hit
                        </Text>
                        <Text fw={700} size="sm">
                          {selected.cacheHitRatio == null ? '-' : `${(selected.cacheHitRatio * 100).toFixed(2)}%`}
                        </Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">
                          Last checked
                        </Text>
                        <Text fw={700} size="sm">
                          {selected.lastCheckedAt ? new Date(selected.lastCheckedAt).toLocaleString() : '-'}
                        </Text>
                      </Card>
                    </SimpleGrid>

                    <Card withBorder padding="sm">
                      <Stack gap={6}>
                        <Text fw={600}>Transaction counters</Text>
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
                          <Text size="sm">Blocks read / hit</Text>
                          <Text size="sm" fw={600}>
                            {(selected.blksRead ?? '-') + ' / ' + (selected.blksHit ?? '-')}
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
                        <Text fw={600}>Error state</Text>
                        <Text size="sm" c={selected.lastError ? 'red' : 'dimmed'}>
                          {selected.lastError || 'No active database errors.'}
                        </Text>
                        <Text size="xs" c="dimmed">
                          Stats reset:{' '}
                          {selected.statsReset ? new Date(selected.statsReset).toLocaleString() : 'unknown'}
                        </Text>
                      </Stack>
                    </Card>

                    <Group wrap="wrap">
                      <Button size="xs" variant="light" onClick={() => selectByOffset(-1)}>
                        Prev
                      </Button>
                      <Button size="xs" variant="light" onClick={() => selectByOffset(1)}>
                        Next
                      </Button>
                      <Button size="xs" variant="light" component={Link} to={`/instances/${selected.instanceId}`}>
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
                        Refresh stats
                      </Button>
                    </Group>
                  </Stack>
                )}
              </Card>
            </Grid.Col>
          </Grid>
        </Card>
      )}
    </Stack>
  )
}
