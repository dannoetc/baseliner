import { Alert } from '@mantine/core'
import OperationsPanel from '../../components/admin/OperationsPanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsOperationsPage() {
  const { selectedTenantId } = useOpsContext()

  if (!selectedTenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant context to run operational actions.
      </Alert>
    )
  }

  return <OperationsPanel tenantId={selectedTenantId} />
}
