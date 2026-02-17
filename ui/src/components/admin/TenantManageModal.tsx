import { useEffect, useState } from "react";
import { Alert, Badge, Button, Code, Group, Loader, NumberInput, Paper, Select, Stack, Switch, Table, Tabs, Text, TextInput, Title } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { loadSession } from "../../lib/auth";
import * as adminApi from "../../lib/adminApi";
import StaleDevicesPanel from "./StaleDevicesPanel";
import TenantHealthPanel from "./TenantHealthPanel";
import ConfirmDangerModal from "./ConfirmDangerModal";
import { TenantAdminKeysPanel, TenantServiceKeysPanel } from "./TenantKeysPanel";
import { formatDateTime, splitCsv } from "./utils";

/**
 * README: Tenant management modal with health/devices, membership, tenant keys, and tenant-specific OIDC settings.
 * Dependencies: tenant id from parent, tenant summary query for header metadata, and multiple tenant admin APIs.
 */
export default function TenantManageModal({ tenantId }: { tenantId: string }) {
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
                  <Table.Td>{formatDateTime(m.created_at)}</Table.Td>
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

