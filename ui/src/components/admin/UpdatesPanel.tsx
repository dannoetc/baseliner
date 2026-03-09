import { useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Group,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { showNotification } from "@mantine/notifications";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";

type UpdatesPanelProps = {
  tenantId: string | null;
};

export default function UpdatesPanel({ tenantId }: UpdatesPanelProps) {
  const qc = useQueryClient();
  const [approvalScopeType, setApprovalScopeType] = useState<"tenant" | "device" | "group">("tenant");
  const [approvalScopeId, setApprovalScopeId] = useState("");
  const [approvalStatus, setApprovalStatus] = useState<"approved" | "paused">("approved");
  const [approvalReason, setApprovalReason] = useState("");
  const [useWinget, setUseWinget] = useState(true);
  const [useWindowsUpdate, setUseWindowsUpdate] = useState(true);
  const [useSecurity, setUseSecurity] = useState(true);
  const [useQuality, setUseQuality] = useState(true);

  const summaryQ = useQuery({
    queryKey: ["admin", "updates", "summary", tenantId],
    queryFn: () => adminApi.getUpdatesSummary(tenantId!),
    enabled: !!tenantId,
  });
  const approvalsQ = useQuery({
    queryKey: ["admin", "updates", "approvals", tenantId],
    queryFn: () => adminApi.listUpdateApprovals(tenantId!),
    enabled: !!tenantId,
  });
  const offersQ = useQuery({
    queryKey: ["admin", "updates", "offers", tenantId],
    queryFn: () => adminApi.listUpdateOffers(tenantId!, { limit: 100 }),
    enabled: !!tenantId,
  });
  const historyQ = useQuery({
    queryKey: ["admin", "updates", "history", tenantId],
    queryFn: () => adminApi.listUpdateHistory(tenantId!, { limit: 30 }),
    enabled: !!tenantId,
  });

  const selectedSources = [
    ...(useWinget ? (["winget"] as const) : []),
    ...(useWindowsUpdate ? (["windows_update"] as const) : []),
  ];
  const selectedClasses = [
    ...(useSecurity ? (["security"] as const) : []),
    ...(useQuality ? (["quality"] as const) : []),
  ];

  const invalidate = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["admin", "updates", "summary", tenantId] }),
      qc.invalidateQueries({ queryKey: ["admin", "updates", "approvals", tenantId] }),
      qc.invalidateQueries({ queryKey: ["admin", "updates", "offers", tenantId] }),
      qc.invalidateQueries({ queryKey: ["admin", "updates", "history", tenantId] }),
      qc.invalidateQueries({ queryKey: ["admin", "integrations", "insights", tenantId] }),
    ]);
  };

  const approvalM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error("Tenant is required");
      return adminApi.putUpdateApproval(tenantId, {
        scope_type: approvalScopeType,
        scope_id: approvalScopeType === "tenant" ? null : (approvalScopeId.trim() || null),
        status: approvalStatus,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: "defer",
        approval_required: true,
        reason: approvalReason.trim() || null,
      });
    },
    onSuccess: async () => {
      await invalidate();
      showNotification({
        title: "Update approval saved",
        message: "Scheduled update behavior has been updated.",
        color: "green",
      });
    },
    onError: (err) => {
      showNotification({
        title: "Failed to save approval",
        message: adminApi.formatAdminError(err),
        color: "red",
      });
    },
  });

  const scanM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error("Tenant is required");
      return adminApi.queueUpdateScan(tenantId, {
        scope_type: "tenant",
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: "defer",
      });
    },
    onSuccess: async (res) => {
      await invalidate();
      showNotification({
        title: "Update scan queued",
        message: `Queued scan for ${res.queued_count} device(s).`,
        color: "green",
      });
    },
    onError: (err) => {
      showNotification({
        title: "Failed to queue scan",
        message: adminApi.formatAdminError(err),
        color: "red",
      });
    },
  });

  const installM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error("Tenant is required");
      return adminApi.queueUpdateInstall(tenantId, {
        scope_type: "tenant",
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: "defer",
      });
    },
    onSuccess: async (res) => {
      await invalidate();
      showNotification({
        title: "Update install queued",
        message: `Queued install for ${res.queued_count} device(s).`,
        color: "green",
      });
    },
    onError: (err) => {
      showNotification({
        title: "Failed to queue install",
        message: adminApi.formatAdminError(err),
        color: "red",
      });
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
        <Group justify="space-between" align="flex-start">
          <div>
            <Title order={4}>Updates</Title>
            <Text c="dimmed">
              Approval-gated update control across local winget, local Windows Update, and Intune reporting.
            </Text>
          </div>
          <Group>
            <Button variant="light" onClick={() => scanM.mutate()} loading={scanM.isPending}>
              Queue scan
            </Button>
            <Button color="orange" onClick={() => installM.mutate()} loading={installM.isPending}>
              Queue install
            </Button>
          </Group>
        </Group>

        <SimpleGrid cols={{ base: 2, md: 4 }} mt="md">
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">Available updates</Text>
            <Text fw={700} size="xl">{summaryQ.data?.total_available ?? "—"}</Text>
          </Paper>
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">Winget / Windows Update</Text>
            <Text fw={700} size="xl">
              {(summaryQ.data?.winget_available ?? 0)} / {(summaryQ.data?.windows_update_available ?? 0)}
            </Text>
          </Paper>
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">Approved / Paused scopes</Text>
            <Text fw={700} size="xl">
              {(summaryQ.data?.approved_scopes ?? 0)} / {(summaryQ.data?.paused_scopes ?? 0)}
            </Text>
          </Paper>
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">Intune update insights</Text>
            <Text fw={700} size="xl">{summaryQ.data?.intune_open_insights ?? "—"}</Text>
          </Paper>
        </SimpleGrid>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Approval policy</Title>
        <Text c="dimmed" size="sm" mb="sm">
          Scheduled installs require an approved scope. Manual installs remain available.
        </Text>
        <Group align="flex-end" wrap="wrap">
          <Select
            label="Scope"
            data={[
              { value: "tenant", label: "Tenant" },
              { value: "device", label: "Device" },
              { value: "group", label: "Group" },
            ]}
            value={approvalScopeType}
            onChange={(value) => setApprovalScopeType((value as "tenant" | "device" | "group") || "tenant")}
            w={140}
          />
          <TextInput
            label="Scope ID"
            placeholder={approvalScopeType === "tenant" ? "Not required" : "UUID"}
            value={approvalScopeId}
            onChange={(e) => setApprovalScopeId(e.currentTarget.value)}
            disabled={approvalScopeType === "tenant"}
            w={260}
          />
          <Select
            label="Status"
            data={[
              { value: "approved", label: "Approved" },
              { value: "paused", label: "Paused" },
            ]}
            value={approvalStatus}
            onChange={(value) => setApprovalStatus((value as "approved" | "paused") || "approved")}
            w={140}
          />
          <TextInput
            label="Reason"
            placeholder="Optional operator note"
            value={approvalReason}
            onChange={(e) => setApprovalReason(e.currentTarget.value)}
            w={260}
          />
          <Button onClick={() => approvalM.mutate()} loading={approvalM.isPending}>
            Save policy
          </Button>
        </Group>
        <Group mt="sm">
          <Checkbox label="Winget" checked={useWinget} onChange={(e) => setUseWinget(e.currentTarget.checked)} />
          <Checkbox
            label="Windows Update"
            checked={useWindowsUpdate}
            onChange={(e) => setUseWindowsUpdate(e.currentTarget.checked)}
          />
          <Checkbox
            label="Security updates"
            checked={useSecurity}
            onChange={(e) => setUseSecurity(e.currentTarget.checked)}
          />
          <Checkbox label="Quality updates" checked={useQuality} onChange={(e) => setUseQuality(e.currentTarget.checked)} />
        </Group>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Current approvals</Title>
        <Table withTableBorder mt="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Scope</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Sources</Table.Th>
              <Table.Th>Classes</Table.Th>
              <Table.Th>Updated</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(approvalsQ.data ?? []).length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={5}><Text size="sm" c="dimmed">No update approvals recorded yet.</Text></Table.Td>
              </Table.Tr>
            ) : (
              (approvalsQ.data ?? []).map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{row.scope_type}{row.scope_id ? `:${row.scope_id}` : ""}</Table.Td>
                  <Table.Td><Badge color={row.status === "approved" ? "green" : "orange"}>{row.status}</Badge></Table.Td>
                  <Table.Td>{row.sources.join(", ")}</Table.Td>
                  <Table.Td>{row.windows_classifications.join(", ")}</Table.Td>
                  <Table.Td>{new Date(row.updated_at).toLocaleString()}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Detected update offers</Title>
        <Table withTableBorder mt="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Source</Table.Th>
              <Table.Th>Title</Table.Th>
              <Table.Th>Version</Table.Th>
              <Table.Th>Classification</Table.Th>
              <Table.Th>Reboot</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(offersQ.data ?? []).length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={5}><Text size="sm" c="dimmed">No detected updates yet. Queue a scan to populate this view.</Text></Table.Td>
              </Table.Tr>
            ) : (
              (offersQ.data ?? []).map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{row.source}</Table.Td>
                  <Table.Td>{row.title}</Table.Td>
                  <Table.Td>{row.available_version || row.current_version || "—"}</Table.Td>
                  <Table.Td>{row.classification || "—"}</Table.Td>
                  <Table.Td>{row.reboot_required ? "Yes" : "No"}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Recent update commands</Title>
        <Table withTableBorder mt="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Device</Table.Th>
              <Table.Th>Action</Table.Th>
              <Table.Th>Trigger</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Created</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(historyQ.data ?? []).length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={5}><Text size="sm" c="dimmed">No update command history yet.</Text></Table.Td>
              </Table.Tr>
            ) : (
              (historyQ.data ?? []).map((row) => (
                <Table.Tr key={row.command_id}>
                  <Table.Td>{row.device_hostname || row.device_id}</Table.Td>
                  <Table.Td>{row.action}</Table.Td>
                  <Table.Td>{row.trigger}</Table.Td>
                  <Table.Td><Badge color={row.status === "succeeded" ? "green" : row.status === "failed" ? "red" : "blue"}>{row.status}</Badge></Table.Td>
                  <Table.Td>{new Date(row.created_at).toLocaleString()}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>
    </Stack>
  );
}
