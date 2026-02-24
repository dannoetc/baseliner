import { Alert } from '@mantine/core'
import TenantIntegrationsPanel from '../../components/admin/TenantIntegrationsPanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsIntegrationsPage() {
  const { selectedTenantId } = useOpsContext()

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to manage integrations.</Alert>
  }

  return <TenantIntegrationsPanel tenantId={selectedTenantId} />
}
