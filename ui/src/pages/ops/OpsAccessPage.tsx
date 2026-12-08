import { useMemo, useState } from 'react'
import { Alert, Badge, Button, Card, Grid, Group, Modal, Stack, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import TenantKeysPanel from '../../components/admin/TenantKeysPanel'
import TenantManageModal from '../../components/admin/TenantManageModal'
import { useOpsContext } from '../../features/ops/context'
import * as adminApi from '../../lib/adminApi'

export default function OpsAccessPage() {
  const { selectedTenantId, tenantOptions, isSuperadmin, tenantsQ } = useOpsContext()
  const [manageOpen, setManageOpen] = useState(false)

  const selectedTenant = useMemo(() => {
    if (!selectedTenantId) return null
    return (tenantsQ.data ?? []).find((tenant) => tenant.id === selectedTenantId) ?? null
  }, [selectedTenantId, tenantsQ.data])
  const adminKeysQ = useQuery({
    queryKey: ['admin', 'ops', 'access', 'admin-keys', selectedTenantId],
    queryFn: () => adminApi.listAdminKeys(selectedTenantId!),
    enabled: !!selectedTenantId,
    staleTime: 10_000,
  })
  const serviceKeysQ = useQuery({
    queryKey: ['admin', 'ops', 'access', 'service-keys', selectedTenantId],
    queryFn: () => adminApi.listServiceKeys(selectedTenantId!),
    enabled: !!selectedTenantId,
    staleTime: 10_000,
  })
  const membersQ = useQuery({
    queryKey: ['admin', 'ops', 'access', 'members', selectedTenantId],
    queryFn: () => adminApi.listTenantMembers(selectedTenantId!),
    enabled: !!selectedTenantId,
    staleTime: 15_000,
  })
  const tenantOidcQ = useQuery({
    queryKey: ['admin', 'ops', 'access', 'tenant-oidc', selectedTenantId],
    queryFn: () => adminApi.getTenantOidcSettings(selectedTenantId!),
    enabled: !!selectedTenantId,
    staleTime: 15_000,
    retry: false,
  })

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to manage access.</Alert>
  }

  const adminKeys = adminKeysQ.data ?? []
  const serviceKeys = serviceKeysQ.data ?? []
  const tenantMembers = membersQ.data ?? []
  const activeAdminKeys = adminKeys.filter((key) => !key.revoked_at).length
  const activeServiceKeys = serviceKeys.filter((key) => !key.revoked_at).length
  const oidcEnabled = !!tenantOidcQ.data?.enabled

  return (
    <>
      <Grid gutter="md">
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <Stack gap="md">
          <Card withBorder>
            <Group justify="space-between">
              <Stack gap={0}>
                <Text fw={700}>Tenant identity and membership</Text>
                <Text size="sm" c="dimmed">
                  Manage keys first, then open membership + tenant OIDC for {tenantOptions.find((t) => t.value === selectedTenantId)?.label ?? selectedTenantId}.
                </Text>
              </Stack>
              <Button variant="light" onClick={() => setManageOpen(true)}>
                Open membership + tenant OIDC
              </Button>
            </Group>
          </Card>

          <TenantKeysPanel tenantId={selectedTenantId} />
          </Stack>
        </Grid.Col>

        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Stack gap="md">
          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Access posture</Text>
            <Group justify="space-between" mt="xs">
              <Text size="sm">Tenant members</Text>
              <Badge variant="light">{tenantMembers.length}</Badge>
            </Group>
            <Group justify="space-between" mt={6}>
              <Text size="sm">Active admin keys</Text>
              <Badge color={activeAdminKeys > 0 ? 'olive' : 'orange'} variant="light">{activeAdminKeys}</Badge>
            </Group>
            <Group justify="space-between" mt={6}>
              <Text size="sm">Active service keys</Text>
              <Badge color={activeServiceKeys > 0 ? 'olive' : 'orange'} variant="light">{activeServiceKeys}</Badge>
            </Group>
            <Group justify="space-between" mt={6}>
              <Text size="sm">Tenant OIDC</Text>
              <Badge color={oidcEnabled ? 'olive' : 'gray'} variant="light">{oidcEnabled ? 'enabled' : 'disabled'}</Badge>
            </Group>
          </Card>

          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Recommended flow</Text>
            <Stack gap={8} mt="xs">
              <Text size="sm">1. Issue scoped admin/service keys as needed.</Text>
              <Text size="sm">2. Verify tenant members and role mappings.</Text>
              <Text size="sm">3. Enable tenant OIDC after identity provider validation.</Text>
            </Stack>
          </Card>
          </Stack>
        </Grid.Col>
      </Grid>

      <Modal opened={manageOpen} onClose={() => setManageOpen(false)} size="xl" title="Tenant membership and OIDC" centered>
        <TenantManageModal tenantId={selectedTenantId} tenant={isSuperadmin ? selectedTenant : null} />
      </Modal>
    </>
  )
}
