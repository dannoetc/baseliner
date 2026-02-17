import { Badge, Button, Code, Group, Select, Stack, Text, Title } from "@mantine/core";

/**
 * README: Renders the admin dashboard header and tenant context controls.
 * Dependencies: whoami payload, tenant select options/value, tenant loading state, and callbacks for tenant selection + refresh.
 */
export default function AdminHeader({
  adminKeyId,
  tenantOptions,
  selectedTenantId,
  tenantsLoading,
  tenantsError,
  onSelectTenant,
  onRefreshTenants,
}: {
  adminKeyId?: string;
  tenantOptions: { value: string; label: string }[];
  selectedTenantId: string | null;
  tenantsLoading: boolean;
  tenantsError: boolean;
  onSelectTenant: (tenantId: string | null) => void;
  onRefreshTenants: () => void;
}) {
  return (
    <Group justify="space-between" align="flex-start" wrap="wrap">
      <Stack gap={2}>
        <Title order={2}>Superadmin Console</Title>
        <Text c="dimmed">
          Admin key <Code>{adminKeyId ?? "unknown"}</Code> • scope <Badge variant="light">superadmin</Badge>
        </Text>
      </Stack>

      <Group align="flex-end" wrap="wrap">
        <Select
          label="Active tenant context"
          placeholder={tenantsLoading ? "Loading tenants…" : "Select a tenant"}
          data={tenantOptions}
          value={selectedTenantId}
          onChange={onSelectTenant}
          searchable
          w={420}
          disabled={tenantsLoading || tenantsError}
        />
        <Button variant="light" onClick={onRefreshTenants}>
          Refresh tenants
        </Button>
      </Group>
    </Group>
  );
}
