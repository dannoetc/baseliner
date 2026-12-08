import { Badge, Card, Code, Group, Select, Stack, Text, Title } from '@mantine/core'
import { useLocation } from 'react-router-dom'
import { useOpsContext } from '../../features/ops/context'
import workspace from '../../styles/workspaceChrome.module.css'

const TITLES: Record<string, { title: string; description: string }> = {
  '/ops': { title: 'Ops Control Plane', description: 'Cross-tenant operations, workflow configuration, and control-plane administration.' },
  '/ops/tenants': { title: 'Tenants', description: 'Tenant lifecycle and context management.' },
  '/ops/integrations': { title: 'Integrations', description: 'Provider configuration, sync telemetry, and findings.' },
  '/ops/access': { title: 'Access', description: 'Keys, tenant membership, and tenant-level identity controls.' },
  '/ops/enrollment': { title: 'Enrollment', description: 'Enroll token issuance and lifecycle controls.' },
  '/ops/audit': { title: 'Audit', description: 'Tenant audit stream and cross-tenant search.' },
  '/ops/operations': { title: 'Operations', description: 'Immediate intervention, application triage, raw update evidence, and operational maintenance.' },
  '/ops/workflows': { title: 'Workflows', description: 'Recurring automation, update approvals, schedules, and long-lived configuration.' },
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
  const adminIdentity =
    whoamiQ.data?.oidc_admin?.email ||
    whoamiQ.data?.oidc_admin?.user_id ||
    whoamiQ.data?.admin_key?.id ||
    'unknown'
  const shortIdentity =
    adminIdentity.length > 18 ? `${adminIdentity.slice(0, 8)}…${adminIdentity.slice(-6)}` : adminIdentity

  return (
    <Card className={workspace.heroCard} padding="lg">
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={1} className={workspace.pageTitle}>{meta.title}</Title>
          <Text c="dimmed">{meta.description}</Text>
          <Group gap="xs">
            <Badge variant="light" color={isSuperadmin ? 'olive' : 'gray'}>
              {isSuperadmin ? 'superadmin' : 'tenant_admin'}
            </Badge>
            <Text c="dimmed" size="sm">
              session <Code>{shortIdentity}</Code>
            </Text>
          </Group>
        </Stack>

        <Select
          label="Active tenant context"
          placeholder={tenantsQ.isLoading ? 'Loading tenants…' : 'Tenant context'}
          data={tenantOptions}
          value={selectedTenantId}
          onChange={setSelectedTenantId}
          searchable
          w={{ base: '100%', sm: 360 }}
          disabled={tenantsQ.isLoading || tenantsQ.isError || !isSuperadmin}
        />
      </Group>
    </Card>
  )
}
