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
import TenantIntegrationsPanel from "../components/admin/TenantIntegrationsPanel";
import TenantKeysPanel from "../components/admin/TenantKeysPanel";
import TenantManageModal from "../components/admin/TenantManageModal";
import TenantsPanel from "../components/admin/TenantsPanel";

export default function AdminDashboardPage() {
  const queryClient = useQueryClient();
  const session = loadSession();

  const whoamiQ = useQuery({
    queryKey: ["admin", "whoami"],
    queryFn: adminApi.adminWhoami,
    enabled: !!session,
    staleTime: 30_000,
  });

  const isSuperadmin =
    (whoamiQ.data?.admin_key?.scope ?? "") === "superadmin" || !!whoamiQ.data?.oidc_admin;
  const isTenantAdmin =
    (whoamiQ.data?.admin_key?.scope ?? "") === "tenant_admin" && !whoamiQ.data?.oidc_admin;

  const tenantsQ = useQuery({
    queryKey: ["admin", "tenants"],
    queryFn: adminApi.listTenants,
    enabled: !!session && isSuperadmin,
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
    if (isSuperadmin) return;
    const effectiveTenant = whoamiQ.data?.effective_tenant_id ?? whoamiQ.data?.tenant_id ?? null;
    if (effectiveTenant && selectedTenantId !== effectiveTenant) setSelectedTenantId(effectiveTenant);
  }, [isSuperadmin, selectedTenantId, whoamiQ.data?.effective_tenant_id, whoamiQ.data?.tenant_id]);

  useEffect(() => {
    if (selectedTenantId) return;
    const first = tenantsQ.data?.[0]?.id;
    if (first) setSelectedTenantId(first);
  }, [tenantsQ.data, selectedTenantId]);

  const tenantOptions = useMemo(() => {
    if (isSuperadmin) {
      return (tenantsQ.data ?? []).map((t) => ({
        value: t.id,
        label: `${t.name} (${t.id.slice(0, 8)}…)`,
      }));
    }
    const tenantId = whoamiQ.data?.effective_tenant_id ?? whoamiQ.data?.tenant_id ?? "";
    if (!tenantId) return [];
    return [{ value: tenantId, label: `Current tenant (${tenantId.slice(0, 8)}…)` }];
  }, [isSuperadmin, tenantsQ.data, whoamiQ.data?.effective_tenant_id, whoamiQ.data?.tenant_id]);

  const managedTenant = useMemo(
    () => (tenantsQ.data ?? []).find((tenant) => tenant.id === manageTenantId) ?? null,
    [manageTenantId, tenantsQ.data]
  );

  if (!session) {
    return (
      <Box p="lg">
        <Alert title="Login required" color="red">
          Please sign in first.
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

  if (!isSuperadmin && !isTenantAdmin) {
    return (
      <Box p="lg">
        <Alert title="Admin scope required" color="red">
          Your admin key scope is <Code>{String(whoamiQ.data?.admin_key?.scope ?? "unknown")}</Code>. This console currently
          supports <Code>tenant_admin</Code> and <Code>superadmin</Code> keys.
        </Alert>
      </Box>
    );
  }

  return (
    <Box p="lg">
      <Stack gap="md">
        <AdminHeader
          adminKeyId={whoamiQ.data?.admin_key?.id ?? whoamiQ.data?.oidc_admin?.user_id}
          adminScope={isSuperadmin ? "superadmin" : "tenant_admin"}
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

        <Tabs mt="md" defaultValue="integrations" keepMounted={false}>
          <Tabs.List>
            <Tabs.Tab value="integrations" disabled={!selectedTenantId}>
              Integrations
            </Tabs.Tab>
            <Tabs.Tab value="tenants" disabled={!isSuperadmin}>
              Tenants
            </Tabs.Tab>
            <Tabs.Tab value="globalOidc" disabled={!isSuperadmin}>
              Global OIDC
            </Tabs.Tab>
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

          <Tabs.Panel value="integrations" pt="md">
            <TenantIntegrationsPanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="tenants" pt="md">
            {isSuperadmin ? (
              <TenantsPanel
                tenants={tenantsQ.data ?? []}
                onManage={setManageTenantId}
                onSelect={setSelectedTenantId}
                onTenantsChanged={refreshTenants}
              />
            ) : (
              <Alert color="yellow" title="Unavailable">
                Tenant admins cannot manage tenant lifecycle.
              </Alert>
            )}
          </Tabs.Panel>

          <Tabs.Panel value="globalOidc" pt="md">
            {isSuperadmin ? (
              <GlobalOidcPanel />
            ) : (
              <Alert color="yellow" title="Unavailable">
                Tenant admins cannot modify global OIDC settings.
              </Alert>
            )}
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
