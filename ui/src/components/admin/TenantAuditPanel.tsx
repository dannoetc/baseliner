import { useState } from "react";
import { Alert, Badge, Button, Code, Divider, Group, Loader, Paper, Stack, Table, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import { formatDateTime } from "./utils";

/**
 * README: Displays tenant audit events with cursor-based paging controls.
 * Dependencies: tenant id from parent and audit event list endpoint.
 */
export default function TenantAuditPanel({ tenantId }: { tenantId: string | null }) {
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
                  <Table.Td>{formatDateTime(e.created_at)}</Table.Td>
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
