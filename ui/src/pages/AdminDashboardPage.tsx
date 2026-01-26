import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Badge,
  Box,
  Button,
  Code,
  Divider,
  Group,
  Loader,
  Modal,
  NumberInput,
  Paper,
  Select,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { loadSession, saveSession } from "../lib/auth";
import * as adminApi from "../lib/adminApi";
import AuditSearchPanel from "../components/admin/AuditSearchPanel";
import ConfirmDangerModal from "../components/admin/ConfirmDangerModal";
import MaintenancePanel from "../components/admin/MaintenancePanel";
import StaleDevicesPanel from "../components/admin/StaleDevicesPanel";
import TenantHealthPanel from "../components/admin/TenantHealthPanel";

/**
 * Superadmin Console (Phase 1)
 * - Tenant list + activation toggle
 * - Tenant membership management
 * - Tenant admin keys & service keys
 * - Enrollment tokens (tenant-scoped)
 * - Maintenance: prune (tenant-scoped)
 * - Audit viewer (tenant-scoped)
 *
 * Route: /admin-dashboard (kept from prior skeleton)
 */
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

  // Keep session.tenantId in sync so apiFetch can attach X-Tenant-ID for tenant-scoped endpoints
  useEffect(() => {
    if (!session) return;
    if (!selectedTenantId) return;
    if (session.tenantId === selectedTenantId) return;
    saveSession({ ...session, tenantId: selectedTenantId });
  }, [selectedTenantId, session]);

  // Default tenant selection (first tenant) once we load tenants
  useEffect(() => {
    if (selectedTenantId) return;
    const first = tenantsQ.data?.[0]?.id;
    if (first) setSelectedTenantId(first);
  }, [tenantsQ.data, selectedTenantId]);

  const tenantOptions = useMemo(() => {
    return (tenantsQ.data ?? []).map((t) => ({
      value: t.id,
      label: `${t.name} (${t.id.slice(0, 8)}…)`,
    }));
  }, [tenantsQ.data]);

  if (!session?.adminKey) {
    return (
      <Box p="lg">
        <Alert title="Admin key required" color="red">
          This page requires an admin key. Set it in your session (whatever your app’s existing admin login flow is),
          then reload.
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
        <Group justify="space-between" align="flex-start" wrap="wrap">
          <Stack gap={2}>
            <Title order={2}>Superadmin Console</Title>
            <Text c="dimmed">
              Admin key <Code>{whoamiQ.data?.admin_key?.id ?? "unknown"}</Code> • scope{" "}
              <Badge variant="light">superadmin</Badge>
            </Text>
          </Stack>

          <Group align="flex-end" wrap="wrap">
            <Select
              label="Active tenant context"
              placeholder={tenantsQ.isLoading ? "Loading tenants…" : "Select a tenant"}
              data={tenantOptions}
              value={selectedTenantId}
              onChange={setSelectedTenantId}
              searchable
              w={420}
              disabled={tenantsQ.isLoading || tenantsQ.isError}
            />
            <Button
              variant="light"
              onClick={() => {
                queryClient.invalidateQueries({ queryKey: ["admin", "tenants"] });
              }}
            >
              Refresh tenants
            </Button>
          </Group>
        </Group>

        {tenantsQ.isError && (
          <Alert title="Failed to load tenants" color="red">
            {adminApi.formatAdminError(tenantsQ.error)}
          </Alert>
        )}

        <Tabs defaultValue="tenants" keepMounted={false}>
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
              onManage={(tenantId) => setManageTenantId(tenantId)}
              onSelect={(tenantId) => setSelectedTenantId(tenantId)}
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

        <Modal
          opened={!!manageTenantId}
          onClose={() => setManageTenantId(null)}
          size="xl"
          title="Manage tenant"
          centered
        >
          {manageTenantId ? <TenantManageModal tenantId={manageTenantId} /> : null}
        </Modal>
      </Stack>
    </Box>
  );
}

function TenantsPanel({
  tenants,
  onManage,
  onSelect,
}: {
  tenants: adminApi.TenantSummary[];
  onManage: (tenantId: string) => void;
  onSelect: (tenantId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [newTenantName, setNewTenantName] = useState("");

  const createTenantM = useMutation({
    mutationFn: () => adminApi.createTenant(newTenantName.trim()),
    onSuccess: async () => {
      setNewTenantName("");
      await queryClient.invalidateQueries({ queryKey: ["admin", "tenants"] });
    },
  });

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <TextInput
            label="Create tenant"
            placeholder="Acme Corp"
            value={newTenantName}
            onChange={(e) => setNewTenantName(e.currentTarget.value)}
            w={420}
          />
          <Button
            onClick={() => createTenantM.mutate()}
            disabled={!newTenantName.trim() || createTenantM.isPending}
          >
            {createTenantM.isPending ? "Creating…" : "Create"}
          </Button>
        </Group>

        {createTenantM.isError && (
          <Alert mt="sm" title="Create tenant failed" color="red">
            {adminApi.formatAdminError(createTenantM.error)}
          </Alert>
        )}
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" mb="sm">
          <Title order={4}>Tenants</Title>
          <Text c="dimmed">{tenants.length} total</Text>
        </Group>

        <Table striped highlightOnHover withTableBorder withColumnBorders>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Name</Table.Th>
              <Table.Th>ID</Table.Th>
              <Table.Th>Created</Table.Th>
              <Table.Th>Active</Table.Th>
              <Table.Th></Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {tenants.map((t) => (
              <TenantRow key={t.id} tenant={t} onManage={onManage} onSelect={onSelect} />
            ))}
          </Table.Tbody>
        </Table>
      </Paper>
    </Stack>
  );
}

function TenantRow({
  tenant,
  onManage,
  onSelect,
}: {
  tenant: adminApi.TenantSummary;
  onManage: (tenantId: string) => void;
  onSelect: (tenantId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [pendingActive, setPendingActive] = useState<boolean | null>(null);
  const toggleActiveM = useMutation({
    mutationFn: (isActive: boolean) => adminApi.updateTenant(tenant.id, { is_active: isActive }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "tenants"] });
    },
  });

  return (
    <>
      <Table.Tr>
        <Table.Td>
          <Text fw={600}>{tenant.name}</Text>
        </Table.Td>
        <Table.Td>
          <Code>{tenant.id}</Code>
        </Table.Td>
        <Table.Td>
          <Text>{new Date(tenant.created_at).toLocaleString()}</Text>
        </Table.Td>
        <Table.Td>
          <Switch
            checked={tenant.is_active}
            onChange={(e) => setPendingActive(e.currentTarget.checked)}
            disabled={toggleActiveM.isPending}
          />
        </Table.Td>
        <Table.Td>
          <Group justify="flex-end">
            <Button size="xs" variant="light" onClick={() => onSelect(tenant.id)}>
              Use context
            </Button>
            <Button size="xs" onClick={() => onManage(tenant.id)}>
              Manage
            </Button>
          </Group>
        </Table.Td>
      </Table.Tr>
      <ConfirmDangerModal
        opened={pendingActive !== null}
        onClose={() => setPendingActive(null)}
        onConfirm={() => {
          if (pendingActive === null) return;
          toggleActiveM.mutate(pendingActive);
          setPendingActive(null);
        }}
        title="Update tenant status"
        description="This action activates or deactivates the tenant. Type the tenant id to confirm."
        confirmValue={tenant.id}
        confirmLabel="Type tenant id"
        confirmButtonLabel="Confirm status change"
        loading={toggleActiveM.isPending}
      />
    </>
  );
}

function TenantManageModal({ tenantId }: { tenantId: string }) {
  const tenantsQ = useQuery({
    queryKey: ["admin", "tenants"],
    queryFn: adminApi.listTenants,
    staleTime: 15_000,
  });
  const tenant = (tenantsQ.data ?? []).find((t) => t.id === tenantId);

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Stack gap={6}>
          <Group justify="space-between" align="flex-start" wrap="wrap">
            <Stack gap={2}>
              <Title order={4}>{tenant?.name ?? "Tenant"}</Title>
              <Text c="dimmed">
                <Code>{tenantId}</Code>
              </Text>
            </Stack>
            {tenant ? (
              <Badge variant="light" color={tenant.is_active ? "green" : "red"}>
                {tenant.is_active ? "active" : "inactive"}
              </Badge>
            ) : null}
          </Group>
        </Stack>
      </Paper>

      <Tabs defaultValue="members" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="health">Health</Tabs.Tab>
          <Tabs.Tab value="staleDevices">Stale Devices</Tabs.Tab>
          <Tabs.Tab value="members">Members</Tabs.Tab>
          <Tabs.Tab value="adminKeys">Admin keys</Tabs.Tab>
          <Tabs.Tab value="serviceKeys">Service keys</Tabs.Tab>
          <Tabs.Tab value="oidc">SSO (OIDC)</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="health" pt="md">
          <TenantHealthPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="staleDevices" pt="md">
          <StaleDevicesPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="members" pt="md">
          <TenantMembersPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="adminKeys" pt="md">
          <TenantAdminKeysPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="serviceKeys" pt="md">
          <TenantServiceKeysPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="oidc" pt="md">
          <TenantOidcPanel tenantId={tenantId} />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

type RoleMappingRow = {
  id: string;
  group: string;
  role: string;
};

function GlobalOidcPanel() {
  const queryClient = useQueryClient();
  const session = loadSession();

  const settingsQ = useQuery({
    queryKey: ["admin", "globalOidc"],
    queryFn: adminApi.getGlobalOidcSettings,
    staleTime: 10_000,
    retry: false,
  });

  const [enabled, setEnabled] = useState(false);
  const [requiredForAdmin, setRequiredForAdmin] = useState(false);
  const [allowAdminKeysWithOidc, setAllowAdminKeysWithOidc] = useState(false);
  const [allowOidcAdminKeyFallback, setAllowOidcAdminKeyFallback] = useState(false);
  const [issuer, setIssuer] = useState("");
  const [audience, setAudience] = useState("");
  const [jwksUrl, setJwksUrl] = useState("");
  const [discoveryUrl, setDiscoveryUrl] = useState("");
  const [jwksCacheSeconds, setJwksCacheSeconds] = useState<number | "">(3600);
  const [clockSkewSeconds, setClockSkewSeconds] = useState<number | "">(60);
  const [superadminGroups, setSuperadminGroups] = useState("");
  const [superadminClaim, setSuperadminClaim] = useState("");
  const [testResult, setTestResult] = useState<adminApi.OidcDiscoveryResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  useEffect(() => {
    if (!settingsQ.data) return;
    const s = settingsQ.data;
    setEnabled(!!s.enabled);
    setRequiredForAdmin(!!s.required_for_admin);
    setAllowAdminKeysWithOidc(!!s.allow_admin_keys_with_oidc);
    setAllowOidcAdminKeyFallback(!!s.allow_oidc_admin_key_fallback);
    setIssuer(s.issuer ?? "");
    setAudience(s.audience ?? "");
    setJwksUrl(s.jwks_url ?? "");
    setDiscoveryUrl(s.discovery_url ?? "");
    setJwksCacheSeconds(s.jwks_cache_seconds ?? "");
    setClockSkewSeconds(s.clock_skew_seconds ?? "");
    setSuperadminGroups(s.superadmin_groups ?? "");
    setSuperadminClaim(s.superadmin_claim ?? "");
  }, [settingsQ.data]);

  const saveM = useMutation({
    mutationFn: () =>
      adminApi.upsertGlobalOidcSettings({
        enabled,
        required_for_admin: requiredForAdmin,
        allow_admin_keys_with_oidc: allowAdminKeysWithOidc,
        allow_oidc_admin_key_fallback: allowOidcAdminKeyFallback,
        issuer: issuer.trim() || null,
        audience: audience.trim() || null,
        jwks_url: jwksUrl.trim() || null,
        discovery_url: discoveryUrl.trim() || null,
        jwks_cache_seconds: jwksCacheSeconds === "" ? null : Number(jwksCacheSeconds),
        clock_skew_seconds: clockSkewSeconds === "" ? null : Number(clockSkewSeconds),
        superadmin_groups: superadminGroups.trim() || null,
        superadmin_claim: superadminClaim.trim() || null,
      }),
    onSuccess: async () => {
      setTestError(null);
      setTestResult(null);
      await queryClient.invalidateQueries({ queryKey: ["admin", "globalOidc"] });
    },
  });

  const testM = useMutation({
    mutationFn: () => adminApi.testGlobalOidcSettings({ issuer: issuer.trim() || null }),
    onSuccess: (res) => {
      setTestResult(res);
      setTestError(null);
    },
    onError: (err) => {
      setTestError(adminApi.formatAdminError(err));
      setTestResult(null);
    },
  });

  if (settingsQ.isLoading) {
    return (
      <Group>
        <Loader size="sm" />
        <Text>Loading global OIDC settings…</Text>
      </Group>
    );
  }

  if (settingsQ.isError) {
    return (
      <Alert title="Failed to load global OIDC settings" color="red">
        {adminApi.formatAdminError(settingsQ.error)}
      </Alert>
    );
  }

  const redirectBase = (session?.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const redirectUri = `${redirectBase}/auth/callback`;
  const localhostRedirectUri = "http://localhost:8000/auth/callback";

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Group grow>
            <Switch
              label="Enable OIDC"
              checked={enabled}
              onChange={(e) => setEnabled(e.currentTarget.checked)}
            />
            <Switch
              label="Require OIDC for admin UI"
              checked={requiredForAdmin}
              onChange={(e) => setRequiredForAdmin(e.currentTarget.checked)}
            />
          </Group>
          <Group grow>
            <Switch
              label="Allow admin keys with OIDC"
              checked={allowAdminKeysWithOidc}
              onChange={(e) => setAllowAdminKeysWithOidc(e.currentTarget.checked)}
            />
            <Switch
              label="Fallback to admin key when OIDC missing"
              checked={allowOidcAdminKeyFallback}
              onChange={(e) => setAllowOidcAdminKeyFallback(e.currentTarget.checked)}
            />
          </Group>

          <Group grow>
            <TextInput
              label="Issuer"
              placeholder="https://keycloak.example.com/realms/baseliner"
              value={issuer}
              onChange={(e) => setIssuer(e.currentTarget.value)}
            />
            <TextInput
              label="Audience"
              placeholder="baseliner"
              value={audience}
              onChange={(e) => setAudience(e.currentTarget.value)}
            />
          </Group>

          <Group grow>
            <TextInput
              label="JWKS URL"
              placeholder="https://issuer/.well-known/jwks.json"
              value={jwksUrl}
              onChange={(e) => setJwksUrl(e.currentTarget.value)}
            />
            <TextInput
              label="Discovery URL"
              placeholder="https://issuer/.well-known/openid-configuration"
              value={discoveryUrl}
              onChange={(e) => setDiscoveryUrl(e.currentTarget.value)}
            />
          </Group>

          <Group grow>
            <NumberInput
              label="JWKS cache seconds"
              min={0}
              value={jwksCacheSeconds}
              onChange={(value) =>
                setJwksCacheSeconds(value === "" ? "" : Number(value))
              }
            />
            <NumberInput
              label="Clock skew seconds"
              min={0}
              value={clockSkewSeconds}
              onChange={(value) =>
                setClockSkewSeconds(value === "" ? "" : Number(value))
              }
            />
          </Group>

          <Group grow>
            <TextInput
              label="Superadmin groups (comma-separated)"
              placeholder="baseliner-admins, system-admins"
              value={superadminGroups}
              onChange={(e) => setSuperadminGroups(e.currentTarget.value)}
            />
            <TextInput
              label="Superadmin claim (optional)"
              placeholder="realm_access.roles"
              value={superadminClaim}
              onChange={(e) => setSuperadminClaim(e.currentTarget.value)}
              description="Supports dot notation for nested claims"
            />
          </Group>
        </Stack>
      </Paper>

      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Title order={5}>Redirect URIs</Title>
          <Text size="sm" c="dimmed">
            Configure these redirect URIs in your identity provider.
          </Text>
          <Code block>{redirectUri}</Code>
          <Code block>{localhostRedirectUri}</Code>
        </Stack>
      </Paper>

      <Group justify="space-between">
        <Button onClick={() => saveM.mutate()} disabled={saveM.isPending}>
          {saveM.isPending ? "Saving…" : "Save settings"}
        </Button>
        <Button variant="light" onClick={() => testM.mutate()} disabled={testM.isPending}>
          {testM.isPending ? "Testing…" : "Test connection"}
        </Button>
      </Group>

      {saveM.isError && (
        <Alert title="Save failed" color="red">
          {adminApi.formatAdminError(saveM.error)}
        </Alert>
      )}

      {testError && (
        <Alert title="OIDC discovery failed" color="red">
          {testError}
        </Alert>
      )}

      {testResult && (
        <Alert title="OIDC discovery success" color="green">
          <Code block>{JSON.stringify(testResult, null, 2)}</Code>
        </Alert>
      )}
    </Stack>
  );
}

function splitCsv(input: string): string[] {
  return input
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
}

function TenantOidcPanel({ tenantId }: { tenantId: string }) {
  const queryClient = useQueryClient();
  const session = loadSession();
  const settingsQ = useQuery({
    queryKey: ["admin", "tenantOidc", tenantId],
    queryFn: () => adminApi.getTenantOidcSettings(tenantId),
    staleTime: 10_000,
    retry: false,
  });

  const [enabled, setEnabled] = useState(false);
  const [issuerUrl, setIssuerUrl] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [scopes, setScopes] = useState("openid profile email");
  const [emailClaim, setEmailClaim] = useState("email");
  const [nameClaim, setNameClaim] = useState("name");
  const [groupsClaim, setGroupsClaim] = useState("groups");
  const [allowedDomains, setAllowedDomains] = useState("");
  const [requiredGroups, setRequiredGroups] = useState("");
  const [roleMappings, setRoleMappings] = useState<RoleMappingRow[]>([]);
  const [testResult, setTestResult] = useState<adminApi.OidcDiscoveryResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  const saveM = useMutation({
    mutationFn: () =>
      adminApi.upsertTenantOidcSettings(tenantId, {
        enabled,
        issuer_url: issuerUrl.trim() || null,
        client_id: clientId.trim() || null,
        client_secret: clientSecret.trim() || null,
        scopes: scopes.trim() || null,
        email_claim: emailClaim.trim() || null,
        name_claim: nameClaim.trim() || null,
        groups_claim: groupsClaim.trim() || null,
        allowed_domains: splitCsv(allowedDomains),
        required_groups: splitCsv(requiredGroups),
        role_mappings: roleMappings.reduce<Record<string, string>>((acc, row) => {
          if (!row.group.trim() || !row.role.trim()) return acc;
          acc[row.group.trim()] = row.role.trim();
          return acc;
        }, {}),
      }),
    onSuccess: async (res) => {
      setClientSecret("");
      setTestError(null);
      setTestResult(null);
      await queryClient.invalidateQueries({ queryKey: ["admin", "tenantOidc", tenantId] });
      setEnabled(!!res.enabled);
    },
  });

  const testM = useMutation({
    mutationFn: () => adminApi.testTenantOidcSettings(tenantId, { issuer_url: issuerUrl.trim() }),
    onSuccess: (res) => {
      setTestResult(res);
      setTestError(null);
    },
    onError: (err) => {
      setTestError(adminApi.formatAdminError(err));
      setTestResult(null);
    },
  });

  useEffect(() => {
    if (!settingsQ.data) return;
    const s = settingsQ.data;
    setEnabled(!!s.enabled);
    setIssuerUrl(s.issuer_url ?? "");
    setClientId(s.client_id ?? "");
    setScopes(s.scopes || "openid profile email");
    setEmailClaim(s.email_claim || "email");
    setNameClaim(s.name_claim || "name");
    setGroupsClaim(s.groups_claim || "groups");
    setAllowedDomains((s.allowed_domains ?? []).join(", "));
    setRequiredGroups((s.required_groups ?? []).join(", "));
    const rows = Object.entries(s.role_mappings ?? {}).map(([group, role]) => ({
      id: `${group}-${role}`,
      group,
      role,
    }));
    setRoleMappings(rows);
  }, [settingsQ.data]);

  if (settingsQ.isLoading) {
    return (
      <Group>
        <Loader size="sm" />
        <Text>Loading OIDC settings…</Text>
      </Group>
    );
  }

  if (settingsQ.isError) {
    const err = settingsQ.error as { status?: number } | undefined;
    const status = err?.status;
    const message =
      status === 404
        ? "OIDC settings endpoint not available for this tenant."
        : adminApi.formatAdminError(settingsQ.error);
    return (
      <Alert title="Failed to load OIDC settings" color="red">
        {message}
      </Alert>
    );
  }

  const redirectBase = (session?.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const redirectUri = `${redirectBase}/auth/callback`;
  const localhostRedirectUri = "http://localhost:8000/auth/callback";

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Switch
            label="Enable OIDC"
            checked={enabled}
            onChange={(e) => setEnabled(e.currentTarget.checked)}
          />
          <Group grow>
            <TextInput
              label="Issuer URL"
              placeholder="https://keycloak.example.com/realms/baseliner"
              value={issuerUrl}
              onChange={(e) => setIssuerUrl(e.currentTarget.value)}
            />
            <TextInput
              label="Client ID"
              placeholder="baseliner"
              value={clientId}
              onChange={(e) => setClientId(e.currentTarget.value)}
            />
          </Group>
          <TextInput
            label="Client Secret"
            type="password"
            placeholder="••••••••"
            value={clientSecret}
            onChange={(e) => setClientSecret(e.currentTarget.value)}
            description={settingsQ.data?.has_client_secret ? "Saved (leave blank to keep existing)" : undefined}
          />
          <TextInput
            label="Scopes"
            value={scopes}
            onChange={(e) => setScopes(e.currentTarget.value)}
            placeholder="openid profile email"
          />
          <Group grow>
            <TextInput
              label="Email claim"
              value={emailClaim}
              onChange={(e) => setEmailClaim(e.currentTarget.value)}
              placeholder="email"
            />
            <TextInput
              label="Name claim"
              value={nameClaim}
              onChange={(e) => setNameClaim(e.currentTarget.value)}
              placeholder="name"
            />
            <TextInput
              label="Groups claim"
              value={groupsClaim}
              onChange={(e) => setGroupsClaim(e.currentTarget.value)}
              placeholder="groups"
            />
          </Group>
          <Group grow>
            <TextInput
              label="Allowed domains (comma-separated)"
              value={allowedDomains}
              onChange={(e) => setAllowedDomains(e.currentTarget.value)}
              placeholder="example.com, example.org"
            />
            <TextInput
              label="Required groups (comma-separated)"
              value={requiredGroups}
              onChange={(e) => setRequiredGroups(e.currentTarget.value)}
              placeholder="baseliner-admins, baseliner-users"
            />
          </Group>
        </Stack>
      </Paper>

      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Group justify="space-between">
            <Title order={5}>Role mappings</Title>
            <Button
              size="xs"
              variant="light"
              onClick={() =>
                setRoleMappings((prev) => [
                  ...prev,
                  { id: String(Date.now()), group: "", role: "member" },
                ])
              }
            >
              Add mapping
            </Button>
          </Group>
          {roleMappings.length === 0 ? (
            <Text size="sm" c="dimmed">
              Map external groups to Baseliner roles (owner/admin/member).
            </Text>
          ) : (
            <Table withTableBorder>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>External group</Table.Th>
                  <Table.Th>Baseliner role</Table.Th>
                  <Table.Th></Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {roleMappings.map((row) => (
                  <Table.Tr key={row.id}>
                    <Table.Td>
                      <TextInput
                        placeholder="keycloak-group"
                        value={row.group}
                        onChange={(e) =>
                          setRoleMappings((prev) =>
                            prev.map((item) =>
                              item.id === row.id ? { ...item, group: e.currentTarget.value } : item
                            )
                          )
                        }
                      />
                    </Table.Td>
                    <Table.Td>
                      <Select
                        data={[
                          { value: "member", label: "member" },
                          { value: "admin", label: "admin" },
                          { value: "owner", label: "owner" },
                        ]}
                        value={row.role}
                        onChange={(val) =>
                          setRoleMappings((prev) =>
                            prev.map((item) =>
                              item.id === row.id ? { ...item, role: val ?? "member" } : item
                            )
                          )
                        }
                      />
                    </Table.Td>
                    <Table.Td>
                      <Group justify="flex-end">
                        <Button
                          size="xs"
                          variant="light"
                          color="red"
                          onClick={() =>
                            setRoleMappings((prev) => prev.filter((item) => item.id !== row.id))
                          }
                        >
                          Remove
                        </Button>
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Stack>
      </Paper>

      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Title order={5}>Redirect URIs</Title>
          <Text size="sm" c="dimmed">
            Configure these redirect URIs in your identity provider.
          </Text>
          <Code block>{redirectUri}</Code>
          <Code block>{localhostRedirectUri}</Code>
        </Stack>
      </Paper>

      <Group justify="space-between">
        <Button onClick={() => saveM.mutate()} disabled={saveM.isPending}>
          {saveM.isPending ? "Saving…" : "Save settings"}
        </Button>
        <Button variant="light" onClick={() => testM.mutate()} disabled={testM.isPending}>
          {testM.isPending ? "Testing…" : "Test connection"}
        </Button>
      </Group>

      {saveM.isError && (
        <Alert title="Save failed" color="red">
          {adminApi.formatAdminError(saveM.error)}
        </Alert>
      )}

      {testError && (
        <Alert title="OIDC discovery failed" color="red">
          {testError}
        </Alert>
      )}

      {testResult && (
        <Alert title="OIDC discovery success" color="green">
          <Code block>{JSON.stringify(testResult, null, 2)}</Code>
        </Alert>
      )}
    </Stack>
  );
}

function TenantMembersPanel({ tenantId }: { tenantId: string }) {
  const queryClient = useQueryClient();
  const membersQ = useQuery({
    queryKey: ["admin", "tenantMembers", tenantId],
    queryFn: () => adminApi.listTenantMembers(tenantId),
    staleTime: 10_000,
  });

  const [email, setEmail] = useState("");
  const [role, setRole] = useState("admin");
  const [confirmRemove, setConfirmRemove] = useState<adminApi.TenantMemberSummary | null>(null);

  const upsertM = useMutation({
    mutationFn: () => adminApi.upsertTenantMember(tenantId, { email: email.trim(), role }),
    onSuccess: async () => {
      setEmail("");
      await queryClient.invalidateQueries({ queryKey: ["admin", "tenantMembers", tenantId] });
    },
  });

  const removeM = useMutation({
    mutationFn: (membershipId: string) => adminApi.removeTenantMember(tenantId, membershipId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "tenantMembers", tenantId] });
    },
  });

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Group align="flex-end" wrap="wrap">
          <TextInput
            label="Add or update member"
            placeholder="person@company.com"
            value={email}
            onChange={(e) => setEmail(e.currentTarget.value)}
            w={340}
          />
          <Select
            label="Role"
            data={[
              { value: "admin", label: "admin" },
              { value: "viewer", label: "viewer" },
            ]}
            value={role}
            onChange={(v) => setRole(v ?? "admin")}
            w={160}
          />
          <Button onClick={() => upsertM.mutate()} disabled={!email.trim() || upsertM.isPending}>
            {upsertM.isPending ? "Saving…" : "Save member"}
          </Button>
        </Group>

        {upsertM.isError && (
          <Alert mt="sm" title="Upsert member failed" color="red">
            {adminApi.formatAdminError(upsertM.error)}
          </Alert>
        )}
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" mb="sm">
          <Title order={5}>Members</Title>
          {membersQ.isFetching ? <Loader size="xs" /> : null}
        </Group>

        {membersQ.isError ? (
          <Alert title="Failed to load members" color="red">
            {adminApi.formatAdminError(membersQ.error)}
          </Alert>
        ) : (
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Email</Table.Th>
                <Table.Th>Role</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(membersQ.data ?? []).map((m) => (
                <Table.Tr key={m.membership_id}>
                  <Table.Td>
                    <Text fw={600}>{m.email}</Text>
                    {m.display_name ? <Text c="dimmed" size="sm">{m.display_name}</Text> : null}
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light">{m.role}</Badge>
                  </Table.Td>
                  <Table.Td>{new Date(m.created_at).toLocaleString()}</Table.Td>
                  <Table.Td>
                    <Group justify="flex-end">
                      <Button
                        size="xs"
                        variant="light"
                        color="red"
                        onClick={() => {
                          setConfirmRemove(m);
                        }}
                        disabled={removeM.isPending}
                      >
                        Remove
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>

      <ConfirmDangerModal
        opened={!!confirmRemove}
        onClose={() => setConfirmRemove(null)}
        onConfirm={() => {
          if (!confirmRemove) return;
          removeM.mutate(confirmRemove.membership_id);
          setConfirmRemove(null);
        }}
        title="Remove member"
        description={`Remove ${confirmRemove?.email ?? "member"} from this tenant? Type the tenant id to confirm.`}
        confirmValue={tenantId}
        confirmLabel="Type tenant id"
        confirmButtonLabel="Remove member"
        loading={removeM.isPending}
      />
    </Stack>
  );
}

function TenantAdminKeysPanel({ tenantId }: { tenantId: string }) {
  const queryClient = useQueryClient();
  const keysQ = useQuery({
    queryKey: ["admin", "adminKeys", tenantId],
    queryFn: () => adminApi.listAdminKeys(tenantId),
    staleTime: 10_000,
  });

  const [note, setNote] = useState("");
  const [scope, setScope] = useState<"tenant_admin" | "superadmin">("tenant_admin");
  const [issuedKey, setIssuedKey] = useState<adminApi.IssueAdminKeyResponse | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState<adminApi.AdminKeySummary | null>(null);

  const issueM = useMutation({
    mutationFn: () => adminApi.issueAdminKey(tenantId, { scope, note: note.trim() || undefined }),
    onSuccess: async (res) => {
      setIssuedKey(res);
      setNote("");
      await queryClient.invalidateQueries({ queryKey: ["admin", "adminKeys", tenantId] });
    },
  });

  const revokeM = useMutation({
    mutationFn: (keyId: string) => adminApi.revokeAdminKey(tenantId, keyId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "adminKeys", tenantId] });
    },
  });

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <TextInput
            label="Note (optional)"
            placeholder="Purpose / owner"
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
            w={320}
          />
          <Select
            label="Scope"
            data={[
              { value: "tenant_admin", label: "tenant_admin" },
              { value: "superadmin", label: "superadmin" },
            ]}
            value={scope}
            onChange={(v) => setScope(v === "superadmin" ? "superadmin" : "tenant_admin")}
            w={180}
          />
          <Button onClick={() => issueM.mutate()} disabled={issueM.isPending}>
            {issueM.isPending ? "Issuing…" : "Issue admin key"}
          </Button>
        </Group>

        {issueM.isError && (
          <Alert mt="sm" title="Issue key failed" color="red">
            {adminApi.formatAdminError(issueM.error)}
          </Alert>
        )}

        {issuedKey ? (
          <Alert mt="sm" title="New admin key (show once)" color="yellow">
            <Text size="sm" mb={6}>
              Copy and store this value now. You won’t be able to retrieve it later.
            </Text>
            <Code block>{issuedKey.key}</Code>
          </Alert>
        ) : null}
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" mb="sm">
          <Title order={5}>Admin keys</Title>
          {keysQ.isFetching ? <Loader size="xs" /> : null}
        </Group>

        {keysQ.isError ? (
          <Alert title="Failed to load admin keys" color="red">
            {adminApi.formatAdminError(keysQ.error)}
          </Alert>
        ) : (
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Prefix</Table.Th>
                <Table.Th>Scopes</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th>Created by</Table.Th>
                <Table.Th>Last used</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(keysQ.data ?? []).map((k) => (
                <Table.Tr key={k.id}>
                  <Table.Td>
                    <Code>{k.prefix}</Code>
                    {k.note ? <Text size="sm" c="dimmed">{k.note}</Text> : null}
                  </Table.Td>
                  <Table.Td>
                    <Group gap={6}>
                      {(k.scopes && k.scopes.length > 0 ? k.scopes : k.scope ? [k.scope] : []).map((s) => (
                        <Badge key={s} variant="light">
                          {s}
                        </Badge>
                      ))}
                    </Group>
                  </Table.Td>
                  <Table.Td>{k.created_at ? new Date(k.created_at).toLocaleString() : "unknown"}</Table.Td>
                  <Table.Td>{k.created_by ?? "unknown"}</Table.Td>
                  <Table.Td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "unknown"}</Table.Td>
                  <Table.Td>
                    {k.revoked_at ? (
                      <Badge color="red" variant="light">
                        revoked
                      </Badge>
                    ) : (
                      <Badge color="green" variant="light">
                        active
                      </Badge>
                    )}
                  </Table.Td>
                  <Table.Td>
                    <Group justify="flex-end">
                      <Button
                        size="xs"
                        variant="light"
                        color="red"
                        disabled={!!k.revoked_at || revokeM.isPending}
                        onClick={() => {
                          setConfirmRevoke(k);
                        }}
                      >
                        Revoke
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>

      <ConfirmDangerModal
        opened={!!confirmRevoke}
        onClose={() => setConfirmRevoke(null)}
        onConfirm={() => {
          if (!confirmRevoke) return;
          revokeM.mutate(confirmRevoke.id);
          setConfirmRevoke(null);
        }}
        title="Revoke admin key"
        description="Revoking a key disables access immediately. Type the key id to confirm."
        confirmValue={confirmRevoke?.id ?? ""}
        confirmLabel="Type key id"
        confirmButtonLabel="Revoke key"
        loading={revokeM.isPending}
      />
    </Stack>
  );
}

function TenantServiceKeysPanel({ tenantId }: { tenantId: string }) {
  const queryClient = useQueryClient();
  const keysQ = useQuery({
    queryKey: ["admin", "serviceKeys", tenantId],
    queryFn: () => adminApi.listServiceKeys(tenantId),
    staleTime: 10_000,
  });

  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["device:enroll"]);
  const [issuedKey, setIssuedKey] = useState<adminApi.CreateServiceKeyResponse | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState<adminApi.ServiceKeySummary | null>(null);

  const createM = useMutation({
    mutationFn: () =>
      adminApi.createServiceKey(tenantId, {
        name: name.trim(),
        scopes,
      }),
    onSuccess: async (res) => {
      setIssuedKey(res);
      setName("");
      await queryClient.invalidateQueries({ queryKey: ["admin", "serviceKeys", tenantId] });
    },
  });

  const revokeM = useMutation({
    mutationFn: (keyId: string) => adminApi.revokeServiceKey(tenantId, keyId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "serviceKeys", tenantId] });
    },
  });

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <TextInput
            label="Name"
            placeholder="CI deployer"
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
            w={260}
          />
          <Select
            label="Scopes"
            placeholder="Pick one"
            data={[
              { value: "device:enroll", label: "device:enroll" },
              { value: "device:report", label: "device:report" },
              { value: "policy:read", label: "policy:read" },
              { value: "policy:write", label: "policy:write" },
            ]}
            value={scopes[0] ?? null}
            onChange={(v) => setScopes(v ? [v] : [])}
            w={240}
          />
          <Button onClick={() => createM.mutate()} disabled={!name.trim() || createM.isPending}>
            {createM.isPending ? "Creating…" : "Create service key"}
          </Button>
        </Group>

        {createM.isError && (
          <Alert mt="sm" title="Create service key failed" color="red">
            {adminApi.formatAdminError(createM.error)}
          </Alert>
        )}

        {issuedKey ? (
          <Alert mt="sm" title="New service key (show once)" color="yellow">
            <Text size="sm" mb={6}>
              Copy and store this value now. You won’t be able to retrieve it later.
            </Text>
            <Code block>{issuedKey.key}</Code>
          </Alert>
        ) : null}
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" mb="sm">
          <Title order={5}>Service keys</Title>
          {keysQ.isFetching ? <Loader size="xs" /> : null}
        </Group>

        {keysQ.isError ? (
          <Alert title="Failed to load service keys" color="red">
            {adminApi.formatAdminError(keysQ.error)}
          </Alert>
        ) : (
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Prefix</Table.Th>
                <Table.Th>Scopes</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th>Created by</Table.Th>
                <Table.Th>Last used</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(keysQ.data ?? []).map((k) => (
                <Table.Tr key={k.id}>
                  <Table.Td>
                    <Text fw={600}>{k.name ?? "—"}</Text>
                    {k.note ? <Text size="sm" c="dimmed">{k.note}</Text> : null}
                  </Table.Td>
                  <Table.Td>
                    <Code>{k.prefix}</Code>
                  </Table.Td>
                  <Table.Td>
                    <Group gap={6}>
                      {k.scopes.map((s) => (
                        <Badge key={s} variant="light">
                          {s}
                        </Badge>
                      ))}
                    </Group>
                  </Table.Td>
                  <Table.Td>{k.created_at ? new Date(k.created_at).toLocaleString() : "unknown"}</Table.Td>
                  <Table.Td>{k.created_by ?? "unknown"}</Table.Td>
                  <Table.Td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "unknown"}</Table.Td>
                  <Table.Td>
                    {k.revoked_at ? (
                      <Badge color="red" variant="light">
                        revoked
                      </Badge>
                    ) : (
                      <Badge color="green" variant="light">
                        active
                      </Badge>
                    )}
                  </Table.Td>
                  <Table.Td>
                    <Group justify="flex-end">
                      <Button
                        size="xs"
                        variant="light"
                        color="red"
                        disabled={!!k.revoked_at || revokeM.isPending}
                        onClick={() => {
                          setConfirmRevoke(k);
                        }}
                      >
                        Revoke
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>

      <ConfirmDangerModal
        opened={!!confirmRevoke}
        onClose={() => setConfirmRevoke(null)}
        onConfirm={() => {
          if (!confirmRevoke) return;
          revokeM.mutate(confirmRevoke.id);
          setConfirmRevoke(null);
        }}
        title="Revoke service key"
        description="Revoking a key disables access immediately. Type the key id to confirm."
        confirmValue={confirmRevoke?.id ?? ""}
        confirmLabel="Type key id"
        confirmButtonLabel="Revoke key"
        loading={revokeM.isPending}
      />
    </Stack>
  );
}

function TenantEnrollTokensPanel({ tenantId }: { tenantId: string | null }) {
  const queryClient = useQueryClient();
  const [showAll, setShowAll] = useState(false);
  const [note, setNote] = useState("");
  const [ttlSeconds, setTtlSeconds] = useState<number | "">(7 * 24 * 3600);
  const [tokenKind, setTokenKind] = useState<"single" | "bulk">("single");
  const [maxUses, setMaxUses] = useState<number | "">(100);
  const [allowedPrefix, setAllowedPrefix] = useState("");
  const [allowedTags, setAllowedTags] = useState("");
  const [issuedToken, setIssuedToken] = useState<adminApi.CreateEnrollTokenResponse | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState<adminApi.EnrollTokenSummary | null>(null);

  const tokensQ = useQuery({
    queryKey: ["admin", "enrollTokens", tenantId, showAll],
    queryFn: () => adminApi.listEnrollTokens(tenantId!, showAll ? "all" : "active"),
    enabled: !!tenantId,
    staleTime: 10_000,
  });

  const createM = useMutation({
    mutationFn: () =>
      adminApi.createEnrollToken(tenantId!, {
        kind: tokenKind,
        max_uses: tokenKind === "bulk" && typeof maxUses === "number" ? maxUses : undefined,
        allowed_prefix: allowedPrefix.trim() || undefined,
        allowed_tags:
          allowedTags.trim().length > 0
            ? allowedTags
              .split(",")
              .map((tag) => tag.trim())
              .filter(Boolean)
            : undefined,
        ttl_seconds: typeof ttlSeconds === "number" ? ttlSeconds : undefined,
        note: note.trim() || undefined,
      }),
    onSuccess: async (res) => {
      setIssuedToken(res);
      setNote("");
      await queryClient.invalidateQueries({ queryKey: ["admin", "enrollTokens", tenantId] });
    },
  });

  const canCreateBulk = tokenKind === "single" || (typeof maxUses === "number" && maxUses > 0);

  const revokeM = useMutation({
    mutationFn: (tokenId: string) => adminApi.revokeEnrollToken(tenantId!, tokenId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "enrollTokens", tenantId] });
    },
  });

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Group justify="space-between" wrap="wrap" align="flex-end">
          <Select
            label="Token kind"
            data={[
              { value: "single", label: "single" },
              { value: "bulk", label: "bulk" },
            ]}
            value={tokenKind}
            onChange={(v) => setTokenKind(v === "bulk" ? "bulk" : "single")}
            w={160}
          />
          {tokenKind === "bulk" ? (
            <NumberInput
              label="Max uses (bulk)"
              value={maxUses}
              onChange={(v) => setMaxUses(typeof v === "number" ? v : "")}
              min={1}
              w={180}
            />
          ) : null}
          <TextInput
            label="Allowed prefix (optional)"
            placeholder="HOST-"
            value={allowedPrefix}
            onChange={(e) => setAllowedPrefix(e.currentTarget.value)}
            w={200}
          />
          <TextInput
            label="Allowed tags (comma-separated)"
            placeholder="prod,windows"
            value={allowedTags}
            onChange={(e) => setAllowedTags(e.currentTarget.value)}
            w={240}
          />
          <TextInput
            label="Note (optional)"
            placeholder="Onboarding for vendor X"
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
            w={300}
          />
          <NumberInput
            label="TTL (seconds)"
            value={ttlSeconds}
            onChange={(v) => setTtlSeconds(typeof v === "number" ? v : "")}
            min={60}
            step={60}
            w={200}
          />
          <Button onClick={() => createM.mutate()} disabled={!tenantId || createM.isPending || !canCreateBulk}>
            {createM.isPending ? "Creating…" : "Create enroll token"}
          </Button>
        </Group>

        {!canCreateBulk && tokenKind === "bulk" && (
          <Alert mt="sm" title="Max uses required" color="yellow">
            Bulk enroll tokens require a max uses value of at least 1.
          </Alert>
        )}

        {createM.isError && (
          <Alert mt="sm" title="Create enroll token failed" color="red">
            {adminApi.formatAdminError(createM.error)}
          </Alert>
        )}

        {issuedToken ? (
          <Alert mt="sm" title="New enroll token (show once)" color="yellow">
            <Text size="sm" mb={6}>
              Copy and store this value now. You won’t be able to retrieve it later.
            </Text>
            <Code block>{issuedToken.token}</Code>
            {issuedToken.kind === "bulk" ? (
              <>
                <Text size="sm" mt="sm" mb={6}>
                  Bulk secret (store securely):
                </Text>
                <Code block>{issuedToken.bulk_secret ?? "unknown"}</Code>
                <Text size="sm" mt="sm">
                  {issuedToken.bulk_token_instructions ?? "Derived token format: <token_id>.<HMAC_SHA256(bulk_secret, device_key)>"}
                </Text>
              </>
            ) : null}
          </Alert>
        ) : null}
      </Paper>

      <Group justify="space-between" align="center">
        <Title order={4}>Enroll tokens</Title>
        <Group>
          <Switch checked={showAll} onChange={(e) => setShowAll(e.currentTarget.checked)} label="Show all" />
          {tokensQ.isFetching ? <Loader size="xs" /> : null}
        </Group>
      </Group>

      {tokensQ.isError ? (
        <Alert title="Failed to load enroll tokens" color="red">
          {adminApi.formatAdminError(tokensQ.error)}
        </Alert>
      ) : (
        <Paper p="md" withBorder>
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>ID</Table.Th>
                <Table.Th>Kind</Table.Th>
                <Table.Th>Uses</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Note</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th>Expires</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(tokensQ.data ?? []).map((t) => (
                <Table.Tr key={t.id}>
                  <Table.Td>
                    <Code>{t.id}</Code>
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light">{t.kind ?? "single"}</Badge>
                  </Table.Td>
                  <Table.Td>
                    {t.kind === "bulk"
                      ? `${t.uses_count ?? 0} / ${t.max_uses ?? "—"}`
                      : t.uses_count ?? "—"}
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light">{t.status}</Badge>
                  </Table.Td>
                  <Table.Td>{t.note ?? "—"}</Table.Td>
                  <Table.Td>{new Date(t.created_at).toLocaleString()}</Table.Td>
                  <Table.Td>{t.expires_at ? new Date(t.expires_at).toLocaleString() : "—"}</Table.Td>
                  <Table.Td>
                    <Group justify="flex-end">
                      <Button
                        size="xs"
                        variant="light"
                        color="red"
                        disabled={t.status !== "active" || revokeM.isPending}
                        onClick={() => {
                          setConfirmRevoke(t);
                        }}
                      >
                        Revoke
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      )}

      <ConfirmDangerModal
        opened={!!confirmRevoke}
        onClose={() => setConfirmRevoke(null)}
        onConfirm={() => {
          if (!confirmRevoke) return;
          revokeM.mutate(confirmRevoke.id);
          setConfirmRevoke(null);
        }}
        title="Revoke enroll token"
        description="Revoking a token prevents further enrollments. Type the token id to confirm."
        confirmValue={confirmRevoke?.id ?? ""}
        confirmLabel="Type token id"
        confirmButtonLabel="Revoke token"
        loading={revokeM.isPending}
      />
    </Stack>
  );
}

function TenantKeysPanel({ tenantId }: { tenantId: string | null }) {
  if (!tenantId) {
    return (
      <Alert title="No tenant selected" color="yellow">
        Pick a tenant in the header.
      </Alert>
    );
  }

  return (
    <Stack gap="md">
      <TenantAdminKeysPanel tenantId={tenantId} />
      <Divider />
      <TenantServiceKeysPanel tenantId={tenantId} />
    </Stack>
  );
}

function TenantAuditPanel({ tenantId }: { tenantId: string | null }) {
  const [cursor, setCursor] = useState<string | null>(null);

  const auditQ = useQuery({
    queryKey: ["admin", "audit", tenantId, cursor],
    queryFn: () => adminApi.listAuditEvents(tenantId, { cursor, limit: 50 }),
    enabled: !!tenantId,
    staleTime: 10_000,
  });

  if (!tenantId) {
    return (
      <Alert title="No tenant selected" color="yellow">
        Pick a tenant in the header.
      </Alert>
    );
  }

  return (
    <Stack gap="md">
      <Group justify="space-between" align="center">
        <Title order={4}>Audit</Title>
        <Group>
          <Button
            variant="light"
            onClick={() => setCursor(null)}
            disabled={auditQ.isFetching}
          >
            Refresh
          </Button>
          <Button
            variant="light"
            onClick={() => setCursor(auditQ.data?.next_cursor ?? null)}
            disabled={!auditQ.data?.next_cursor || auditQ.isFetching}
          >
            Next page
          </Button>
        </Group>
      </Group>

      {auditQ.isLoading ? (
        <Group>
          <Loader size="sm" />
          <Text>Loading audit…</Text>
        </Group>
      ) : auditQ.isError ? (
        <Alert title="Failed to load audit events" color="red">
          {adminApi.formatAdminError(auditQ.error)}
        </Alert>
      ) : (
        <Paper p="md" withBorder>
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Time</Table.Th>
                <Table.Th>Actor</Table.Th>
                <Table.Th>Action</Table.Th>
                <Table.Th>Subject</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(auditQ.data?.items ?? []).map((e) => (
                <Table.Tr key={e.id}>
                  <Table.Td>{new Date(e.created_at).toLocaleString()}</Table.Td>
                  <Table.Td>
                    <Text>{e.actor}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light">{e.action}</Badge>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm" style={{ wordBreak: "break-word" }}>
                      {e.subject ?? "—"}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>

          <Divider my="sm" />

          <Text c="dimmed" size="sm">
            Next cursor: <Code>{auditQ.data?.next_cursor ?? "—"}</Code>
          </Text>
        </Paper>
      )}
    </Stack>
  );
}
