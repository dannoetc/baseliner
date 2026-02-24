import { useMemo, useState } from 'react'
import { Alert, Button, Card, Group, Modal, Stack, Text } from '@mantine/core'
import TenantKeysPanel from '../../components/admin/TenantKeysPanel'
import TenantManageModal from '../../components/admin/TenantManageModal'
import { useOpsContext } from '../../features/ops/context'

export default function OpsAccessPage() {
  const { selectedTenantId, tenantOptions, isSuperadmin, tenantsQ } = useOpsContext()
  const [manageOpen, setManageOpen] = useState(false)

  const selectedTenant = useMemo(() => {
    if (!selectedTenantId) return null
    return (tenantsQ.data ?? []).find((tenant) => tenant.id === selectedTenantId) ?? null
  }, [selectedTenantId, tenantsQ.data])

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to manage access.</Alert>
  }

  return (
    <Stack gap="md">
      <Card withBorder>
        <Group justify="space-between">
          <Stack gap={0}>
            <Text fw={700}>Tenant identity and membership</Text>
            <Text size="sm" c="dimmed">
              Manage tenant members and tenant-scoped OIDC settings for {tenantOptions.find((t) => t.value === selectedTenantId)?.label ?? selectedTenantId}.
            </Text>
          </Stack>
          <Button variant="light" onClick={() => setManageOpen(true)}>
            Open membership + tenant OIDC
          </Button>
        </Group>
      </Card>

      <TenantKeysPanel tenantId={selectedTenantId} />

      <Modal opened={manageOpen} onClose={() => setManageOpen(false)} size="xl" title="Tenant membership and OIDC" centered>
        <TenantManageModal tenantId={selectedTenantId} tenant={isSuperadmin ? selectedTenant : null} />
      </Modal>
    </Stack>
  )
}
