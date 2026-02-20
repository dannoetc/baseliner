import {
  Anchor,
  Badge,
  Button,
  Card,
  Group,
  Menu,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Timeline,
} from '@mantine/core'
import { IconDotsVertical, IconExternalLink, IconRefresh } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChannelBadge, HealthBadge, SyncBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

function timeAgo(iso: string) {
  const diff = Date.now() - new Date(iso).getTime()
  const minutes = Math.floor(diff / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  return `${days}d ago`
}

type FilterKey = 'all' | 'offline' | 'failed' | 'outdated' | 'frozen'

export default function DashboardPage() {
  const [filter, setFilter] = useState<FilterKey>('all')

  const metricsQuery = useQuery({
    queryKey: ['control', 'dashboard', 'metrics'],
    queryFn: controlApi.getDashboardMetrics,
  })
  const alertsQuery = useQuery({
    queryKey: ['control', 'dashboard', 'alerts'],
    queryFn: controlApi.getDashboardAlerts,
  })
  const databaseOverviewQuery = useQuery({
    queryKey: ['control', 'dashboard', 'database-overview'],
    queryFn: () => controlApi.getDashboardDatabase(true),
  })
  const databaseInstancesQuery = useQuery({
    queryKey: ['control', 'dashboard', 'database-instances'],
    queryFn: () => controlApi.getDatabaseInstances(false),
  })
  const activityQuery = useQuery({
    queryKey: ['control', 'dashboard', 'activity'],
    queryFn: controlApi.getDashboardActivity,
  })
  const instancesQuery = useQuery({
    queryKey: ['control', 'dashboard', 'instances'],
    queryFn: () => controlApi.getInstances({ page: 1, pageSize: 8 }),
  })
  const revisionsQuery = useQuery({
    queryKey: ['control', 'dashboard', 'revisions'],
    queryFn: () => controlApi.getRevisions('stable'),
  })

  const metrics = metricsQuery.data ?? {
    totalInstances: 0,
    healthyInstances: 0,
    offlineInstances: 0,
    outOfDateFeed: 0,
    syncFailures24h: 0,
  }
  const alerts = alertsQuery.data ?? []
  const databaseOverview = databaseOverviewQuery.data ?? {
    totalDatabases: 0,
    healthyDatabases: 0,
    degradedDatabases: 0,
    offlineDatabases: 0,
    unknownDatabases: 0,
    totalSizeBytes: 0,
    checkedAt: new Date().toISOString(),
  }
  const databaseInstances = databaseInstancesQuery.data ?? []
  const activity = activityQuery.data ?? []
  const instances = instancesQuery.data?.items ?? []
  const latestStable = revisionsQuery.data?.[0]?.revision ?? 'unknown'

  const handleRefresh = async () => {
    await Promise.all([
      metricsQuery.refetch(),
      alertsQuery.refetch(),
      databaseOverviewQuery.refetch(),
      databaseInstancesQuery.refetch(),
      activityQuery.refetch(),
      instancesQuery.refetch(),
      revisionsQuery.refetch(),
    ])
  }

  const filteredInstances = useMemo(() => {
    switch (filter) {
      case 'offline':
        return instances.filter((instance) => instance.health === 'offline')
      case 'failed':
        return instances.filter((instance) => instance.syncStatus === 'failed')
      case 'frozen':
        return instances.filter((instance) => instance.frozen)
      case 'outdated':
        return instances.filter((instance) => instance.lastRevision !== latestStable)
      default:
        return instances
    }
  }, [filter, instances, latestStable])

  const adoption = useMemo(
    () => ({
      upToDate: instances.filter((instance) => instance.lastRevision === latestStable).length,
      outOfDate: instances.filter((instance) => instance.lastRevision !== latestStable).length,
      failed: instances.filter((instance) => instance.syncStatus === 'failed').length,
    }),
    [instances, latestStable]
  )

  if (
    metricsQuery.isLoading ||
    alertsQuery.isLoading ||
    databaseOverviewQuery.isLoading ||
    databaseInstancesQuery.isLoading ||
    activityQuery.isLoading ||
    instancesQuery.isLoading ||
    revisionsQuery.isLoading
  ) {
    return <LoadingState message="Loading operations overview..." />
  }

  if (
    metricsQuery.isError ||
    alertsQuery.isError ||
    databaseOverviewQuery.isError ||
    databaseInstancesQuery.isError ||
    activityQuery.isError ||
    instancesQuery.isError ||
    revisionsQuery.isError
  ) {
    return <ErrorState message="Unable to load operations overview." />
  }

  if (
    !metricsQuery.data ||
    !alertsQuery.data ||
    !databaseOverviewQuery.data ||
    !databaseInstancesQuery.data ||
    !activityQuery.data ||
    !instancesQuery.data ||
    !revisionsQuery.data
  ) {
    return <ErrorState message="Unable to load operations overview." />
  }

  return (
    <Stack gap="md">
      <PageHeader
        title="Operations overview"
        description="Fleet health and feed adoption in one view."
        rightSection={
          <Button variant="light" leftSection={<IconRefresh size={15} />} onClick={() => void handleRefresh()}>
            Refresh
          </Button>
        }
      />

      <SummaryChips
        items={[
          { label: 'Instances', value: metrics.totalInstances },
          { label: 'Healthy', value: metrics.healthyInstances },
          { label: 'Offline', value: metrics.offlineInstances },
          { label: 'Out-of-date', value: metrics.outOfDateFeed },
          { label: 'Sync failed (24h)', value: metrics.syncFailures24h },
          { label: 'DB Healthy', value: databaseOverview.healthyDatabases },
        ]}
      />

      <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
        <Card padding="md" style={{ gridColumn: 'span 2' }}>
          <Stack gap="sm">
            <Group justify="space-between">
              <Text fw={600}>Fleet health</Text>
              <SegmentedControl
                size="xs"
                value={filter}
                onChange={(value) => setFilter(value as FilterKey)}
                data={[
                  { label: 'All', value: 'all' },
                  { label: 'Offline', value: 'offline' },
                  { label: 'Sync Failed', value: 'failed' },
                  { label: 'Out-of-date', value: 'outdated' },
                  { label: 'Frozen', value: 'frozen' },
                ]}
              />
            </Group>

            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Instance</Table.Th>
                  <Table.Th>Health</Table.Th>
                  <Table.Th>Heartbeat</Table.Th>
                  <Table.Th>Channel</Table.Th>
                  <Table.Th>Revision</Table.Th>
                  <Table.Th>Sync</Table.Th>
                  <Table.Th>Actions</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {filteredInstances.map((instance) => (
                  <Table.Tr key={instance.id}>
                    <Table.Td>
                      <Stack gap={0}>
                        <Anchor component={Link} to={`/instances/${instance.id}`} size="sm" fw={600}>
                          {instance.slug}
                        </Anchor>
                        <Text size="xs" c="dimmed">
                          {instance.customer}
                        </Text>
                      </Stack>
                    </Table.Td>
                    <Table.Td>
                      <HealthBadge status={instance.health} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{timeAgo(instance.lastHeartbeat)}</Text>
                    </Table.Td>
                    <Table.Td>
                      <ChannelBadge channel={instance.channel} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{instance.lastRevision}</Text>
                    </Table.Td>
                    <Table.Td>
                      <SyncBadge status={instance.syncStatus} />
                    </Table.Td>
                    <Table.Td>
                      <Menu position="bottom-end" withArrow>
                        <Menu.Target>
                          <Button variant="subtle" size="xs">
                            <IconDotsVertical size={16} />
                          </Button>
                        </Menu.Target>
                        <Menu.Dropdown>
                          <Menu.Item
                            leftSection={<IconExternalLink size={16} />}
                            component="a"
                            href={instance.tenantUrl}
                            target="_blank"
                          >
                            Open tenant UI
                          </Menu.Item>
                          <Menu.Item leftSection={<IconRefresh size={16} />}>
                            Trigger sync
                          </Menu.Item>
                        </Menu.Dropdown>
                      </Menu>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          </Stack>
        </Card>

        <Stack gap="md">
          <Card padding="md">
            <Stack gap="sm">
              <Group justify="space-between">
                <Text fw={600}>Feed adoption</Text>
                <Badge variant="light" color="blue">
                  {latestStable}
                </Badge>
              </Group>
              <Stack gap={4}>
                <Text size="sm">Up-to-date: {adoption.upToDate}</Text>
                <Text size="sm">Out-of-date: {adoption.outOfDate}</Text>
                <Text size="sm">Sync failed: {adoption.failed}</Text>
              </Stack>
              <Button
                component={Link}
                to="/instances?syncStatus=pending"
                variant="light"
                size="xs"
              >
                View Instances (Out-of-date)
              </Button>
            </Stack>
          </Card>

          <Card padding="md">
            <Stack gap="sm">
              <Group justify="space-between">
                <Text fw={600}>Databases</Text>
                <Badge variant="light" color="gray">
                  {new Date(databaseOverview.checkedAt).toLocaleTimeString()}
                </Badge>
              </Group>
              <Stack gap={4}>
                <Text size="sm">Total: {databaseOverview.totalDatabases}</Text>
                <Text size="sm">Healthy: {databaseOverview.healthyDatabases}</Text>
                <Text size="sm">Degraded: {databaseOverview.degradedDatabases}</Text>
                <Text size="sm">Offline: {databaseOverview.offlineDatabases}</Text>
              </Stack>
              <Text size="xs" c="dimmed">
                {(databaseOverview.totalSizeBytes / (1024 ** 3)).toFixed(2)} GiB total
              </Text>
              {databaseInstances.slice(0, 3).map((item) => (
                <Group key={item.instanceId} justify="space-between" align="flex-start">
                  <Stack gap={0}>
                    <Text size="sm" fw={600}>
                      {item.slug}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {item.databaseName}
                    </Text>
                  </Stack>
                  <Badge
                    color={
                      item.status === 'healthy'
                        ? 'green'
                        : item.status === 'degraded'
                          ? 'yellow'
                          : item.status === 'offline'
                            ? 'red'
                            : 'gray'
                    }
                    variant="light"
                  >
                    {item.status}
                  </Badge>
                </Group>
              ))}
            </Stack>
          </Card>

          <Card padding="md">
            <Text fw={600} mb="sm">
              Alerts
            </Text>
            {alerts.length === 0 ? (
              <Text size="sm" c="dimmed">
                No active alerts.
              </Text>
            ) : (
              <Stack gap="xs">
                {alerts.map((alert) => (
                  <Card key={alert.id} padding="sm">
                    <Group justify="space-between" align="flex-start">
                      <Text size="sm">{alert.message}</Text>
                      {alert.instanceId && (
                        <Anchor component={Link} to={`/instances/${alert.instanceId}`} size="xs">
                          View
                        </Anchor>
                      )}
                    </Group>
                  </Card>
                ))}
              </Stack>
            )}
          </Card>

          <Card padding="md">
            <Text fw={600} mb="sm">
              Recent activity
            </Text>
            <Timeline bulletSize={18} lineWidth={2}>
              {activity.map((item) => (
                <Timeline.Item
                  key={item.id}
                  title={item.message}
                  bullet={item.channel ? <ChannelBadge channel={item.channel} /> : undefined}
                >
                  <Group gap="xs">
                    <Text size="xs" c="dimmed">
                      {new Date(item.timestamp).toLocaleString()}
                    </Text>
                    {item.instanceId && (
                      <Anchor component={Link} to={`/instances/${item.instanceId}`} size="xs">
                        Instance detail
                      </Anchor>
                    )}
                    {item.revision && item.channel && (
                      <Anchor
                        component={Link}
                        to={`/feed/revisions/${item.channel}/${item.revision}`}
                        size="xs"
                      >
                        Revision detail
                      </Anchor>
                    )}
                  </Group>
                </Timeline.Item>
              ))}
            </Timeline>
          </Card>
        </Stack>
      </SimpleGrid>
    </Stack>
  )
}
