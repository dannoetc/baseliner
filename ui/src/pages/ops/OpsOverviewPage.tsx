import { Alert, Button, Card, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { Link } from 'react-router-dom'
import { useOpsContext } from '../../features/ops/context'

export default function OpsOverviewPage() {
  const { isSuperadmin, selectedTenantId, tenantsQ } = useOpsContext()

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
          <Title order={3} mt={4}>{selectedTenantId ? selectedTenantId.slice(0, 8) : 'None selected'}</Title>
          <Text size="sm" c="dimmed" mt={6}>Current context used for tenant-scoped operations.</Text>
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

      <Card withBorder>
        <Text fw={700} mb="xs">Quick actions</Text>
        <Group>
          <Button component={Link} to="/ops/integrations" variant="light">Open Integrations</Button>
          <Button component={Link} to="/ops/access" variant="light">Open Access</Button>
          <Button component={Link} to="/ops/audit" variant="light">Open Audit</Button>
          {isSuperadmin ? (
            <Button component={Link} to="/ops/tenants" variant="light">Manage Tenants</Button>
          ) : null}
        </Group>
      </Card>
    </Stack>
  )
}
