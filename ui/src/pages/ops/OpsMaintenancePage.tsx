import { Alert } from '@mantine/core'
import MaintenancePanel from '../../components/admin/MaintenancePanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsMaintenancePage() {
  const { selectedTenantId } = useOpsContext()

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to run maintenance tasks.</Alert>
  }

  return <MaintenancePanel tenantId={selectedTenantId} />
}
