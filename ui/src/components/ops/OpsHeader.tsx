import { Badge, Box, Code, Group, Select, Stack, Text, Title } from '@mantine/core'
import { useLocation } from 'react-router-dom'
import { useOpsContext } from '../../features/ops/context'

const TITLES: Record<string, { title: string; description: string }> = {
  '/ops': { title: 'Operations', description: 'Administrative operations across tenant instances.' },
  '/ops/tenants': { title: 'Tenants', description: 'Tenant lifecycle and context management.' },
  '/ops/integrations': { title: 'Integrations', description: 'Provider configuration, sync telemetry, and findings.' },
  '/ops/access': { title: 'Access', description: 'Keys, tenant membership, and tenant-level identity controls.' },
  '/ops/enrollment': { title: 'Enrollment', description: 'Enroll token issuance and lifecycle controls.' },
  '/ops/audit': { title: 'Audit', description: 'Tenant audit stream and cross-tenant search.' },
  '/ops/maintenance': { title: 'Maintenance', description: 'Cleanup, pruning, and operational maintenance actions.' },
  '/ops/settings': { title: 'Global Settings', description: 'Global identity and admin control-plane settings.' },
}

export default function OpsHeader() {
  const location = useLocation()
  const {
    isSuperadmin,
    selectedTenantId,
    setSelectedTenantId,
    tenantOptions,
    whoamiQ,
    tenantsQ,
  } = useOpsContext()

  const meta = TITLES[location.pathname] ?? TITLES['/ops']

  return (
    <Box>
      <Group justify="space-between" align="flex-start" wrap="wrap" mb="sm">
        <Stack gap={2}>
          <Title order={2}>{meta.title}</Title>
          <Text c="dimmed">{meta.description}</Text>
          <Text c="dimmed" size="sm">
            Admin key <Code>{whoamiQ.data?.admin_key?.id ?? whoamiQ.data?.oidc_admin?.user_id ?? 'unknown'}</Code> • scope{' '}
            <Badge variant="light">{isSuperadmin ? 'superadmin' : 'tenant_admin'}</Badge>
          </Text>
        </Stack>

        <Select
          label="Active tenant context"
          placeholder={tenantsQ.isLoading ? 'Loading tenants…' : 'Tenant context'}
          data={tenantOptions}
          value={selectedTenantId}
          onChange={setSelectedTenantId}
          searchable
          w={420}
          disabled={tenantsQ.isLoading || tenantsQ.isError || !isSuperadmin}
        />
      </Group>
    </Box>
  )
}
