import { useState } from "react";
import { Alert, Badge, Button, Code, Group, Loader, NumberInput, Paper, Select, Stack, Switch, Table, Text, TextInput, Title } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import ConfirmDangerModal from "./ConfirmDangerModal";
import { formatDateTime } from "./utils";

/**
 * README: Creates, lists, and revokes tenant enrollment tokens.
 * Dependencies: tenant id context, enrollment token admin API endpoints, and cache invalidation.
 */
export default function TenantEnrollTokensPanel({ tenantId }: { tenantId: string | null }) {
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
            w={{ base: '100%', sm: 300 }}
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
          <Table.ScrollContainer minWidth={680} type="native">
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
                    <Table.Td>{formatDateTime(t.created_at)}</Table.Td>
                    <Table.Td>{t.expires_at ? formatDateTime(t.expires_at) : "—"}</Table.Td>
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
          </Table.ScrollContainer>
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
        description='Revoking a token prevents further enrollments. Type "revoke" to confirm.'
        confirmValue="revoke"
        confirmLabel='Type "revoke"'
        confirmButtonLabel="Revoke token"
        loading={revokeM.isPending}
      />
    </Stack>
  );
}
