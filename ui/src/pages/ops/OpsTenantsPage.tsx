import { useMemo, useState } from 'react'
import { Alert, Modal } from '@mantine/core'
import TenantsPanel from '../../components/admin/TenantsPanel'
import TenantManageModal from '../../components/admin/TenantManageModal'
import { useOpsContext } from '../../features/ops/context'

export default function OpsTenantsPage() {
  const { isSuperadmin, tenantsQ, setSelectedTenantId, refreshTenants } = useOpsContext()
  const [manageTenantId, setManageTenantId] = useState<string | null>(null)

  const managedTenant = useMemo(
    () => (tenantsQ.data ?? []).find((tenant) => tenant.id === manageTenantId) ?? null,
    [manageTenantId, tenantsQ.data]
  )

  if (!isSuperadmin) {
    return <Alert color="yellow" title="Unavailable">Tenant admins cannot manage tenant lifecycle.</Alert>
  }

  if (tenantsQ.isLoading) {
    return <Alert color="blue" title="Loading">Loading tenants…</Alert>
  }

  if (tenantsQ.isError) {
    return <Alert color="red" title="Failed to load tenants">Unable to load tenant list.</Alert>
  }

  return (
    <>
      <TenantsPanel
        tenants={tenantsQ.data ?? []}
        onManage={setManageTenantId}
        onSelect={(tenantId) => setSelectedTenantId(tenantId)}
        onTenantsChanged={refreshTenants}
      />
      <Modal opened={!!manageTenantId} onClose={() => setManageTenantId(null)} size="xl" title="Manage tenant" centered>
        {manageTenantId ? <TenantManageModal tenantId={manageTenantId} tenant={managedTenant} /> : null}
      </Modal>
    </>
  )
}
