import { Alert, Badge, Button, Card, Group, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { Link } from 'react-router-dom'
import { useOpsContext } from '../../features/ops/context'

export default function OpsOverviewPage() {
  const { isSuperadmin, selectedTenantId, tenantsQ, tenantOptions } = useOpsContext()
  const currentTenant = tenantOptions.find((option) => option.value === selectedTenantId)?.label
  const hasTenantContext = Boolean(selectedTenantId)

  return (
    <Stack gap="md">
      {tenantsQ.isError ? (
        <Alert color="red" title="Failed to load tenants">
          Tenant list could not be loaded.
        </Alert>
      ) : null}

      <Paper
        withBorder
        p="lg"
        style={{
          borderColor: 'rgba(81, 87, 81, 0.12)',
          background:
            'linear-gradient(135deg, rgba(244,245,240,0.98) 0%, rgba(255,255,255,0.98) 60%, rgba(248,247,244,0.96) 100%)',
          boxShadow: '0 14px 30px rgba(53, 58, 54, 0.06)',
        }}
      >
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="lg">
          <Stack gap={6} maw={620}>
            <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.14em' }}>
              Ops control plane
            </Text>
            <Title order={2}>Run the tenant, not just the page.</Title>
            <Text c="dimmed">
              Ops now separates live intervention from workflow configuration so operators can
              tell the difference between acting on an instance and defining how the fleet should
              behave over time.
            </Text>
          </Stack>
          <Group gap="sm">
            <Button component={Link} to="/ops/operations" color="olive">
              Open Operations
            </Button>
            <Button component={Link} to="/ops/workflows" variant="light" color="gray">
              Open Workflows
            </Button>
          </Group>
        </Group>
      </Paper>

      <SimpleGrid cols={{ base: 1, md: 3 }}>
        <Card withBorder>
          <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Tenant context</Text>
          <Title order={3} mt={4}>{currentTenant ?? 'None selected'}</Title>
          <Text size="sm" c="dimmed" mt={6}>Current context for tenant-scoped operations and actions.</Text>
        </Card>
        <Card withBorder>
          <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Role</Text>
          <Title order={3} mt={4}>{isSuperadmin ? 'Superadmin' : 'Tenant Admin'}</Title>
          <Text size="sm" c="dimmed" mt={6}>Permissions determine available operations sections.</Text>
        </Card>
        <Card withBorder>
          <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Tenants loaded</Text>
          <Title order={3} mt={4}>{isSuperadmin ? (tenantsQ.data?.length ?? 0) : 1}</Title>
          <Text size="sm" c="dimmed" mt={6}>Visible tenants in current session scope.</Text>
        </Card>
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Text fw={700} mb="xs">Core operator lanes</Text>
          <Stack gap="sm">
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Operations</Text>
                <Text size="sm" c="dimmed">Live windows, update actions, prune, and fleet intervention.</Text>
              </Stack>
              <Button component={Link} to="/ops/operations" variant="light">Open</Button>
            </Group>
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Workflows</Text>
                <Text size="sm" c="dimmed">Schedules, update policy, and recurring automation defaults.</Text>
              </Stack>
              <Button component={Link} to="/ops/workflows" variant="light">Open</Button>
            </Group>
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Connect integrations</Text>
                <Text size="sm" c="dimmed">Configure M365/PSA/RMM and run an initial sync.</Text>
              </Stack>
              <Button component={Link} to="/ops/integrations" variant="light">Open</Button>
            </Group>
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Review audit trail</Text>
                <Text size="sm" c="dimmed">Inspect high-risk admin actions and auth changes.</Text>
              </Stack>
              <Button component={Link} to="/ops/audit" variant="light">Open</Button>
            </Group>
          </Stack>
        </Card>

        <Card withBorder>
          <Text fw={700} mb="xs">Readiness</Text>
          <Stack gap="sm">
            <Group justify="space-between">
              <Text size="sm">Tenant context selected</Text>
              <Badge color={hasTenantContext ? 'green' : 'yellow'} variant="light">
                {hasTenantContext ? 'Ready' : 'Required'}
              </Badge>
            </Group>
            <Group justify="space-between">
              <Text size="sm">Role scope</Text>
              <Badge color={isSuperadmin ? 'olive' : 'gray'} variant="light">
                {isSuperadmin ? 'Superadmin' : 'Tenant admin'}
              </Badge>
            </Group>
            <Group justify="space-between">
              <Text size="sm">Visible tenants</Text>
              <Badge color="blue" variant="light">{isSuperadmin ? (tenantsQ.data?.length ?? 0) : 1}</Badge>
            </Group>
            {isSuperadmin ? (
              <Group justify="space-between">
                <Text size="sm">Tenant lifecycle controls</Text>
                <Button component={Link} to="/ops/tenants" variant="subtle" size="xs">
                  Open tenants
                </Button>
              </Group>
            ) : null}
          </Stack>
        </Card>
      </SimpleGrid>

      <Card withBorder>
        <Group justify="space-between">
          <Stack gap={2}>
            <Text fw={700}>What changed in this refactor</Text>
            <Text size="sm" c="dimmed">
              Ops is now task-first: shell navigation gets you into the control plane, then the Ops rail separates immediate intervention from long-lived workflow configuration.
            </Text>
          </Stack>
          <Button component={Link} to="/ops/operations" variant="filled" color="olive">
            Review live operations
          </Button>
        </Group>
      </Card>
    </Stack>
  )
}
