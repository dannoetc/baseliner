import { Fragment, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Code,
  Group,
  Loader,
  Paper,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import type { AuditSearchFilters } from "../../lib/adminTypes";

type TenantOption = { value: string; label: string };

type AuditSearchPanelProps = {
  tenantOptions: TenantOption[];
  defaultTenantId: string | null;
};

const EVENT_ACTION_OPTIONS = [
  { value: "device.deactivate", label: "device.deactivate" },
  { value: "maintenance.prune", label: "maintenance.prune" },
  { value: "policy.update", label: "policy.update" },
  { value: "tenant.create", label: "tenant.create" },
];

function isoHoursAgo(hours: number) {
  return new Date(Date.now() - hours * 60 * 60 * 1000).toISOString();
}

export default function AuditSearchPanel({ tenantOptions, defaultTenantId }: AuditSearchPanelProps) {
  const [tenantId, setTenantId] = useState<string | null>(defaultTenantId);
  const [actor, setActor] = useState("");
  const [query, setQuery] = useState("");
  const [action, setAction] = useState<string | null>(null);
  const [targetType, setTargetType] = useState("");
  const [targetId, setTargetId] = useState("");
  const [from, setFrom] = useState(isoHoursAgo(24));
  const [to, setTo] = useState(new Date().toISOString());
  const [searchToken, setSearchToken] = useState(0);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  useEffect(() => {
    setTenantId(defaultTenantId);
  }, [defaultTenantId]);

  const searchFilters: AuditSearchFilters = useMemo(
    () => ({
      tenantId,
      actor: actor.trim() || null,
      q: query.trim() || null,
      action,
      targetType: targetType.trim() || null,
      targetId: targetId.trim() || null,
      from,
      to,
    }),
    [tenantId, actor, action, targetType, targetId, from, to, query]
  );

  const hasTimeRange = Boolean(from.trim() && to.trim());
  const canSearch = Boolean(searchFilters.tenantId && hasTimeRange);

  const auditQ = useQuery({
    queryKey: ["admin", "auditSearch", searchFilters, searchToken],
    queryFn: () =>
      adminApi.listAuditEvents(searchFilters.tenantId, {
        limit: 200,
        action: searchFilters.action ?? undefined,
        target_type: searchFilters.targetType ?? undefined,
        target_id: searchFilters.targetId ?? undefined,
        actor: searchFilters.actor ?? undefined,
        from: searchFilters.from,
        to: searchFilters.to,
        q: searchFilters.q ?? undefined,
      }),
    enabled: canSearch && searchToken > 0,
    staleTime: 10_000,
  });

  return (
    <Stack gap="md">
      <Title order={4}>Cross-tenant audit search</Title>

      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Group align="flex-end" wrap="wrap">
            <Select
              label="Tenant (required)"
              placeholder="Select tenant"
              data={tenantOptions}
              value={tenantId}
              onChange={setTenantId}
              searchable
              w={360}
            />
            <TextInput label="Actor ID" placeholder="admin@example.com" value={actor} onChange={(e) => setActor(e.currentTarget.value)} />
            <Select
              label="Event type"
              placeholder="Any action"
              data={EVENT_ACTION_OPTIONS}
              value={action}
              onChange={setAction}
              clearable
              searchable
              w={220}
            />
            <TextInput label="Target type" placeholder="device" value={targetType} onChange={(e) => setTargetType(e.currentTarget.value)} />
            <TextInput label="Target ID" placeholder="device-id" value={targetId} onChange={(e) => setTargetId(e.currentTarget.value)} />
            <TextInput label="Search text" placeholder="search action/target/actor/path" value={query} onChange={(e) => setQuery(e.currentTarget.value)} />
          </Group>
          <Group align="flex-end" wrap="wrap">
            <TextInput label="From (ISO time)" value={from} onChange={(e) => setFrom(e.currentTarget.value)} w={320} />
            <TextInput label="To (ISO time)" value={to} onChange={(e) => setTo(e.currentTarget.value)} w={320} />
            <Button
              onClick={() => {
                setExpandedId(null);
                setSearchToken((prev) => prev + 1);
              }}
              disabled={!canSearch}
            >
              Search audit
            </Button>
          </Group>

          {!searchFilters.tenantId && (
            <Alert color="yellow" title="Select tenant to search audit">
              The audit endpoint is tenant-scoped; pick a tenant to run a query.
            </Alert>
          )}
          {!hasTimeRange && (
            <Alert color="yellow" title="Time range required">
              Provide both From and To timestamps to search the audit log.
            </Alert>
          )}
        </Stack>
      </Paper>

      {auditQ.isFetching && (
        <Group>
          <Loader size="sm" />
          <Text>Searching audit…</Text>
        </Group>
      )}

      {auditQ.isError && (
        <Alert color="red" title="Audit search failed">
          {adminApi.formatAdminError(auditQ.error)}
        </Alert>
      )}

      {auditQ.data ? (
        <Paper p="md" withBorder>
          <Group justify="space-between" mb="sm">
            <Text c="dimmed" size="sm">
              {auditQ.data.items.length} results
            </Text>
            {auditQ.isFetching ? <Loader size="xs" /> : null}
          </Group>
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Timestamp</Table.Th>
                <Table.Th>Tenant</Table.Th>
                <Table.Th>Actor</Table.Th>
                <Table.Th>Event</Table.Th>
                <Table.Th>Object ID</Table.Th>
                <Table.Th>Summary</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {auditQ.data.items.length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={7}>
                    <Text size="sm" c="dimmed">
                      No audit events matched the current filters.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : (
                auditQ.data.items.map((event) => (
                  <Fragment key={event.id}>
                    <Table.Tr key={event.id}>
                      <Table.Td>{new Date(event.created_at).toLocaleString()}</Table.Td>
                      <Table.Td>
                        <Badge variant="light">{tenantId ? tenantId.slice(0, 8) : "—"}</Badge>
                      </Table.Td>
                      <Table.Td>{event.actor}</Table.Td>
                      <Table.Td>
                        <Badge variant="light">{event.action}</Badge>
                      </Table.Td>
                      <Table.Td>{event.subject ?? "—"}</Table.Td>
                      <Table.Td>
                        <Text size="sm">{event.context?.summary ?? "—"}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Button
                          size="xs"
                          variant="light"
                          onClick={() => setExpandedId(expandedId === event.id ? null : event.id)}
                        >
                          {expandedId === event.id ? "Hide" : "View"}
                        </Button>
                      </Table.Td>
                    </Table.Tr>
                    {expandedId === event.id && (
                      <Table.Tr>
                        <Table.Td colSpan={7}>
                          <Code block>{JSON.stringify(event, null, 2)}</Code>
                        </Table.Td>
                      </Table.Tr>
                    )}
                  </Fragment>
                ))
              )}
            </Table.Tbody>
          </Table>
        </Paper>
      ) : null}
    </Stack>
  );
}
