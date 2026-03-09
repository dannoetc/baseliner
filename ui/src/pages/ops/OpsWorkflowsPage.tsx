import { Alert } from '@mantine/core'
import WorkflowsPanel from '../../components/admin/WorkflowsPanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsWorkflowsPage() {
  const { selectedTenantId } = useOpsContext()

  if (!selectedTenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant context to edit workflow configuration.
      </Alert>
    )
  }

  return <WorkflowsPanel tenantId={selectedTenantId} />
}
