import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Code,
  Divider,
  Group,
  NumberInput,
  Paper,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { showNotification } from "@mantine/notifications";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import type { MaintenanceRunRecord } from "../../lib/adminTypes";
import ConfirmDangerModal from "./ConfirmDangerModal";
import UpdatesPanel from "./UpdatesPanel";

type MaintenancePanelProps = {
  tenantId: string | null;
};

const STORAGE_PREFIX = "baseliner:admin:maintenanceRuns:";

function loadRuns(tenantId: string): MaintenanceRunRecord[] {
  const raw = localStorage.getItem(`${STORAGE_PREFIX}${tenantId}`);
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw) as MaintenanceRunRecord[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveRuns(tenantId: string, runs: MaintenanceRunRecord[]) {
  localStorage.setItem(`${STORAGE_PREFIX}${tenantId}`, JSON.stringify(runs.slice(0, 20)));
}

export default function MaintenancePanel({ tenantId }: MaintenancePanelProps) {
  const queryClient = useQueryClient();
  const [keepDays, setKeepDays] = useState<number | "">(30);
  const [keepRunsPerDevice, setKeepRunsPerDevice] = useState<number | "">(10);
  const [lastResult, setLastResult] = useState<adminApi.PruneResponse | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [runs, setRuns] = useState<MaintenanceRunRecord[]>([]);
  const [windows, setWindows] = useState<adminApi.AutomationWindowRecord[]>([]);
  const [schedules, setSchedules] = useState<adminApi.AutomationScheduleRecord[]>([]);
  const [windowScopeType, setWindowScopeType] = useState<"tenant" | "device" | "group">("tenant");
  const [windowScopeId, setWindowScopeId] = useState("");
  const [windowReason, setWindowReason] = useState("");
  const [windowDurationHours, setWindowDurationHours] = useState<number | "">(2);
  const [scheduleName, setScheduleName] = useState("Nightly remediation");
  const [scheduleScopeType, setScheduleScopeType] = useState<"tenant" | "device" | "group">("tenant");
  const [scheduleScopeId, setScheduleScopeId] = useState("");
  const [scheduleActionType, setScheduleActionType] = useState<
    "trigger_run" | "run_library_script" | "playbook_scan" | "update_scan" | "update_install"
  >("trigger_run");
  const [scheduleIntervalSeconds, setScheduleIntervalSeconds] = useState<number | "">(3600);
  const [scheduleRebootPolicy, setScheduleRebootPolicy] = useState<"defer" | "allow">("defer");
  const [scheduleUseWinget, setScheduleUseWinget] = useState(true);
  const [scheduleUseWindowsUpdate, setScheduleUseWindowsUpdate] = useState(true);
  const [scheduleUseSecurity, setScheduleUseSecurity] = useState(true);
  const [scheduleUseQuality, setScheduleUseQuality] = useState(true);

  useEffect(() => {
    if (!tenantId) return;
    setRuns(loadRuns(tenantId));
  }, [tenantId]);

  const refreshAutomation = async () => {
    if (!tenantId) return;
    try {
      const [windowRows, scheduleRows] = await Promise.all([
        adminApi.listAutomationWindows(tenantId),
        adminApi.listAutomationSchedules(tenantId),
      ]);
      setWindows(windowRows);
      setSchedules(scheduleRows);
    } catch (err) {
      showNotification({
        title: "Unable to load automation data",
        message: adminApi.formatAdminError(err),
        color: "red",
      });
    }
  };

  useEffect(() => {
    void refreshAutomation();
  }, [tenantId]);

  const pruneM = useMutation({
    mutationFn: (dryRun: boolean) =>
      adminApi.pruneTenant(tenantId!, {
        keep_days: typeof keepDays === "number" ? keepDays : 30,
        keep_runs_per_device: typeof keepRunsPerDevice === "number" ? keepRunsPerDevice : 10,
        dry_run: dryRun,
      }),
    onSuccess: async (res, dryRun) => {
      setLastResult(res);
      const record: MaintenanceRunRecord = {
        id: `${Date.now()}`,
        executed_at: new Date().toISOString(),
        dry_run: dryRun,
        keep_days: typeof keepDays === "number" ? keepDays : 30,
        keep_runs_per_device: typeof keepRunsPerDevice === "number" ? keepRunsPerDevice : 10,
        result: res,
      };
      if (tenantId) {
        const next = [record, ...runs];
        setRuns(next);
        saveRuns(tenantId, next);
      }
      await queryClient.invalidateQueries({ queryKey: ["admin", "audit", tenantId] });
      showNotification({
        title: dryRun ? "Dry-run complete" : "Prune complete",
        message: dryRun ? "Review estimated deletions before running the real prune." : "Data prune finished.",
        color: dryRun ? "blue" : "green",
      });
    },
    onError: (err) => {
      showNotification({ title: "Prune failed", message: adminApi.formatAdminError(err), color: "red" });
    },
  });

  const estimatedDeletions = useMemo(() => {
    if (!lastResult?.dry_run) return null;
    return {
      runs: lastResult.counts?.runs ?? 0,
      runItems: lastResult.counts?.run_items ?? 0,
      logEvents: lastResult.counts?.log_events ?? 0,
    };
  }, [lastResult]);

  const scheduleSources = [
    ...(scheduleUseWinget ? (["winget"] as const) : []),
    ...(scheduleUseWindowsUpdate ? (["windows_update"] as const) : []),
  ];
  const scheduleClasses = [
    ...(scheduleUseSecurity ? (["security"] as const) : []),
    ...(scheduleUseQuality ? (["quality"] as const) : []),
  ];
  const isUpdateSchedule = scheduleActionType === "update_scan" || scheduleActionType === "update_install";
  const schedulePayloadPreview = useMemo(() => {
    if (!isUpdateSchedule) return {};
    return {
      sources: scheduleSources,
      windows_classifications: scheduleClasses,
      reboot_policy: scheduleRebootPolicy,
    };
  }, [isUpdateSchedule, scheduleClasses, scheduleRebootPolicy, scheduleSources]);

  const createWindowM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error("Tenant is required");
      const now = new Date();
      const durationHours = typeof windowDurationHours === "number" ? windowDurationHours : 2;
      const ends = new Date(now.getTime() + Math.max(1, durationHours) * 3600 * 1000);
      return adminApi.createAutomationWindow(tenantId, {
        scope_type: windowScopeType,
        scope_id: windowScopeType === "tenant" ? null : (windowScopeId.trim() || null),
        mode: "audit_window",
        starts_at: now.toISOString(),
        ends_at: ends.toISOString(),
        reason: windowReason.trim() || null,
        is_active: true,
      });
    },
    onSuccess: async () => {
      showNotification({ title: "Window created", message: "Audit window is active.", color: "green" });
      setWindowReason("");
      await refreshAutomation();
    },
    onError: (err) => {
      showNotification({ title: "Failed to create window", message: adminApi.formatAdminError(err), color: "red" });
    },
  });

  const createScheduleM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error("Tenant is required");
      return adminApi.createAutomationSchedule(tenantId, {
        name: scheduleName.trim() || "Automation schedule",
        action_type: scheduleActionType,
        scope_type: scheduleScopeType,
        scope_id: scheduleScopeType === "tenant" ? null : (scheduleScopeId.trim() || null),
        interval_seconds: typeof scheduleIntervalSeconds === "number" ? scheduleIntervalSeconds : 3600,
        payload_json: isUpdateSchedule ? schedulePayloadPreview : {},
      });
    },
    onSuccess: async () => {
      showNotification({ title: "Schedule created", message: "Automation schedule added.", color: "green" });
      await refreshAutomation();
    },
    onError: (err) => {
      showNotification({ title: "Failed to create schedule", message: adminApi.formatAdminError(err), color: "red" });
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
        <Title order={4}>Maintenance</Title>
        <Text c="dimmed" mb="sm">
          Start with a dry run to estimate deletions before running real prune.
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
          <Button onClick={() => pruneM.mutate(true)} disabled={pruneM.isPending}>
            {pruneM.isPending ? "Running…" : "Run dry prune"}
          </Button>
          <Button
            color="red"
            variant="light"
            onClick={() => setConfirmOpen(true)}
            disabled={!lastResult?.dry_run || pruneM.isPending}
          >
            Run prune (delete)
          </Button>
        </Group>

        {pruneM.isError && (
          <Alert mt="sm" title="Prune failed" color="red">
            {adminApi.formatAdminError(pruneM.error)}
          </Alert>
        )}

        {estimatedDeletions && (
          <Alert mt="sm" title="Estimated deletions (dry run)" color="blue">
            <Code block>{JSON.stringify(estimatedDeletions, null, 2)}</Code>
          </Alert>
        )}
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Recent maintenance runs</Title>
        <Table striped highlightOnHover withTableBorder mt="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Time</Table.Th>
              <Table.Th>Dry run</Table.Th>
              <Table.Th>Keep days</Table.Th>
              <Table.Th>Keep runs/device</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {runs.length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={4}>
                  <Text size="sm" c="dimmed">
                    No maintenance runs recorded yet.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              runs.map((run) => (
                <Table.Tr key={run.id}>
                  <Table.Td>{new Date(run.executed_at).toLocaleString()}</Table.Td>
                  <Table.Td>{run.dry_run ? "yes" : "no"}</Table.Td>
                  <Table.Td>{run.keep_days}</Table.Td>
                  <Table.Td>{run.keep_runs_per_device}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Other maintenance actions</Title>
        <Group mt="sm" align="center">
          <Button disabled variant="light">
            Reindex
          </Button>
          <Button disabled variant="light">
            Vacuum
          </Button>
          <Text size="sm" c="dimmed">
            API not implemented
          </Text>
        </Group>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Audit windows (maintenance mode)</Title>
        <Text c="dimmed" size="sm" mb="sm">
          Audit windows pause automatic remediation so technicians can troubleshoot without automation fighting them.
        </Text>
        <Group align="flex-end" wrap="wrap" mb="sm">
          <Select
            label="Scope"
            value={windowScopeType}
            onChange={(value) => setWindowScopeType((value as "tenant" | "device" | "group") || "tenant")}
            data={[
              { value: "tenant", label: "Tenant" },
              { value: "device", label: "Device" },
              { value: "group", label: "Group" },
            ]}
            w={160}
          />
          <TextInput
            label="Scope id (optional)"
            value={windowScopeId}
            onChange={(event) => setWindowScopeId(event.currentTarget.value)}
            placeholder="Device/group UUID"
            disabled={windowScopeType === "tenant"}
            w={220}
          />
          <NumberInput
            label="Duration (hours)"
            value={windowDurationHours}
            onChange={(v) => setWindowDurationHours(typeof v === "number" ? v : "")}
            min={1}
            max={168}
            w={150}
          />
          <TextInput
            label="Reason"
            value={windowReason}
            onChange={(event) => setWindowReason(event.currentTarget.value)}
            placeholder="Troubleshooting ticket"
            w={260}
          />
          <Button onClick={() => createWindowM.mutate()} loading={createWindowM.isPending}>
            Create audit window
          </Button>
        </Group>
        <Divider mb="sm" />
        <Table striped highlightOnHover withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Scope</Table.Th>
              <Table.Th>Reason</Table.Th>
              <Table.Th>Starts</Table.Th>
              <Table.Th>Ends</Table.Th>
              <Table.Th>Active</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {windows.length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={5}>
                  <Text size="sm" c="dimmed">No audit windows configured.</Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              windows.map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{row.scope_type}{row.scope_id ? `:${row.scope_id}` : ""}</Table.Td>
                  <Table.Td>{row.reason || "—"}</Table.Td>
                  <Table.Td>{new Date(row.starts_at).toLocaleString()}</Table.Td>
                  <Table.Td>{new Date(row.ends_at).toLocaleString()}</Table.Td>
                  <Table.Td>{row.is_active ? "yes" : "no"}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <Paper p="md" withBorder>
        <Title order={5}>Automation schedules</Title>
        <Text c="dimmed" size="sm" mb="sm">
          Schedule remediation cycles, update scans, or update installs without hand-editing raw payload JSON.
        </Text>
        <Group align="flex-end" wrap="wrap" mb="sm">
          <TextInput
            label="Name"
            value={scheduleName}
            onChange={(event) => setScheduleName(event.currentTarget.value)}
            w={220}
          />
          <Select
            label="Action"
            value={scheduleActionType}
            onChange={(value) =>
              setScheduleActionType(
                (
                  value as
                    | "trigger_run"
                    | "run_library_script"
                    | "playbook_scan"
                    | "update_scan"
                    | "update_install"
                ) || "trigger_run"
              )
            }
            data={[
              { value: "trigger_run", label: "Trigger run" },
              { value: "run_library_script", label: "Run library script" },
              { value: "playbook_scan", label: "Playbook scan" },
              { value: "update_scan", label: "Update scan" },
              { value: "update_install", label: "Update install" },
            ]}
            w={200}
          />
          <Select
            label="Scope"
            value={scheduleScopeType}
            onChange={(value) =>
              setScheduleScopeType((value as "tenant" | "device" | "group") || "tenant")
            }
            data={[
              { value: "tenant", label: "Tenant" },
              { value: "device", label: "Device" },
              { value: "group", label: "Group" },
            ]}
            w={160}
          />
          <TextInput
            label="Scope id"
            value={scheduleScopeId}
            onChange={(event) => setScheduleScopeId(event.currentTarget.value)}
            placeholder={scheduleScopeType === "tenant" ? "Not required" : "UUID"}
            disabled={scheduleScopeType === "tenant"}
            w={220}
          />
          <NumberInput
            label="Interval (seconds)"
            value={scheduleIntervalSeconds}
            onChange={(v) => setScheduleIntervalSeconds(typeof v === "number" ? v : "")}
            min={60}
            step={60}
            w={170}
          />
          <Button onClick={() => createScheduleM.mutate()} loading={createScheduleM.isPending}>
            Create schedule
          </Button>
        </Group>
        {isUpdateSchedule ? (
          <>
            <Group align="flex-end" wrap="wrap" mb="sm">
              <Select
                label="Reboot policy"
                value={scheduleRebootPolicy}
                onChange={(value) =>
                  setScheduleRebootPolicy((value as "defer" | "allow") || "defer")
                }
                data={[
                  { value: "defer", label: "Defer reboot" },
                  { value: "allow", label: "Allow reboot" },
                ]}
                w={180}
              />
              <Checkbox
                label="winget"
                checked={scheduleUseWinget}
                onChange={(event) => setScheduleUseWinget(event.currentTarget.checked)}
              />
              <Checkbox
                label="Windows Update"
                checked={scheduleUseWindowsUpdate}
                onChange={(event) => setScheduleUseWindowsUpdate(event.currentTarget.checked)}
              />
              <Checkbox
                label="Security"
                checked={scheduleUseSecurity}
                onChange={(event) => setScheduleUseSecurity(event.currentTarget.checked)}
              />
              <Checkbox
                label="Quality"
                checked={scheduleUseQuality}
                onChange={(event) => setScheduleUseQuality(event.currentTarget.checked)}
              />
            </Group>
            <Alert color="blue" mb="sm" title="Update schedule payload">
              <Code block>{JSON.stringify(schedulePayloadPreview, null, 2)}</Code>
              {scheduleActionType === "update_install" ? (
                <Text size="sm" mt="xs">
                  Scheduled installs still require an approved scope at execution time.
                </Text>
              ) : null}
            </Alert>
          </>
        ) : null}
        <Divider mb="sm" />
        <Table striped highlightOnHover withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Name</Table.Th>
              <Table.Th>Action</Table.Th>
              <Table.Th>Scope</Table.Th>
              <Table.Th>Interval</Table.Th>
              <Table.Th>Next run</Table.Th>
              <Table.Th>Enabled</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {schedules.length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={6}>
                  <Text size="sm" c="dimmed">No schedules configured.</Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              schedules.map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{row.name}</Table.Td>
                  <Table.Td>{row.action_type}</Table.Td>
                  <Table.Td>{row.scope_type}{row.scope_id ? `:${row.scope_id}` : ""}</Table.Td>
                  <Table.Td>{row.interval_seconds}s</Table.Td>
                  <Table.Td>{row.next_run_at ? new Date(row.next_run_at).toLocaleString() : "—"}</Table.Td>
                  <Table.Td>{row.enabled ? "yes" : "no"}</Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>
      </Paper>

      <ConfirmDangerModal
        opened={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => pruneM.mutate(false)}
        title="Run destructive prune"
        description="This will permanently delete data. Type PRUNE to continue."
        confirmValue="PRUNE"
        confirmLabel="Type PRUNE"
        confirmButtonLabel="Run prune"
        loading={pruneM.isPending}
      />

      <UpdatesPanel tenantId={tenantId} />
    </Stack>
  );
}
