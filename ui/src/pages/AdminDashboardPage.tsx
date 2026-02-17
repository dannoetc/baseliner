import { useEffect, useMemo, useState } from "react";
import { Alert, Box, Code, Group, Loader, Modal, Stack, Tabs, Text } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { loadSession, saveSession } from "../lib/auth";
import * as adminApi from "../lib/adminApi";
import AdminHeader from "../components/admin/AdminHeader";
import AuditSearchPanel from "../components/admin/AuditSearchPanel";
import GlobalOidcPanel from "../components/admin/GlobalOidcPanel";
import MaintenancePanel from "../components/admin/MaintenancePanel";
import TenantAuditPanel from "../components/admin/TenantAuditPanel";
import TenantEnrollTokensPanel from "../components/admin/TenantEnrollTokensPanel";
import TenantKeysPanel from "../components/admin/TenantKeysPanel";
import TenantManageModal from "../components/admin/TenantManageModal";
import TenantsPanel from "../components/admin/TenantsPanel";

export default function AdminDashboardPage() {
  const queryClient = useQueryClient();
  const session = loadSession();

  const whoamiQ = useQuery({
    queryKey: ["admin", "whoami"],
    queryFn: adminApi.adminWhoami,
    enabled: !!session?.adminKey,
    staleTime: 30_000,
  });

  const isSuperadmin = (whoamiQ.data?.admin_key?.scope ?? "") === "superadmin";

  const tenantsQ = useQuery({
    queryKey: ["admin", "tenants"],
    queryFn: adminApi.listTenants,
    enabled: !!session?.adminKey && isSuperadmin,
    staleTime: 15_000,
  });

  const [selectedTenantId, setSelectedTenantId] = useState<string | null>(session?.tenantId ?? null);
  const [manageTenantId, setManageTenantId] = useState<string | null>(null);

  const refreshTenants = () => queryClient.invalidateQueries({ queryKey: ["admin", "tenants"] });

  useEffect(() => {
    if (!session || !selectedTenantId || session.tenantId === selectedTenantId) return;
    saveSession({ ...session, tenantId: selectedTenantId });
  }, [selectedTenantId, session]);

  useEffect(() => {
    if (selectedTenantId) return;
    const first = tenantsQ.data?.[0]?.id;
    if (first) setSelectedTenantId(first);
  }, [tenantsQ.data, selectedTenantId]);

  const tenantOptions = useMemo(
    () =>
      (tenantsQ.data ?? []).map((t) => ({
        value: t.id,
        label: `${t.name} (${t.id.slice(0, 8)}…)`,
      })),
    [tenantsQ.data]
  );

  const managedTenant = useMemo(
    () => (tenantsQ.data ?? []).find((tenant) => tenant.id === manageTenantId) ?? null,
    [manageTenantId, tenantsQ.data]
  );

  if (!session?.adminKey) {
    return (
      <Box p="lg">
        <Alert title="Admin key required" color="red">
          This page requires an admin key. Set it in your session (whatever your app’s existing admin login flow is), then
          reload.
        </Alert>
      </Box>
    );
  }

  if (whoamiQ.isLoading) {
    return (
      <Box p="lg">
        <Group>
          <Loader size="sm" />
          <Text>Loading admin session…</Text>
        </Group>
      </Box>
    );
  }

  if (whoamiQ.isError) {
    return (
      <Box p="lg">
        <Alert title="Failed to load /admin/whoami" color="red">
          {adminApi.formatAdminError(whoamiQ.error)}
        </Alert>
      </Box>
    );
  }

  if (!isSuperadmin) {
    return (
      <Box p="lg">
        <Alert title="Superadmin scope required" color="red">
          Your admin key scope is <Code>{String(whoamiQ.data?.admin_key?.scope ?? "unknown")}</Code>. This console currently
          targets <Code>superadmin</Code> keys.
        </Alert>
      </Box>
    );
  }

  return (
    <Box p="lg">
      <Stack gap="md">
        <AdminHeader
          adminKeyId={whoamiQ.data?.admin_key?.id}
          tenantOptions={tenantOptions}
          selectedTenantId={selectedTenantId}
          tenantsLoading={tenantsQ.isLoading}
          tenantsError={tenantsQ.isError}
          onSelectTenant={setSelectedTenantId}
          onRefreshTenants={refreshTenants}
        />

        {tenantsQ.isError && (
          <Alert mt="md" title="Failed to load tenants" color="red">
            {adminApi.formatAdminError(tenantsQ.error)}
          </Alert>
        )}

        <Tabs mt="md" defaultValue="tenants" keepMounted={false}>
          <Tabs.List>
            <Tabs.Tab value="tenants">Tenants</Tabs.Tab>
            <Tabs.Tab value="globalOidc">Global OIDC</Tabs.Tab>
            <Tabs.Tab value="enrollment" disabled={!selectedTenantId}>
              Enrollment
            </Tabs.Tab>
            <Tabs.Tab value="keys" disabled={!selectedTenantId}>
              Keys
            </Tabs.Tab>
            <Tabs.Tab value="maintenance" disabled={!selectedTenantId}>
              Maintenance
            </Tabs.Tab>
            <Tabs.Tab value="audit" disabled={!selectedTenantId}>
              Audit
            </Tabs.Tab>
            <Tabs.Tab value="auditSearch">Audit Search</Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="tenants" pt="md">
            <TenantsPanel
              tenants={tenantsQ.data ?? []}
              onManage={setManageTenantId}
              onSelect={setSelectedTenantId}
              onTenantsChanged={refreshTenants}
            />
          </Tabs.Panel>

          <Tabs.Panel value="globalOidc" pt="md">
            <GlobalOidcPanel />
          </Tabs.Panel>

          <Tabs.Panel value="enrollment" pt="md">
            <TenantEnrollTokensPanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="keys" pt="md">
            <TenantKeysPanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="maintenance" pt="md">
            <MaintenancePanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="audit" pt="md">
            <TenantAuditPanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="auditSearch" pt="md">
            <AuditSearchPanel tenantOptions={tenantOptions} defaultTenantId={selectedTenantId} />
          </Tabs.Panel>
        </Tabs>

        <Modal opened={!!manageTenantId} onClose={() => setManageTenantId(null)} size="xl" title="Manage tenant" centered>
          {manageTenantId ? <TenantManageModal tenantId={manageTenantId} tenant={managedTenant} /> : null}
        </Modal>
      </Stack>
    </Box>
  );
}
