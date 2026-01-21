import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Code,
  Group,
  NumberInput,
  Paper,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { showNotification } from "@mantine/notifications";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import type { MaintenanceRunRecord } from "../../lib/adminTypes";
import ConfirmDangerModal from "./ConfirmDangerModal";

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

  useEffect(() => {
    if (!tenantId) return;
    setRuns(loadRuns(tenantId));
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
      deviceRuns: lastResult.deleted_device_runs,
      policies: lastResult.deleted_policies,
      policyRuns: lastResult.deleted_policy_runs,
    };
  }, [lastResult]);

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
    </Stack>
  );
}
