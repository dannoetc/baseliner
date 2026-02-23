import { Badge, Button, Code, Group, Select, Stack, Text, Title } from "@mantine/core";

/**
 * README: Renders the admin dashboard header and tenant context controls.
 * Dependencies: whoami payload, tenant select options/value, tenant loading state, and callbacks for tenant selection + refresh.
 */
export default function AdminHeader({
  adminKeyId,
  adminScope,
  tenantOptions,
  selectedTenantId,
  tenantsLoading,
  tenantsError,
  onSelectTenant,
  onRefreshTenants,
}: {
  adminKeyId?: string;
  adminScope: "superadmin" | "tenant_admin";
  tenantOptions: { value: string; label: string }[];
  selectedTenantId: string | null;
  tenantsLoading: boolean;
  tenantsError: boolean;
  onSelectTenant: (tenantId: string | null) => void;
  onRefreshTenants: () => void;
}) {
  const isSuperadmin = adminScope === "superadmin";
  return (
    <Group justify="space-between" align="flex-start" wrap="wrap">
      <Stack gap={2}>
        <Title order={2}>{isSuperadmin ? "Superadmin Console" : "Tenant Admin Console"}</Title>
        <Text c="dimmed">
          Admin key <Code>{adminKeyId ?? "unknown"}</Code> • scope{" "}
          <Badge variant="light">{adminScope}</Badge>
        </Text>
      </Stack>

      <Group align="flex-end" wrap="wrap">
        <Select
          label="Active tenant context"
          placeholder={tenantsLoading ? "Loading tenants…" : "Tenant context"}
          data={tenantOptions}
          value={selectedTenantId}
          onChange={onSelectTenant}
          searchable
          w={420}
          disabled={tenantsLoading || tenantsError || !isSuperadmin}
        />
        <Button variant="light" onClick={onRefreshTenants} disabled={!isSuperadmin}>
          Refresh tenants
        </Button>
      </Group>
    </Group>
  );
}
