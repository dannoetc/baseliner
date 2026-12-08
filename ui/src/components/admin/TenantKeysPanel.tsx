import { useState } from "react";
import { Alert, Badge, Button, Code, Divider, Group, Loader, Paper, Select, Stack, Table, Text, TextInput, Title } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import ConfirmDangerModal from "./ConfirmDangerModal";
import { formatDateTime } from "./utils";

/**
 * README: Manages tenant admin keys and service keys, including issue/create and revoke flows.
 * Dependencies: tenant id from parent, admin key endpoints, and react-query cache invalidation.
 */
export function TenantAdminKeysPanel({ tenantId }: { tenantId: string }) {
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
            w={{ base: '100%', sm: 320 }}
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
          <Table.ScrollContainer minWidth={680} type="native">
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
                    <Table.Td>{k.created_at ? formatDateTime(k.created_at) : "unknown"}</Table.Td>
                    <Table.Td>{k.created_by ?? "unknown"}</Table.Td>
                    <Table.Td>{k.last_used_at ? formatDateTime(k.last_used_at) : "unknown"}</Table.Td>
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
          </Table.ScrollContainer>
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

export function TenantServiceKeysPanel({ tenantId }: { tenantId: string }) {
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
          <Table.ScrollContainer minWidth={680} type="native">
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
                    <Table.Td>{k.created_at ? formatDateTime(k.created_at) : "unknown"}</Table.Td>
                    <Table.Td>{k.created_by ?? "unknown"}</Table.Td>
                    <Table.Td>{k.last_used_at ? formatDateTime(k.last_used_at) : "unknown"}</Table.Td>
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
          </Table.ScrollContainer>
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


export default function TenantKeysPanel({ tenantId }: { tenantId: string | null }) {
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

