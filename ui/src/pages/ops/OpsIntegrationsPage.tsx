import { Alert, Badge, Card, Group, SimpleGrid, Stack, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import TenantIntegrationsPanel from '../../components/admin/TenantIntegrationsPanel'
import { useOpsContext } from '../../features/ops/context'
import * as adminApi from '../../lib/adminApi'

export default function OpsIntegrationsPage() {
  const { selectedTenantId } = useOpsContext()

  const connectionsQ = useQuery({
    queryKey: ['admin', 'ops', 'integrations', 'connections', selectedTenantId],
    queryFn: () => adminApi.listIntegrationConnections(selectedTenantId!),
    enabled: !!selectedTenantId,
    staleTime: 15_000,
  })
  const runsQ = useQuery({
    queryKey: ['admin', 'ops', 'integrations', 'runs', selectedTenantId],
    queryFn: () => adminApi.listIntegrationSyncRuns(selectedTenantId!, { limit: 20, offset: 0 }),
    enabled: !!selectedTenantId,
    staleTime: 15_000,
  })
  const findingsQ = useQuery({
    queryKey: ['admin', 'ops', 'integrations', 'findings', selectedTenantId],
    queryFn: () => adminApi.listIntegrationFindings(selectedTenantId!, { limit: 50, offset: 0 }),
    enabled: !!selectedTenantId,
    staleTime: 20_000,
  })
  const workerQ = useQuery({
    queryKey: ['admin', 'ops', 'integrations', 'worker-status', selectedTenantId],
    queryFn: () => adminApi.getIntegrationWorkerStatus(selectedTenantId!),
    enabled: !!selectedTenantId,
    staleTime: 10_000,
  })

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to manage integrations.</Alert>
  }

  const connections = connectionsQ.data ?? []
  const connected = connections.filter((item) => item.status === 'connected').length
  const enabled = connections.filter((item) => item.enabled).length
  const lastRun = runsQ.data?.items?.[0] ?? null
  const findings = findingsQ.data?.items ?? []
  const openFindings = findings.filter((item) => item.status !== 'resolved').length

  return (
    <SimpleGrid cols={{ base: 1, lg: 12 }} spacing="md">
      <Stack gap="md" style={{ gridColumn: 'span 8' }}>
        <Card withBorder>
          <Stack gap={4}>
            <Text fw={700}>Provider configuration workspace</Text>
            <Text size="sm" c="dimmed">
              Configure credentials, validate access, and trigger sync runs from the panel below.
            </Text>
          </Stack>
        </Card>
        <TenantIntegrationsPanel tenantId={selectedTenantId} />
      </Stack>

      <Stack gap="md" style={{ gridColumn: 'span 4' }}>
        <Card withBorder>
          <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Connection health</Text>
          <Group justify="space-between" mt="xs">
            <Text>Connected</Text>
            <Badge color="green" variant="light">{connected}/{connections.length || 0}</Badge>
          </Group>
          <Group justify="space-between" mt={6}>
            <Text>Enabled</Text>
            <Badge color="olive" variant="light">{enabled}</Badge>
          </Group>
          <Group justify="space-between" mt={6}>
            <Text>Open findings</Text>
            <Badge color={openFindings > 0 ? 'yellow' : 'green'} variant="light">{openFindings}</Badge>
          </Group>
        </Card>

        <Card withBorder>
          <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Last sync run</Text>
          {lastRun ? (
            <Stack gap={6} mt="xs">
              <Group justify="space-between">
                <Text size="sm">Status</Text>
                <Badge color={lastRun.status === 'completed' ? 'green' : lastRun.status === 'failed' ? 'red' : 'yellow'} variant="light">
                  {lastRun.status}
                </Badge>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Provider</Text>
                <Text size="sm" fw={600}>{lastRun.provider}</Text>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Started</Text>
                <Text size="sm">{new Date(lastRun.created_at).toLocaleString()}</Text>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Trigger</Text>
                <Text size="sm">{lastRun.trigger}</Text>
              </Group>
            </Stack>
          ) : (
            <Text size="sm" c="dimmed" mt="xs">No sync runs recorded yet.</Text>
          )}
        </Card>

        <Card withBorder>
          <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Worker queue</Text>
          <Stack gap={6} mt="xs">
            <Group justify="space-between">
              <Text size="sm">Pending</Text>
              <Badge variant="light">{workerQ.data?.pending ?? 0}</Badge>
            </Group>
            <Group justify="space-between">
              <Text size="sm">Running</Text>
              <Badge variant="light">{workerQ.data?.running ?? 0}</Badge>
            </Group>
            <Group justify="space-between">
              <Text size="sm">Stale running</Text>
              <Badge color={(workerQ.data?.stale_running ?? 0) > 0 ? 'red' : 'green'} variant="light">
                {workerQ.data?.stale_running ?? 0}
              </Badge>
            </Group>
          </Stack>
        </Card>
      </Stack>
    </SimpleGrid>
  )
}
