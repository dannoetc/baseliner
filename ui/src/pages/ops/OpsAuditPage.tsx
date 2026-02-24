import { Alert, Card, Stack, Tabs } from '@mantine/core'
import TenantAuditPanel from '../../components/admin/TenantAuditPanel'
import AuditSearchPanel from '../../components/admin/AuditSearchPanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsAuditPage() {
  const { selectedTenantId, tenantOptions } = useOpsContext()

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to inspect audit trails.</Alert>
  }

  return (
    <Card withBorder>
      <Tabs defaultValue="tenant" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="tenant">Tenant audit</Tabs.Tab>
          <Tabs.Tab value="search">Cross-tenant search</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="tenant" pt="md">
          <TenantAuditPanel tenantId={selectedTenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="search" pt="md">
          <Stack>
            <AuditSearchPanel tenantOptions={tenantOptions} defaultTenantId={selectedTenantId} />
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Card>
  )
}
