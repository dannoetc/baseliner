import { Alert } from '@mantine/core'
import TenantEnrollTokensPanel from '../../components/admin/TenantEnrollTokensPanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsEnrollmentPage() {
  const { selectedTenantId } = useOpsContext()

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to manage enrollment.</Alert>
  }

  return <TenantEnrollTokensPanel tenantId={selectedTenantId} />
}
