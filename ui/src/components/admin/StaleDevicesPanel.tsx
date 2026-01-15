import { useMemo, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Code,
  CopyButton,
  Drawer,
  Group,
  Loader,
  NumberInput,
  Paper,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { showNotification } from "@mantine/notifications";
import { useQuery } from "@tanstack/react-query";
import { fetchDevicesWithFallback } from "../../lib/api";
import * as adminApi from "../../lib/adminApi";
import type { DeviceSummary } from "../../lib/adminTypes";
import ConfirmDangerModal from "./ConfirmDangerModal";

type StaleDevicesPanelProps = {
  tenantId: string | null;
};

function parseDate(value?: string | null): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

function getLastSeen(device: DeviceSummary): number | null {
  return (
    parseDate(device.last_check_in_at) ??
    parseDate(device.last_seen_at) ??
    parseDate(device.health?.last_check_in_at) ??
    parseDate(device.updated_at) ??
    null
  );
}

export default function StaleDevicesPanel({ tenantId }: StaleDevicesPanelProps) {
  const [thresholdDays, setThresholdDays] = useState<number | "">(14);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [deactivationSupported, setDeactivationSupported] = useState(true);

  const devicesQ = useQuery({
    queryKey: ["admin", "staleDevices", tenantId],
    queryFn: () => fetchDevicesWithFallback({ limit: 200 }),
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

  const thresholdMs =
    typeof thresholdDays === "number" ? thresholdDays * 24 * 60 * 60 * 1000 : 14 * 24 * 60 * 60 * 1000;
  const cutoff = Date.now() - thresholdMs;

  const staleDevices = useMemo(() => {
    const items = (devicesQ.data?.items ?? []) as DeviceSummary[];
    return items
      .map((device) => ({
        device,
        lastSeen: getLastSeen(device),
      }))
      .filter(({ lastSeen }) => !lastSeen || lastSeen <= cutoff);
  }, [devicesQ.data, cutoff]);

  const selectedList = Array.from(selectedIds);

  const exportPayload = useMemo(() => {
    return selectedList.length > 0 ? selectedList.join("\n") : staleDevices.map(({ device }) => device.id).join("\n");
  }, [selectedList, staleDevices]);

  const toggleAll = (checked: boolean) => {
    if (!checked) {
      setSelectedIds(new Set());
      return;
    }
    const next = new Set(staleDevices.map(({ device }) => device.id));
    setSelectedIds(next);
  };

  const handleDeactivate = async () => {
    if (!tenantId) return;
    const targetIds = selectedList.length > 0 ? selectedList : staleDevices.map(({ device }) => device.id);
    if (targetIds.length === 0) return;
    try {
      await Promise.all(targetIds.map((deviceId) => adminApi.deactivateDevice(deviceId)));
      showNotification({ title: "Devices deactivated", message: `${targetIds.length} device(s) updated.`, color: "green" });
      setSelectedIds(new Set());
    } catch (err) {
      if (typeof err === "object" && err && "status" in err) {
        const apiErr = err as { status?: number };
        if (apiErr.status === 404 || apiErr.status === 405) {
          setDeactivationSupported(false);
        }
      }
      showNotification({
        title: "Deactivate failed",
        message: adminApi.formatAdminError(err),
        color: "red",
      });
    } finally {
      setConfirmOpen(false);
    }
  };

  return (
    <Stack gap="md">
      <Group justify="space-between" align="center">
        <Title order={4}>Stale devices</Title>
        {devicesQ.isFetching && <Loader size="xs" />}
      </Group>

      {devicesQ.isError && (
        <Alert title="Failed to load devices" color="red">
          {adminApi.formatAdminError(devicesQ.error)}
        </Alert>
      )}

      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Group align="flex-end" wrap="wrap">
            <NumberInput
              label="Stale threshold (days)"
              value={thresholdDays}
              onChange={(v) => setThresholdDays(typeof v === "number" ? v : "")}
              min={1}
              w={200}
            />
            <Button
              color="red"
              disabled={!deactivationSupported || staleDevices.length === 0}
              onClick={() => setConfirmOpen(true)}
            >
              Deactivate devices
            </Button>
            <CopyButton value={exportPayload}>
              {({ copied, copy }) => (
                <Button variant="light" onClick={copy} disabled={staleDevices.length === 0}>
                  {copied ? "Copied list" : "Export list"}
                </Button>
              )}
            </CopyButton>
            <Button variant="default" onClick={() => setDrawerOpen(true)} disabled={staleDevices.length === 0}>
              Preview list
            </Button>
          </Group>

          {!deactivationSupported && (
            <Alert color="yellow" title="Not supported by API yet">
              Device deactivation is unavailable on this server. Export the list for offline handling.
            </Alert>
          )}

          <Text size="xs" c="dimmed">
            Derived from last {(devicesQ.data?.items ?? []).length} devices.
          </Text>
        </Stack>
      </Paper>

      <Paper p="md" withBorder>
        <Table striped highlightOnHover withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>
                <Button size="xs" variant="light" onClick={() => toggleAll(selectedIds.size !== staleDevices.length)}>
                  {selectedIds.size === staleDevices.length ? "Clear" : "Select all"}
                </Button>
              </Table.Th>
              <Table.Th>Device</Table.Th>
              <Table.Th>Last seen</Table.Th>
              <Table.Th>Status</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {staleDevices.length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={4}>
                  <Text size="sm" c="dimmed">
                    No stale devices found with current threshold.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              staleDevices.map(({ device, lastSeen }) => (
                <Table.Tr key={device.id}>
                  <Table.Td>
                    <Button
                      size="xs"
                      variant={selectedIds.has(device.id) ? "filled" : "light"}
                      onClick={() => {
                        const next = new Set(selectedIds);
                        if (next.has(device.id)) next.delete(device.id);
                        else next.add(device.id);
                        setSelectedIds(next);
                      }}
                    >
                      {selectedIds.has(device.id) ? "Selected" : "Select"}
                    </Button>
                  </Table.Td>
                  <Table.Td>{device.hostname ?? device.id}</Table.Td>
                  <Table.Td>{lastSeen ? new Date(lastSeen).toLocaleString() : "unknown"}</Table.Td>
                  <Table.Td>
                    <Badge variant="light">{device.status ?? "unknown"}</Badge>
                  </Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <ConfirmDangerModal
        opened={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={handleDeactivate}
        title="Deactivate stale devices"
        description="This will deactivate the selected (or all stale) devices. Type the tenant id to confirm."
        confirmValue={tenantId}
        confirmLabel="Type tenant id"
        confirmButtonLabel="Deactivate"
      />

      <Drawer opened={drawerOpen} onClose={() => setDrawerOpen(false)} title="Stale device export" position="right">
        <Text size="sm" mb="sm">
          Export payload (one device id per line).
        </Text>
        <Code block>{exportPayload || "No devices selected."}</Code>
      </Drawer>
    </Stack>
  );
}
