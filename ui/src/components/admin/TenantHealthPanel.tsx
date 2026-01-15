import { useMemo, useState } from "react";
import { Alert, Badge, Button, Card, Code, Group, Loader, Stack, Table, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { fetchDevicesWithFallback } from "../../lib/api";
import * as adminApi from "../../lib/adminApi";
import type { DeviceSummary, PolicySummary } from "../../lib/adminTypes";

type TenantHealthPanelProps = {
  tenantId: string | null;
};

const EVENT_FILTERS = [
  { label: "15m", valueMs: 15 * 60 * 1000 },
  { label: "1h", valueMs: 60 * 60 * 1000 },
  { label: "24h", valueMs: 24 * 60 * 60 * 1000 },
  { label: "7d", valueMs: 7 * 24 * 60 * 60 * 1000 },
];

function parseDate(value?: string | null): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

function getDeviceLastSeen(device: DeviceSummary): number | null {
  return (
    parseDate(device.last_check_in_at) ??
    parseDate(device.last_seen_at) ??
    parseDate(device.health?.last_check_in_at) ??
    parseDate(device.updated_at) ??
    null
  );
}

export default function TenantHealthPanel({ tenantId }: TenantHealthPanelProps) {
  const [eventFilterMs, setEventFilterMs] = useState(EVENT_FILTERS[2].valueMs);

  const devicesQ = useQuery({
    queryKey: ["admin", "tenantHealth", "devices", tenantId],
    queryFn: () => fetchDevicesWithFallback({ limit: 100 }),
    enabled: !!tenantId,
    staleTime: 15_000,
  });

  const policiesQ = useQuery({
    queryKey: ["admin", "tenantHealth", "policies", tenantId],
    queryFn: () => adminApi.listPolicies({ limit: 100 }),
    enabled: !!tenantId,
    staleTime: 30_000,
  });

  const auditQ = useQuery({
    queryKey: ["admin", "tenantHealth", "audit", tenantId],
    queryFn: () => adminApi.listAuditEvents(tenantId, { limit: 200 }),
    enabled: !!tenantId,
    staleTime: 15_000,
  });

  if (!tenantId) {
    return (
      <Alert title="No tenant selected" color="yellow">
        Pick a tenant in the header.
      </Alert>
    );
  }

  const devices = (devicesQ.data?.items ?? []) as DeviceSummary[];
  const policies = (policiesQ.data?.items ?? []) as PolicySummary[];
  const events = auditQ.data?.items ?? [];

  const derivedLastCheckIn = useMemo(() => {
    const last = devices
      .map((device) => getDeviceLastSeen(device))
      .filter((value): value is number => value !== null)
      .sort((a, b) => b - a)[0];
    return last ?? null;
  }, [devices]);

  const derivedPolicyChange = useMemo(() => {
    const timestamps = policies
      .map((policy) => parseDate(policy.updated_at ?? policy.created_at))
      .filter((value): value is number => value !== null)
      .sort((a, b) => b - a);
    return timestamps[0] ?? null;
  }, [policies]);

  const derivedError = useMemo(() => {
    const rates = devices
      .map((device) => device.health?.error_rate_24h)
      .filter((value): value is number => typeof value === "number");
    if (rates.length > 0) {
      const avg = rates.reduce((sum, v) => sum + v, 0) / rates.length;
      return { label: "Avg error rate (24h)", value: `${avg.toFixed(2)}%` };
    }
    const failedRuns = devices
      .map((device) => device.health?.failed_runs_24h)
      .filter((value): value is number => typeof value === "number")
      .reduce((sum, v) => sum + v, 0);
    if (failedRuns > 0) {
      return { label: "Failed runs (24h)", value: String(failedRuns) };
    }
    return { label: "Failed runs (24h)", value: "unknown" };
  }, [devices]);

  const filteredEvents = useMemo(() => {
    const cutoff = Date.now() - eventFilterMs;
    return (events ?? [])
      .filter((evt) => {
        const ts = parseDate(evt.created_at);
        return ts !== null && ts >= cutoff;
      })
      .slice(0, 20);
  }, [events, eventFilterMs]);

  return (
    <Stack gap="md">
      <Group justify="space-between" align="center">
        <Title order={4}>Tenant health</Title>
        {(devicesQ.isFetching || policiesQ.isFetching || auditQ.isFetching) && <Loader size="xs" />}
      </Group>

      {(devicesQ.isError || policiesQ.isError || auditQ.isError) && (
        <Alert color="red" title="Failed to load health data">
          {adminApi.formatAdminError(devicesQ.error ?? policiesQ.error ?? auditQ.error)}
        </Alert>
      )}

      <Group grow align="stretch">
        <Card withBorder>
          <Stack gap={4}>
            <Text c="dimmed" size="sm">
              Last device check-in
            </Text>
            <Text fw={600}>
              {derivedLastCheckIn ? new Date(derivedLastCheckIn).toLocaleString() : "unknown"}
            </Text>
            <Text size="xs" c="dimmed">
              Derived from last {devices.length || 0} devices.
            </Text>
          </Stack>
        </Card>

        <Card withBorder>
          <Stack gap={4}>
            <Text c="dimmed" size="sm">
              Active device count
            </Text>
            <Text fw={600}>{devices.length || 0}</Text>
            <Text size="xs" c="dimmed">
              Derived from last {devices.length || 0} devices.
            </Text>
          </Stack>
        </Card>

        <Card withBorder>
          <Stack gap={4}>
            <Text c="dimmed" size="sm">
              {derivedError.label}
            </Text>
            <Text fw={600}>{derivedError.value}</Text>
            <Text size="xs" c="dimmed">
              Derived from device health metadata when available.
            </Text>
          </Stack>
        </Card>

        <Card withBorder>
          <Stack gap={4}>
            <Text c="dimmed" size="sm">
              Last policy change
            </Text>
            <Text fw={600}>
              {derivedPolicyChange ? new Date(derivedPolicyChange).toLocaleString() : "unknown"}
            </Text>
            <Text size="xs" c="dimmed">
              Derived from latest policy updated_at.
            </Text>
          </Stack>
        </Card>
      </Group>

      <Card withBorder>
        <Stack gap="sm">
          <Group justify="space-between" align="center">
            <Title order={5}>Recent events</Title>
            <Group gap="xs">
              {EVENT_FILTERS.map((filter) => (
                <Button
                  key={filter.label}
                  size="xs"
                  variant={eventFilterMs === filter.valueMs ? "filled" : "light"}
                  onClick={() => setEventFilterMs(filter.valueMs)}
                >
                  {filter.label}
                </Button>
              ))}
            </Group>
          </Group>

          <Text size="xs" c="dimmed">
            Showing newest 20 events from the last {EVENT_FILTERS.find((f) => f.valueMs === eventFilterMs)?.label}{" "}
            (derived from the last 200 audit events).
          </Text>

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
              {filteredEvents.length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={4}>
                    <Text c="dimmed" size="sm">
                      No events in selected window.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : (
                filteredEvents.map((event) => (
                  <Table.Tr key={event.id}>
                    <Table.Td>{new Date(event.created_at).toLocaleString()}</Table.Td>
                    <Table.Td>{event.actor}</Table.Td>
                    <Table.Td>
                      <Badge variant="light">{event.action}</Badge>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{event.subject ?? "—"}</Text>
                    </Table.Td>
                  </Table.Tr>
                ))
              )}
            </Table.Tbody>
          </Table>
        </Stack>
      </Card>

      {devicesQ.data?.items ? null : (
        <Code block>
          Device health data missing; check API permissions or device metadata support.
        </Code>
      )}
    </Stack>
  );
}
