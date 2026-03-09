import { useMemo, useState } from "react";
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

type UpdateScopeType = "tenant" | "device" | "group";
type UpdateSource = "winget" | "windows_update";
type UpdateClass = "security" | "quality";
type RebootPolicy = "defer" | "allow";

type UpdatesPanelProps = {
  tenantId: string | null;
};

function prettySource(source: string) {
  if (source === "windows_update") return "Windows Update";
  if (source === "winget") return "winget";
  return source;
}

function prettyScope(scopeType: string, scopeId?: string | null) {
  if (!scopeId) return scopeType;
  return `${scopeType}:${scopeId}`;
}

function historyBadgeColor(status: string) {
  if (status === "succeeded") return "green";
  if (status === "failed") return "red";
  if (status === "pending" || status === "leased") return "blue";
  return "gray";
}

export default function UpdatesPanel({ tenantId }: UpdatesPanelProps) {
  const qc = useQueryClient();
  const [approvalScopeType, setApprovalScopeType] = useState<UpdateScopeType>("tenant");
  const [approvalScopeId, setApprovalScopeId] = useState("");
  const [approvalStatus, setApprovalStatus] = useState<"approved" | "paused">("approved");
  const [approvalReason, setApprovalReason] = useState("");
  const [manualScopeType, setManualScopeType] = useState<UpdateScopeType>("tenant");
  const [manualScopeId, setManualScopeId] = useState("");
  const [manualReason, setManualReason] = useState("");
  const [rebootPolicy, setRebootPolicy] = useState<RebootPolicy>("defer");
  const [offerDeviceId, setOfferDeviceId] = useState("");
  const [offerSourceFilter, setOfferSourceFilter] = useState<"all" | UpdateSource>("all");
  const [historyStatusFilter, setHistoryStatusFilter] = useState<
    "all" | "pending" | "leased" | "succeeded" | "failed"
  >("all");
  const [useWinget, setUseWinget] = useState(true);
  const [useWindowsUpdate, setUseWindowsUpdate] = useState(true);
  const [useSecurity, setUseSecurity] = useState(true);
  const [useQuality, setUseQuality] = useState(true);

  const selectedSources = [
    ...(useWinget ? (["winget"] as const) : []),
    ...(useWindowsUpdate ? (["windows_update"] as const) : []),
  ];
  const selectedClasses = [
    ...(useSecurity ? (["security"] as const) : []),
    ...(useQuality ? (["quality"] as const) : []),
  ];
  const manualScopeIdValue =
    manualScopeType === "tenant" ? null : manualScopeId.trim() || null;
  const approvalScopeIdValue =
    approvalScopeType === "tenant" ? null : approvalScopeId.trim() || null;
  const actionDisabled = selectedSources.length === 0 || selectedClasses.length === 0;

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
    queryKey: [
      "admin",
      "updates",
      "offers",
      tenantId,
      offerDeviceId.trim(),
      offerSourceFilter,
    ],
    queryFn: () =>
      adminApi.listUpdateOffers(tenantId!, {
        device_id: offerDeviceId.trim() || null,
        source: offerSourceFilter === "all" ? null : offerSourceFilter,
        limit: 150,
      }),
    enabled: !!tenantId,
  });
  const historyQ = useQuery({
    queryKey: ["admin", "updates", "history", tenantId],
    queryFn: () => adminApi.listUpdateHistory(tenantId!, { limit: 50 }),
    enabled: !!tenantId,
  });

  const filteredHistory = useMemo(() => {
    const rows = historyQ.data ?? [];
    if (historyStatusFilter === "all") return rows;
    return rows.filter((row) => row.status === historyStatusFilter);
  }, [historyQ.data, historyStatusFilter]);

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
        scope_id: approvalScopeIdValue,
        status: approvalStatus,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: rebootPolicy,
        approval_required: true,
        reason: approvalReason.trim() || null,
      });
    },
    onSuccess: async () => {
      await invalidate();
      showNotification({
        title: "Update policy saved",
        message: "Scheduled update preferences and approval state were updated.",
        color: "green",
      });
    },
    onError: (err) => {
      showNotification({
        title: "Failed to save policy",
        message: adminApi.formatAdminError(err),
        color: "red",
      });
    },
  });

  const scanM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error("Tenant is required");
      return adminApi.queueUpdateScan(tenantId, {
        scope_type: manualScopeType,
        scope_id: manualScopeIdValue,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: rebootPolicy,
        reason: manualReason.trim() || null,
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
        scope_type: manualScopeType,
        scope_id: manualScopeIdValue,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: rebootPolicy,
        reason: manualReason.trim() || null,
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
              Configure tenant or scoped update preferences, then trigger scans or installs with
              the same source and reboot rules the scheduler will use.
            </Text>
          </div>
          <Badge size="lg" color="gray" variant="light">
            Sources: {selectedSources.length} · Classes: {selectedClasses.length}
          </Badge>
        </Group>

        <SimpleGrid cols={{ base: 2, md: 4 }} mt="md">
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">
              Available updates
            </Text>
            <Text fw={700} size="xl">
              {summaryQ.data?.total_available ?? "—"}
            </Text>
          </Paper>
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">
              winget / Windows Update
            </Text>
            <Text fw={700} size="xl">
              {(summaryQ.data?.winget_available ?? 0)} /{" "}
              {(summaryQ.data?.windows_update_available ?? 0)}
            </Text>
          </Paper>
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">
              Approved / Paused scopes
            </Text>
            <Text fw={700} size="xl">
              {(summaryQ.data?.approved_scopes ?? 0)} /{" "}
              {(summaryQ.data?.paused_scopes ?? 0)}
            </Text>
          </Paper>
          <Paper withBorder p="sm">
            <Text size="xs" c="dimmed">
              Reboot-required devices
            </Text>
            <Text fw={700} size="xl">
              {summaryQ.data?.reboot_required_devices ?? "—"}
            </Text>
          </Paper>
        </SimpleGrid>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Targeting defaults</Title>
        <Text c="dimmed" size="sm" mb="sm">
          These source, classification, and reboot settings are reused for manual actions and
          approval policies.
        </Text>
        <Group align="flex-end" wrap="wrap">
          <Select
            label="Reboot policy"
            data={[
              { value: "defer", label: "Defer reboot" },
              { value: "allow", label: "Allow reboot" },
            ]}
            value={rebootPolicy}
            onChange={(value) =>
              setRebootPolicy((value as RebootPolicy | null) ?? "defer")
            }
            w={180}
          />
          <Checkbox
            label="winget"
            checked={useWinget}
            onChange={(e) => setUseWinget(e.currentTarget.checked)}
          />
          <Checkbox
            label="Windows Update"
            checked={useWindowsUpdate}
            onChange={(e) => setUseWindowsUpdate(e.currentTarget.checked)}
          />
          <Checkbox
            label="Security"
            checked={useSecurity}
            onChange={(e) => setUseSecurity(e.currentTarget.checked)}
          />
          <Checkbox
            label="Quality"
            checked={useQuality}
            onChange={(e) => setUseQuality(e.currentTarget.checked)}
          />
        </Group>
        {actionDisabled ? (
          <Alert color="yellow" mt="sm" title="Selection required">
            Choose at least one update source and one Windows Update classification before queuing
            actions or saving policy.
          </Alert>
        ) : null}
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Manual actions</Title>
        <Text c="dimmed" size="sm" mb="sm">
          Run an immediate scan or install against the whole tenant, a specific device, or a
          device group.
        </Text>
        <Group align="flex-end" wrap="wrap">
          <Select
            label="Scope"
            data={[
              { value: "tenant", label: "Tenant" },
              { value: "device", label: "Device" },
              { value: "group", label: "Group" },
            ]}
            value={manualScopeType}
            onChange={(value) =>
              setManualScopeType((value as UpdateScopeType | null) ?? "tenant")
            }
            w={140}
          />
          <TextInput
            label="Scope ID"
            placeholder={manualScopeType === "tenant" ? "Not required" : "UUID"}
            value={manualScopeId}
            onChange={(e) => setManualScopeId(e.currentTarget.value)}
            disabled={manualScopeType === "tenant"}
            w={260}
          />
          <TextInput
            label="Reason"
            placeholder="Optional operator note"
            value={manualReason}
            onChange={(e) => setManualReason(e.currentTarget.value)}
            w={300}
          />
          <Button
            variant="light"
            onClick={() => scanM.mutate()}
            loading={scanM.isPending}
            disabled={actionDisabled}
          >
            Queue scan
          </Button>
          <Button
            color="orange"
            onClick={() => installM.mutate()}
            loading={installM.isPending}
            disabled={actionDisabled}
          >
            Queue install
          </Button>
        </Group>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Approval policy</Title>
        <Text c="dimmed" size="sm" mb="sm">
          Scheduled installs require an approved scope. Use device or group overrides when one
          slice of the fleet needs different treatment.
        </Text>
        <Group align="flex-end" wrap="wrap">
          <Select
            label="Scope"
            data={[
              { value: "tenant", label: "Tenant default" },
              { value: "device", label: "Device override" },
              { value: "group", label: "Group override" },
            ]}
            value={approvalScopeType}
            onChange={(value) =>
              setApprovalScopeType((value as UpdateScopeType | null) ?? "tenant")
            }
            w={160}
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
            onChange={(value) =>
              setApprovalStatus((value as "approved" | "paused" | null) ?? "approved")
            }
            w={140}
          />
          <TextInput
            label="Reason"
            placeholder="Why this scope is approved or paused"
            value={approvalReason}
            onChange={(e) => setApprovalReason(e.currentTarget.value)}
            w={320}
          />
          <Button
            onClick={() => approvalM.mutate()}
            loading={approvalM.isPending}
            disabled={actionDisabled}
          >
            Save policy
          </Button>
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
              <Table.Th>Reboot</Table.Th>
              <Table.Th>Reason</Table.Th>
              <Table.Th>Updated</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(approvalsQ.data ?? []).length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={7}>
                  <Text size="sm" c="dimmed">
                    No update approvals recorded yet.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              (approvalsQ.data ?? []).map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{prettyScope(row.scope_type, row.scope_id)}</Table.Td>
                  <Table.Td>
                    <Badge color={row.status === "approved" ? "green" : "orange"}>
                      {row.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{row.sources.map(prettySource).join(", ")}</Table.Td>
                  <Table.Td>{row.windows_classifications.join(", ")}</Table.Td>
                  <Table.Td>{row.reboot_policy}</Table.Td>
                  <Table.Td>{row.reason || "—"}</Table.Td>
                  <Table.Td>{new Date(row.updated_at).toLocaleString()}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" align="flex-end" mb="sm">
          <div>
            <Title order={5}>Detected update offers</Title>
            <Text c="dimmed" size="sm">
              Filter by source or device to inspect the exact update inventory returned by the last
              scan.
            </Text>
          </div>
          <Group align="flex-end">
            <TextInput
              label="Device ID"
              placeholder="Optional UUID"
              value={offerDeviceId}
              onChange={(e) => setOfferDeviceId(e.currentTarget.value)}
              w={260}
            />
            <Select
              label="Source"
              value={offerSourceFilter}
              onChange={(value) =>
                setOfferSourceFilter((value as "all" | UpdateSource | null) ?? "all")
              }
              data={[
                { value: "all", label: "All sources" },
                { value: "winget", label: "winget" },
                { value: "windows_update", label: "Windows Update" },
              ]}
              w={180}
            />
          </Group>
        </Group>
        <Table withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Device</Table.Th>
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
                <Table.Td colSpan={6}>
                  <Text size="sm" c="dimmed">
                    No detected updates yet. Queue a scan to populate this view.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              (offersQ.data ?? []).map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{row.device_id}</Table.Td>
                  <Table.Td>{prettySource(row.source)}</Table.Td>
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
        <Group justify="space-between" align="flex-end" mb="sm">
          <div>
            <Title order={5}>Recent update commands</Title>
            <Text c="dimmed" size="sm">
              Watch update runs move from pending to execution and filter down to failures when
              validating new agent behavior.
            </Text>
          </div>
          <Select
            label="Status"
            value={historyStatusFilter}
            onChange={(value) =>
              setHistoryStatusFilter(
                (value as "all" | "pending" | "leased" | "succeeded" | "failed" | null) ??
                  "all"
              )
            }
            data={[
              { value: "all", label: "All statuses" },
              { value: "pending", label: "Pending" },
              { value: "leased", label: "Leased" },
              { value: "succeeded", label: "Succeeded" },
              { value: "failed", label: "Failed" },
            ]}
            w={180}
          />
        </Group>
        <Table withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Device</Table.Th>
              <Table.Th>Action</Table.Th>
              <Table.Th>Trigger</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Created</Table.Th>
              <Table.Th>Error</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {filteredHistory.length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={6}>
                  <Text size="sm" c="dimmed">
                    No update command history matches the current filter.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              filteredHistory.map((row) => (
                <Table.Tr key={row.command_id}>
                  <Table.Td>{row.device_hostname || row.device_id}</Table.Td>
                  <Table.Td>{row.action}</Table.Td>
                  <Table.Td>{row.trigger}</Table.Td>
                  <Table.Td>
                    <Badge color={historyBadgeColor(row.status)}>{row.status}</Badge>
                  </Table.Td>
                  <Table.Td>{new Date(row.created_at).toLocaleString()}</Table.Td>
                  <Table.Td>{row.error ? row.error.slice(0, 120) : "—"}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>
    </Stack>
  );
}
