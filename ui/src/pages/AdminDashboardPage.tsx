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

  const isSuperadmin = (whoamiQ.data?.scope ?? "") === "superadmin";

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
          {(whoamiQ.error as Error)?.message ?? "Unknown error"}
        </Alert>
      </Box>
    );
  }

  if (!isSuperadmin) {
    return (
      <Box p="lg">
        <Alert title="Superadmin scope required" color="red">
          Your admin key scope is <Code>{String(whoamiQ.data?.scope ?? "unknown")}</Code>. This console currently targets
          <Code>superadmin</Code> keys.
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
              Logged in as <b>{whoamiQ.data?.email}</b> • scope <Badge variant="light">superadmin</Badge>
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
            {(tenantsQ.error as Error)?.message ?? "Unknown error"}
          </Alert>
        )}

        <Tabs defaultValue="tenants" keepMounted={false}>
          <Tabs.List>
            <Tabs.Tab value="tenants">Tenants</Tabs.Tab>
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
          </Tabs.List>

          <Tabs.Panel value="tenants" pt="md">
            <TenantsPanel
              tenants={tenantsQ.data ?? []}
              onManage={(tenantId) => setManageTenantId(tenantId)}
              onSelect={(tenantId) => setSelectedTenantId(tenantId)}
            />
          </Tabs.Panel>

          <Tabs.Panel value="enrollment" pt="md">
            <TenantEnrollTokensPanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="keys" pt="md">
            <TenantKeysPanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="maintenance" pt="md">
            <TenantMaintenancePanel tenantId={selectedTenantId} />
          </Tabs.Panel>

          <Tabs.Panel value="audit" pt="md">
            <TenantAuditPanel tenantId={selectedTenantId} />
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
            {(createTenantM.error as Error)?.message ?? "Unknown error"}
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
  const toggleActiveM = useMutation({
    mutationFn: (isActive: boolean) => adminApi.updateTenant(tenant.id, { is_active: isActive }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "tenants"] });
    },
  });

  return (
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
          onChange={(e) => toggleActiveM.mutate(e.currentTarget.checked)}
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
          <Tabs.Tab value="members">Members</Tabs.Tab>
          <Tabs.Tab value="adminKeys">Admin keys</Tabs.Tab>
          <Tabs.Tab value="serviceKeys">Service keys</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="members" pt="md">
          <TenantMembersPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="adminKeys" pt="md">
          <TenantAdminKeysPanel tenantId={tenantId} />
        </Tabs.Panel>

        <Tabs.Panel value="serviceKeys" pt="md">
          <TenantServiceKeysPanel tenantId={tenantId} />
        </Tabs.Panel>
      </Tabs>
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
            {(upsertM.error as Error)?.message ?? "Unknown error"}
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
            {(membersQ.error as Error)?.message ?? "Unknown error"}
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
                          if (!window.confirm(`Remove ${m.email} from tenant?`)) return;
                          removeM.mutate(m.membership_id);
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
            onChange={(v) => setScope((v as any) ?? "tenant_admin")}
            w={180}
          />
          <Button onClick={() => issueM.mutate()} disabled={issueM.isPending}>
            {issueM.isPending ? "Issuing…" : "Issue admin key"}
          </Button>
        </Group>

        {issueM.isError && (
          <Alert mt="sm" title="Issue key failed" color="red">
            {(issueM.error as Error)?.message ?? "Unknown error"}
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
            {(keysQ.error as Error)?.message ?? "Unknown error"}
          </Alert>
        ) : (
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Prefix</Table.Th>
                <Table.Th>Scopes</Table.Th>
                <Table.Th>Created</Table.Th>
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
                      {k.scopes.map((s) => (
                        <Badge key={s} variant="light">
                          {s}
                        </Badge>
                      ))}
                    </Group>
                  </Table.Td>
                  <Table.Td>{new Date(k.created_at).toLocaleString()}</Table.Td>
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
                          if (!window.confirm(`Revoke admin key ${k.prefix}?`)) return;
                          revokeM.mutate(k.id);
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
            {(createM.error as Error)?.message ?? "Unknown error"}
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
            {(keysQ.error as Error)?.message ?? "Unknown error"}
          </Alert>
        ) : (
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Prefix</Table.Th>
                <Table.Th>Scopes</Table.Th>
                <Table.Th>Created</Table.Th>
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
                  <Table.Td>{new Date(k.created_at).toLocaleString()}</Table.Td>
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
                          if (!window.confirm(`Revoke service key ${k.prefix}?`)) return;
                          revokeM.mutate(k.id);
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
    </Stack>
  );
}

function TenantEnrollTokensPanel({ tenantId }: { tenantId: string | null }) {
  const queryClient = useQueryClient();
  const [showAll, setShowAll] = useState(false);
  const [note, setNote] = useState("");
  const [ttlSeconds, setTtlSeconds] = useState<number | "">(7 * 24 * 3600);
  const [issuedToken, setIssuedToken] = useState<adminApi.CreateEnrollTokenResponse | null>(null);

  const tokensQ = useQuery({
    queryKey: ["admin", "enrollTokens", tenantId, showAll],
    queryFn: () => adminApi.listEnrollTokens(tenantId!, showAll ? "all" : "active"),
    enabled: !!tenantId,
    staleTime: 10_000,
  });

  const createM = useMutation({
    mutationFn: () =>
      adminApi.createEnrollToken(tenantId!, {
        ttl_seconds: typeof ttlSeconds === "number" ? ttlSeconds : undefined,
        note: note.trim() || undefined,
      }),
    onSuccess: async (res) => {
      setIssuedToken(res);
      setNote("");
      await queryClient.invalidateQueries({ queryKey: ["admin", "enrollTokens", tenantId] });
    },
  });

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
          <Button onClick={() => createM.mutate()} disabled={!tenantId || createM.isPending}>
            {createM.isPending ? "Creating…" : "Create enroll token"}
          </Button>
        </Group>

        {createM.isError && (
          <Alert mt="sm" title="Create enroll token failed" color="red">
            {(createM.error as Error)?.message ?? "Unknown error"}
          </Alert>
        )}

        {issuedToken ? (
          <Alert mt="sm" title="New enroll token (show once)" color="yellow">
            <Text size="sm" mb={6}>
              Copy and store this value now. You won’t be able to retrieve it later.
            </Text>
            <Code block>{issuedToken.token}</Code>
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
          {(tokensQ.error as Error)?.message ?? "Unknown error"}
        </Alert>
      ) : (
        <Paper p="md" withBorder>
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>ID</Table.Th>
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
                          if (!window.confirm(`Revoke enroll token ${t.id}?`)) return;
                          revokeM.mutate(t.id);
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

function TenantMaintenancePanel({ tenantId }: { tenantId: string | null }) {
  const queryClient = useQueryClient();
  const [keepDays, setKeepDays] = useState<number | "">(30);
  const [keepRunsPerDevice, setKeepRunsPerDevice] = useState<number | "">(10);
  const [dryRun, setDryRun] = useState(true);
  const [lastResult, setLastResult] = useState<adminApi.PruneResponse | null>(null);

  const pruneM = useMutation({
    mutationFn: () =>
      adminApi.pruneTenant(tenantId!, {
        keep_days: typeof keepDays === "number" ? keepDays : 30,
        keep_runs_per_device: typeof keepRunsPerDevice === "number" ? keepRunsPerDevice : 10,
        dry_run: dryRun,
      }),
    onSuccess: async (res) => {
      setLastResult(res);
      // audit + other items might update
      await queryClient.invalidateQueries({ queryKey: ["admin", "audit", tenantId] });
    },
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
      <Paper p="md" withBorder>
        <Title order={4}>Prune (dangerous)</Title>
        <Text c="dimmed" mb="sm">
          Deletes old data for the selected tenant. Start with <b>dry run</b>.
        </Text>

        <Group align="flex-end" wrap="wrap">
          <NumberInput
            label="Keep days"
            value={keepDays}
            onChange={(v) => setKeepDays(typeof v === "number" ? v : "")}
            min={1}
            w={160}
          />
          <NumberInput
            label="Keep runs per device"
            value={keepRunsPerDevice}
            onChange={(v) => setKeepRunsPerDevice(typeof v === "number" ? v : "")}
            min={0}
            w={200}
          />
          <Switch checked={dryRun} onChange={(e) => setDryRun(e.currentTarget.checked)} label="Dry run" />
          <Button
            color={dryRun ? "blue" : "red"}
            onClick={() => {
              if (!dryRun) {
                const ok = window.confirm(
                  "You are about to perform a NON-dry-run prune that deletes data. Continue?"
                );
                if (!ok) return;
              }
              pruneM.mutate();
            }}
            disabled={pruneM.isPending}
          >
            {pruneM.isPending ? "Running…" : dryRun ? "Run dry prune" : "Run prune (delete)"}
          </Button>
        </Group>

        {pruneM.isError && (
          <Alert mt="sm" title="Prune failed" color="red">
            {(pruneM.error as Error)?.message ?? "Unknown error"}
          </Alert>
        )}

        {lastResult ? (
          <Alert mt="sm" title="Result" color={lastResult.dry_run ? "blue" : "yellow"}>
            <Code block>{JSON.stringify(lastResult, null, 2)}</Code>
          </Alert>
        ) : null}
      </Paper>
    </Stack>
  );
}

function TenantAuditPanel({ tenantId }: { tenantId: string | null }) {
  const [cursor, setCursor] = useState<string | null>(null);

  const auditQ = useQuery({
    queryKey: ["admin", "audit", tenantId, cursor],
    queryFn: () => adminApi.listAudit(tenantId!, cursor),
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
          {(auditQ.error as Error)?.message ?? "Unknown error"}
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
