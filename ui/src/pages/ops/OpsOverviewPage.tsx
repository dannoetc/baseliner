import { Alert, Badge, Button, Card, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core'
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
          <Text fw={700} mb="xs">Primary workflows</Text>
          <Stack gap="sm">
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Connect integrations</Text>
                <Text size="sm" c="dimmed">Configure M365/PSA/RMM and run an initial sync.</Text>
              </Stack>
              <Button component={Link} to="/ops/integrations" variant="light">Open</Button>
            </Group>
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Manage access</Text>
                <Text size="sm" c="dimmed">Issue admin/service keys and update membership.</Text>
              </Stack>
              <Button component={Link} to="/ops/access" variant="light">Open</Button>
            </Group>
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Review audit trail</Text>
                <Text size="sm" c="dimmed">Inspect high-risk admin actions and auth changes.</Text>
              </Stack>
              <Button component={Link} to="/ops/audit" variant="light">Open</Button>
            </Group>
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600}>Policy orchestration</Text>
                <Text size="sm" c="dimmed">Open Policy Center for baseline packs, onboarding plans, and assignments.</Text>
              </Stack>
              <Button component={Link} to="/policies?tab=onboarding" variant="light">Open</Button>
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
              Ops is now task-first: start from workflow links above, then use section tabs for detailed execution.
            </Text>
          </Stack>
          <Button component={Link} to="/ops/integrations" variant="filled" color="olive">
            Continue setup
          </Button>
        </Group>
      </Card>
    </Stack>
  )
}
