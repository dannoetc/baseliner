import { useEffect, useMemo, useRef, useState } from "react";
import {
  Accordion,
  Alert,
  Badge,
  Button,
  Code,
  Group,
  Loader,
  Modal,
  MultiSelect,
  NumberInput,
  Paper,
  PasswordInput,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { notifications } from "@mantine/notifications";
import * as adminApi from "../../lib/adminApi";
import { getIntegrationInsightAffectedAssetLabels } from "../../lib/integrationInsights";
import { pushAppNotification } from "../../lib/notificationCenter";

function statusColor(status: string): string {
  if (status === "connected") return "green";
  if (status === "pending") return "yellow";
  if (status === "error") return "red";
  return "gray";
}

function statCount(stats: Record<string, unknown> | undefined, primary: string, fallback: string): number {
  const first = stats?.[primary];
  if (typeof first === "number") return first;
  const second = stats?.[fallback];
  if (typeof second === "number") return second;
  return 0;
}

export default function TenantIntegrationsPanel({ tenantId }: { tenantId: string | null }) {
  const queryClient = useQueryClient();
  const [activeProvider, setActiveProvider] = useState<string | null>(null);
  const [telemetryTab, setTelemetryTab] = useState<string | null>("runs");
  const [assetFocusRunId, setAssetFocusRunId] = useState<string | null>(null);
  const [selectedDirectoryGroupId, setSelectedDirectoryGroupId] = useState<string | null>(null);
  const [inspectedAsset, setInspectedAsset] = useState<adminApi.IntegrationAssetSummary | null>(null);
  const [remediationFinding, setRemediationFinding] = useState<adminApi.IntegrationFindingSummary | null>(null);
  const [remediationInsight, setRemediationInsight] = useState<adminApi.IntegrationInsightSummary | null>(null);
  const [ticketFinding, setTicketFinding] = useState<adminApi.IntegrationFindingSummary | null>(null);
  const [ticketProvider, setTicketProvider] = useState<string>("halopsa");
  const [ticketTitle, setTicketTitle] = useState<string>("");
  const [ticketDescription, setTicketDescription] = useState<string>("");
  const [ticketSeverity, setTicketSeverity] = useState<"low" | "medium" | "high" | "critical">("medium");
  const [remediationPolicyId, setRemediationPolicyId] = useState<string | null>(null);
  const [remediationMode, setRemediationMode] = useState<"enforce" | "audit">("enforce");
  const [remediationPriority, setRemediationPriority] = useState<number>(100);
  const [remediationDeviceIds, setRemediationDeviceIds] = useState<string[]>([]);
  const seenRunStatusesRef = useRef<Record<string, string>>({});

  const providersQ = useQuery({
    queryKey: ["admin", "integrations", "providers"],
    queryFn: adminApi.listIntegrationProviders,
    staleTime: 60_000,
    enabled: !!tenantId,
  });

  const connectionsQ = useQuery({
    queryKey: ["admin", "integrations", "connections", tenantId],
    queryFn: () => adminApi.listIntegrationConnections(tenantId!),
    staleTime: 15_000,
    enabled: !!tenantId,
  });

  const connectionsByProvider = useMemo(() => {
    const map = new Map<string, adminApi.IntegrationConnectionSummary>();
    for (const c of connectionsQ.data ?? []) map.set(c.provider, c);
    return map;
  }, [connectionsQ.data]);

  useEffect(() => {
    if (activeProvider) return;
    const first = providersQ.data?.[0]?.provider ?? null;
    if (first) setActiveProvider(first);
  }, [activeProvider, providersQ.data]);

  const [drafts, setDrafts] = useState<
    Record<
      string,
      {
        display_name?: string;
        enabled?: boolean;
        config: Record<string, string>;
        secrets: Record<string, string>;
      }
    >
  >({});

  const saveM = useMutation({
    mutationFn: async (provider: string) => {
      if (!tenantId) throw new Error("tenant id required");
      const d = drafts[provider] ?? { config: {}, secrets: {} };
      const payload: {
        display_name?: string | null;
        enabled?: boolean;
        config?: Record<string, unknown>;
        secrets?: Record<string, string>;
      } = {
        display_name: d.display_name?.trim() || undefined,
        enabled: d.enabled,
        config: d.config,
      };
      const secrets = Object.fromEntries(
        Object.entries(d.secrets ?? {}).filter(([, v]) => !!v.trim())
      );
      if (Object.keys(secrets).length > 0) payload.secrets = secrets;
      return adminApi.upsertIntegrationConnection(tenantId, provider, payload);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "connections", tenantId] });
    },
  });

  const validateM = useMutation({
    mutationFn: async (provider: string) => {
      if (!tenantId) throw new Error("tenant id required");
      return adminApi.validateIntegrationConnection(tenantId, provider);
    },
  });

  const syncM = useMutation({
    mutationFn: async (provider: string) => {
      if (!tenantId) throw new Error("tenant id required");
      return adminApi.syncIntegrationConnection(tenantId, provider, "manual_admin_dashboard_sync");
    },
    onSuccess: async (result, provider) => {
      const status = String(result.connection.last_sync_status || "").toLowerCase();
      const title = status === "ok" ? "Integration sync completed" : "Integration sync started";
      const message =
        status === "ok"
          ? result.connection.last_sync_message || `${provider} sync completed.`
          : result.connection.last_sync_message || `${provider} sync has been requested.`;
      notifications.show({
        title,
        message,
        color: status === "ok" ? "green" : "blue",
      });
      pushAppNotification({
        title,
        message,
        level: status === "ok" ? "success" : "info",
      });
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "connections", tenantId] });
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "sync-runs", tenantId, providerFilter] });
    },
  });

  const providerFilter = activeProvider ?? undefined;

  const syncRunsQ = useQuery({
    queryKey: ["admin", "integrations", "sync-runs", tenantId, providerFilter],
    queryFn: () =>
      adminApi.listIntegrationSyncRuns(tenantId!, {
        provider: providerFilter,
        limit: 20,
        offset: 0,
      }),
    enabled: !!tenantId && !!providerFilter,
    staleTime: 10_000,
  });

  const assetsQ = useQuery({
    queryKey: ["admin", "integrations", "assets", tenantId, providerFilter],
    queryFn: () =>
      adminApi.listIntegrationAssets(tenantId!, {
        provider: providerFilter,
        limit: 20,
        offset: 0,
      }),
    enabled: !!tenantId && !!providerFilter,
    staleTime: 20_000,
  });
  const focusedRun = useMemo(
    () => (syncRunsQ.data?.items ?? []).find((run) => run.id === assetFocusRunId) ?? null,
    [assetFocusRunId, syncRunsQ.data?.items]
  );
  const filteredAssets = useMemo(() => {
    const items = assetsQ.data?.items ?? [];
    if (!focusedRun || !focusedRun.started_at) return items;
    const startedAt = new Date(focusedRun.started_at).getTime();
    const finishedAt = focusedRun.finished_at
      ? new Date(focusedRun.finished_at).getTime()
      : Date.now();
    const from = startedAt - 15_000;
    const to = finishedAt + 120_000;
    return items.filter((item) => {
      const seenAt = new Date(item.last_seen_at).getTime();
      return seenAt >= from && seenAt <= to;
    });
  }, [assetsQ.data?.items, focusedRun]);

  const findingsQ = useQuery({
    queryKey: ["admin", "integrations", "findings", tenantId, providerFilter],
    queryFn: () =>
      adminApi.listIntegrationFindings(tenantId!, {
        provider: providerFilter,
        limit: 20,
        offset: 0,
      }),
    enabled: !!tenantId && !!providerFilter,
    staleTime: 20_000,
  });
  const insightsQ = useQuery({
    queryKey: ["admin", "integrations", "insights", tenantId, providerFilter],
    queryFn: () =>
      adminApi.listIntegrationInsights(tenantId!, {
        provider: providerFilter,
        limit: 20,
        offset: 0,
      }),
    enabled: !!tenantId && !!providerFilter,
    staleTime: 20_000,
  });

  const mappingsQ = useQuery({
    queryKey: ["admin", "integrations", "mappings", tenantId, providerFilter],
    queryFn: () => adminApi.listIntegrationMappings(tenantId!, { provider: providerFilter }),
    enabled: !!tenantId && !!providerFilter,
    staleTime: 20_000,
  });
  const directoryGroupsQ = useQuery({
    queryKey: ["admin", "integrations", "directory-groups", tenantId, providerFilter],
    queryFn: () =>
      adminApi.listIntegrationDirectoryGroups(tenantId!, {
        provider: providerFilter,
        limit: 100,
        offset: 0,
      }),
    enabled: !!tenantId && !!providerFilter,
    staleTime: 20_000,
  });
  const directoryMembershipsQ = useQuery({
    queryKey: ["admin", "integrations", "directory-group-memberships", tenantId, selectedDirectoryGroupId],
    queryFn: () =>
      adminApi.listIntegrationDirectoryGroupMemberships(tenantId!, selectedDirectoryGroupId!, {
        include_unmatched: true,
        limit: 200,
        offset: 0,
      }),
    enabled: !!tenantId && !!selectedDirectoryGroupId,
    staleTime: 20_000,
  });
  const workerStatusQ = useQuery({
    queryKey: ["admin", "integrations", "worker-status", tenantId],
    queryFn: () => adminApi.getIntegrationWorkerStatus(tenantId!),
    enabled: !!tenantId,
    staleTime: 10_000,
  });

  useEffect(() => {
    const items = directoryGroupsQ.data?.items ?? [];
    if (!items.length) {
      setSelectedDirectoryGroupId(null);
      return;
    }
    if (!selectedDirectoryGroupId || !items.some((item) => item.group_id === selectedDirectoryGroupId)) {
      setSelectedDirectoryGroupId(items[0].group_id);
    }
  }, [directoryGroupsQ.data?.items, selectedDirectoryGroupId]);

  useEffect(() => {
    const runs = syncRunsQ.data?.items ?? [];
    for (const run of runs) {
      const previous = seenRunStatusesRef.current[run.id];
      seenRunStatusesRef.current[run.id] = run.status;
      if (!previous || previous === run.status) continue;
      if (run.status === "completed") {
        const assetsChanged = statCount(run.stats, "assets_upserted", "assets_updated");
        const findingsChanged = statCount(run.stats, "findings_upserted", "findings_updated");
        const message = `${providerFilter ?? "integration"} sync completed: ${assetsChanged} assets, ${findingsChanged} findings.`;
        notifications.show({
          title: "Integration sync completed",
          message,
          color: "green",
        });
        pushAppNotification({
          title: "Integration sync completed",
          message,
          level: "success",
        });
      } else if (run.status === "failed") {
        const detail = run.error_summary?.split("\n")[0] ?? "See sync run details.";
        const message = `${providerFilter ?? "integration"} sync failed: ${detail}`;
        notifications.show({
          title: "Integration sync failed",
          message,
          color: "red",
        });
        pushAppNotification({
          title: "Integration sync failed",
          message,
          level: "error",
        });
      }
    }
  }, [providerFilter, syncRunsQ.data?.items]);

  const testM = useMutation({
    mutationFn: async (provider: string) => {
      if (!tenantId) throw new Error("tenant id required");
      return adminApi.testIntegrationConnection(tenantId, provider);
    },
  });
  const remediationPoliciesQ = useQuery({
    queryKey: ["admin", "integrations", "finding-remediation-policies", tenantId, remediationFinding?.id],
    queryFn: () =>
      adminApi.listIntegrationFindingRecommendedPolicies(tenantId!, remediationFinding!.id),
    enabled: !!tenantId && !!remediationFinding?.id,
    staleTime: 20_000,
  });
  const insightRemediationPoliciesQ = useQuery({
    queryKey: ["admin", "integrations", "insight-remediation-policies", tenantId, remediationInsight?.id],
    queryFn: () =>
      adminApi.listIntegrationInsightRecommendedPolicies(tenantId!, remediationInsight!.id),
    enabled: !!tenantId && !!remediationInsight?.id,
    staleTime: 20_000,
  });
  const tenantPoliciesQ = useQuery({
    queryKey: ["admin", "integrations", "tenant-policies", tenantId],
    queryFn: () => adminApi.listPolicies({ include_inactive: false, limit: 500 }),
    enabled: !!tenantId,
    staleTime: 20_000,
  });
  const tenantDevicesQ = useQuery({
    queryKey: ["admin", "integrations", "tenant-devices", tenantId],
    queryFn: () => adminApi.listDevices({ limit: 500 }),
    enabled: !!tenantId,
    staleTime: 20_000,
  });
  const remediationRecommendations = remediationInsight
    ? insightRemediationPoliciesQ.data?.items ?? []
    : remediationPoliciesQ.data?.items ?? [];
  const remediationRecommendationsLoading = remediationInsight
    ? insightRemediationPoliciesQ.isLoading
    : remediationPoliciesQ.isLoading;
  const remediationMatchSubject = remediationInsight ? "insight" : "finding";
  const remediateM = useMutation({
    mutationFn: async () => {
      if (!tenantId || !remediationPolicyId) {
        throw new Error("Missing remediation context");
      }
      if (remediationInsight) {
        return adminApi.remediateIntegrationInsight(tenantId, remediationInsight.id, {
          policy_id: remediationPolicyId,
          mode: remediationMode,
          priority: remediationPriority,
          target_device_ids: remediationDeviceIds,
          reason: "manual_integration_insight_remediation",
        });
      }
      if (remediationFinding) {
        return adminApi.remediateIntegrationFinding(tenantId, remediationFinding.id, {
          policy_id: remediationPolicyId,
          mode: remediationMode,
          priority: remediationPriority,
          target_device_ids: remediationDeviceIds,
          reason: "manual_integration_finding_remediation",
        });
      }
      throw new Error("Missing remediation context");
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "insights", tenantId, providerFilter] });
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "findings", tenantId, providerFilter] });
      setRemediationFinding(null);
      setRemediationInsight(null);
      setRemediationPolicyId(null);
      setRemediationDeviceIds([]);
      setRemediationPriority(100);
      setRemediationMode("enforce");
    },
  });
  const acceptInsightM = useMutation({
    mutationFn: async (insightId: string) => {
      if (!tenantId) throw new Error("tenant id required");
      return adminApi.acceptIntegrationInsight(tenantId, insightId);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "insights", tenantId, providerFilter] });
    },
  });
  const dismissInsightM = useMutation({
    mutationFn: async (insightId: string) => {
      if (!tenantId) throw new Error("tenant id required");
      return adminApi.dismissIntegrationInsight(tenantId, insightId);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "insights", tenantId, providerFilter] });
    },
  });
  const createTicketM = useMutation({
    mutationFn: async () => {
      if (!tenantId || !ticketFinding) {
        throw new Error("Missing ticket context");
      }
      return adminApi.createIntegrationFindingTicket(tenantId, ticketFinding.id, {
        provider: ticketProvider,
        title: ticketTitle.trim() || undefined,
        description: ticketDescription.trim() || undefined,
        severity: ticketSeverity,
      });
    },
    onSuccess: async (result) => {
      notifications.show({
        title: "Ticket created",
        message: `${result.provider} ticket ${result.ticket_id} linked to finding.`,
        color: "green",
      });
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations", "findings", tenantId, providerFilter] });
      setTicketFinding(null);
      setTicketTitle("");
      setTicketDescription("");
      setTicketProvider("halopsa");
      setTicketSeverity("medium");
    },
  });

  if (!tenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant to configure integrations.
      </Alert>
    );
  }

  if (providersQ.isLoading || connectionsQ.isLoading) {
    return <Text c="dimmed">Loading integrations…</Text>;
  }

  if (providersQ.isError) {
    return (
      <Alert color="red" title="Failed to load providers">
        {adminApi.formatAdminError(providersQ.error)}
      </Alert>
    );
  }

  if (connectionsQ.isError) {
    return (
      <Alert color="red" title="Failed to load integration connections">
        {adminApi.formatAdminError(connectionsQ.error)}
      </Alert>
    );
  }

  const providers = providersQ.data ?? [];
  const availableTicketProviders = providers
    .filter((item) => item.provider === "halopsa")
    .filter((item) => {
      const connection = connectionsByProvider.get(item.provider);
      return Boolean(connection?.enabled);
    })
    .map((item) => ({
      value: item.provider,
      label: item.name,
    }));

  return (
    <Stack gap="md">
      <Paper withBorder p="md">
        <Group justify="space-between" mb="xs">
          <Title order={4}>Tenant integrations</Title>
          <Text c="dimmed" size="sm">
            Configure Microsoft 365, PSA/RMM, and vulnerability data sources for this tenant instance.
          </Text>
        </Group>
      </Paper>

      <Accordion
        variant="contained"
        radius="md"
        value={activeProvider}
        onChange={(value) => setActiveProvider(value)}
      >
        {providers.map((provider) => {
          const connection = connectionsByProvider.get(provider.provider);
          const draft = drafts[provider.provider] ?? {
            display_name: connection?.display_name ?? "",
            enabled: connection?.enabled ?? true,
            config: Object.fromEntries(
              Object.entries((connection?.config as Record<string, unknown>) ?? {}).map(([k, v]) => [k, String(v ?? "")])
            ),
            secrets: {},
          };

          const lastValidate =
            validateM.variables === provider.provider && validateM.data ? validateM.data : null;
          const lastTest = testM.variables === provider.provider && testM.data ? testM.data : null;

          return (
            <Accordion.Item key={provider.provider} value={provider.provider}>
              <Accordion.Control>
                <Group justify="space-between" wrap="wrap">
                  <Group>
                    <Text fw={600}>{provider.name}</Text>
                    <Badge variant="light">{provider.category}</Badge>
                  </Group>
                  <Group gap="xs">
                    <Badge color={statusColor(connection?.status ?? "disconnected")}>
                      {(connection?.status ?? "disconnected").toUpperCase()}
                    </Badge>
                    <Text c="dimmed" size="xs">
                      {connection?.last_sync_at
                        ? `Last sync ${new Date(connection.last_sync_at).toLocaleString()}`
                        : "Never synced"}
                    </Text>
                  </Group>
                </Group>
              </Accordion.Control>
              <Accordion.Panel>
                <Stack gap="sm">
                  <Text size="sm" c="dimmed">
                    {provider.description}
                  </Text>

                  <Group grow>
                    <TextInput
                      label="Display name"
                      value={draft.display_name ?? ""}
                      onChange={(e) => {
                        const value = e.currentTarget.value;
                        setDrafts((prev) => ({
                          ...prev,
                          [provider.provider]: {
                            ...draft,
                            display_name: value,
                          },
                        }));
                      }}
                    />
                    <Switch
                      label="Enabled"
                      checked={draft.enabled ?? true}
                      onChange={(e) => {
                        const checked = e.currentTarget.checked;
                        setDrafts((prev) => ({
                          ...prev,
                          [provider.provider]: {
                            ...draft,
                            enabled: checked,
                          },
                        }));
                      }}
                    />
                  </Group>

                  {provider.fields.map((field) => {
                    if (field.secret) {
                      return (
                        <PasswordInput
                          key={field.key}
                          label={`${field.label}${field.required ? " *" : ""}`}
                          placeholder={field.placeholder ?? ""}
                          value={draft.secrets[field.key] ?? ""}
                          description={connection?.has_secrets ? "Leave blank to keep existing secret value." : undefined}
                          onChange={(e) => {
                            const value = e.currentTarget.value;
                            setDrafts((prev) => ({
                              ...prev,
                              [provider.provider]: {
                                ...draft,
                                secrets: {
                                  ...(draft.secrets ?? {}),
                                  [field.key]: value,
                                },
                              },
                            }));
                          }}
                        />
                      );
                    }
                    return (
                      <TextInput
                        key={field.key}
                        label={`${field.label}${field.required ? " *" : ""}`}
                        placeholder={field.placeholder ?? ""}
                        value={draft.config[field.key] ?? ""}
                        onChange={(e) => {
                          const value = e.currentTarget.value;
                          setDrafts((prev) => ({
                            ...prev,
                            [provider.provider]: {
                              ...draft,
                              config: {
                                ...(draft.config ?? {}),
                                [field.key]: value,
                              },
                            },
                          }));
                        }}
                      />
                    );
                  })}

                  {connection?.last_sync_message ? (
                    <Alert color={connection.last_sync_status === "ok" ? "green" : "yellow"} title="Last sync">
                      {connection.last_sync_message}
                    </Alert>
                  ) : null}

                  {lastValidate ? (
                    <Alert color={lastValidate.ok ? "green" : "yellow"} title="Validation result">
                      {lastValidate.message}
                      {lastValidate.missing_fields.length > 0
                        ? ` Missing: ${lastValidate.missing_fields.join(", ")}`
                        : ""}
                    </Alert>
                  ) : null}
                  {lastTest ? (
                    <Alert color={lastTest.ok ? "green" : "yellow"} title="Connection test">
                      {lastTest.message}
                    </Alert>
                  ) : null}

                  <Group justify="flex-end">
                    <Button
                      variant="default"
                      onClick={() => validateM.mutate(provider.provider)}
                      loading={validateM.isPending && validateM.variables === provider.provider}
                    >
                      Validate
                    </Button>
                    <Button
                      variant="default"
                      onClick={() => testM.mutate(provider.provider)}
                      loading={testM.isPending && testM.variables === provider.provider}
                    >
                      Test
                    </Button>
                    <Button
                      variant="light"
                      onClick={() => syncM.mutate(provider.provider)}
                      loading={syncM.isPending && syncM.variables === provider.provider}
                    >
                      Sync now
                    </Button>
                    <Button
                      onClick={() => saveM.mutate(provider.provider)}
                      loading={saveM.isPending && saveM.variables === provider.provider}
                    >
                      Save
                    </Button>
                  </Group>
                </Stack>
              </Accordion.Panel>
            </Accordion.Item>
          );
        })}
      </Accordion>

      {saveM.isError && (
        <Alert color="red" title="Save failed">
          {adminApi.formatAdminError(saveM.error)}
        </Alert>
      )}
      {validateM.isError && (
        <Alert color="red" title="Validation failed">
          {adminApi.formatAdminError(validateM.error)}
        </Alert>
      )}
      {testM.isError && (
        <Alert color="red" title="Connection test failed">
          {adminApi.formatAdminError(testM.error)}
        </Alert>
      )}
      {syncM.isError && (
        <Alert color="red" title="Sync failed">
          {adminApi.formatAdminError(syncM.error)}
        </Alert>
      )}
      {createTicketM.isError && (
        <Alert color="red" title="Ticket creation failed">
          {adminApi.formatAdminError(createTicketM.error)}
        </Alert>
      )}
      {acceptInsightM.isError && (
        <Alert color="red" title="Insight update failed">
          {adminApi.formatAdminError(acceptInsightM.error)}
        </Alert>
      )}
      {dismissInsightM.isError && (
        <Alert color="red" title="Insight update failed">
          {adminApi.formatAdminError(dismissInsightM.error)}
        </Alert>
      )}

      <Paper withBorder p="md">
        <Group justify="space-between" mb="xs">
          <Title order={5}>Integration telemetry</Title>
          <Group gap="xs">
            <Badge variant="light">{activeProvider ?? "no provider selected"}</Badge>
            {(syncRunsQ.isFetching ||
              assetsQ.isFetching ||
              findingsQ.isFetching ||
              insightsQ.isFetching ||
              mappingsQ.isFetching ||
              directoryGroupsQ.isFetching ||
              directoryMembershipsQ.isFetching) && (
              <Loader size="xs" />
            )}
          </Group>
        </Group>

        {!activeProvider ? (
          <Text c="dimmed" size="sm">
            Select an integration provider above to inspect sync status, inventory, and findings.
          </Text>
        ) : (
          <Tabs value={telemetryTab} onChange={setTelemetryTab} keepMounted={false}>
            <SimpleGrid cols={{ base: 1, md: 4 }} mb="sm">
              <Paper withBorder p="xs">
                <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                  Queue pending
                </Text>
                <Text fw={700}>{workerStatusQ.data?.pending ?? 0}</Text>
              </Paper>
              <Paper withBorder p="xs">
                <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                  Queue running
                </Text>
                <Text fw={700}>{workerStatusQ.data?.running ?? 0}</Text>
              </Paper>
              <Paper withBorder p="xs">
                <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                  Stale running
                </Text>
                <Text fw={700}>{workerStatusQ.data?.stale_running ?? 0}</Text>
              </Paper>
              <Paper withBorder p="xs">
                <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                  Retry policy
                </Text>
                <Text fw={700}>
                  {(workerStatusQ.data?.retry_schedule_seconds ?? []).join(" / ")}
                </Text>
              </Paper>
            </SimpleGrid>
            <Tabs.List>
              <Tabs.Tab value="runs">Sync runs</Tabs.Tab>
              <Tabs.Tab value="assets">Assets</Tabs.Tab>
              <Tabs.Tab value="groups">Directory groups</Tabs.Tab>
              <Tabs.Tab value="insights">Insights</Tabs.Tab>
              <Tabs.Tab value="findings">Findings</Tabs.Tab>
              <Tabs.Tab value="mappings">Control mappings</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="runs" pt="sm">
              <SimpleGrid cols={{ base: 1, md: 2 }} mb="sm">
                <Paper withBorder p="xs">
                  <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                    Total runs
                  </Text>
                  <Text fw={700}>{syncRunsQ.data?.total ?? 0}</Text>
                </Paper>
                <Paper withBorder p="xs">
                  <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                    Last status
                  </Text>
                  <Text fw={700}>{syncRunsQ.data?.items[0]?.status ?? "none"}</Text>
                </Paper>
              </SimpleGrid>
              <ScrollArea type="auto" h={240}>
                <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Created</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Attempt</Table.Th>
                      <Table.Th>Trigger</Table.Th>
                      <Table.Th>Available</Table.Th>
                      <Table.Th>Assets</Table.Th>
                      <Table.Th>Findings</Table.Th>
                      <Table.Th>Error</Table.Th>
                      <Table.Th>Action</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(syncRunsQ.data?.items ?? []).map((item) => (
                      (() => {
                        const assetsChanged = statCount(item.stats, "assets_upserted", "assets_updated");
                        const findingsChanged = statCount(item.stats, "findings_upserted", "findings_updated");
                        return (
                      <Table.Tr key={item.id}>
                        <Table.Td>{new Date(item.created_at).toLocaleString()}</Table.Td>
                        <Table.Td>
                          <Badge color={item.status === "completed" ? "green" : item.status === "failed" ? "red" : "yellow"}>
                            {item.status}
                          </Badge>
                          {item.status === "pending" ? (
                            <Text size="xs" c="dimmed" mt={4}>
                              Queued until {new Date(item.available_at).toLocaleTimeString()}
                            </Text>
                          ) : null}
                        </Table.Td>
                        <Table.Td>{item.attempt}</Table.Td>
                        <Table.Td>{item.trigger}</Table.Td>
                        <Table.Td>{new Date(item.available_at).toLocaleString()}</Table.Td>
                        <Table.Td>
                          {assetsChanged}
                        </Table.Td>
                        <Table.Td>
                          {findingsChanged}
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm" lineClamp={2}>
                            {item.error_summary ?? "—"}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Button
                            size="xs"
                            variant="light"
                            disabled={assetsChanged <= 0}
                            onClick={() => {
                              setAssetFocusRunId(item.id);
                              setTelemetryTab("assets");
                            }}
                          >
                            View assets
                          </Button>
                        </Table.Td>
                      </Table.Tr>
                        );
                      })()
                    ))}
                    {!(syncRunsQ.data?.items.length ?? 0) && (
                      <Table.Tr>
                        <Table.Td colSpan={9}>
                          <Text size="sm" c="dimmed">
                            No sync runs recorded yet.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    )}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Tabs.Panel>

            <Tabs.Panel value="assets" pt="sm">
              {focusedRun ? (
                <Alert
                  color="blue"
                  title="Showing assets from selected sync run"
                  mb="sm"
                >
                  <Group justify="space-between" align="center">
                    <Text size="sm">
                      Run {focusedRun.id.slice(0, 8)} • {focusedRun.status.toUpperCase()} • {new Date(focusedRun.created_at).toLocaleString()}
                    </Text>
                    <Button size="xs" variant="default" onClick={() => setAssetFocusRunId(null)}>
                      Show all assets
                    </Button>
                  </Group>
                </Alert>
              ) : null}
              <ScrollArea type="auto" h={280}>
                <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Type</Table.Th>
                      <Table.Th>Name</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Last seen</Table.Th>
                      <Table.Th>Action</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {filteredAssets.map((item) => (
                      <Table.Tr key={item.id}>
                        <Table.Td>{item.asset_type}</Table.Td>
                        <Table.Td>{item.display_name ?? item.external_id}</Table.Td>
                        <Table.Td>{item.status ?? "unknown"}</Table.Td>
                        <Table.Td>{new Date(item.last_seen_at).toLocaleString()}</Table.Td>
                        <Table.Td>
                          <Button size="xs" variant="light" onClick={() => setInspectedAsset(item)}>
                            Inspect
                          </Button>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                    {!filteredAssets.length && (
                      <Table.Tr>
                        <Table.Td colSpan={5}>
                          <Text size="sm" c="dimmed">
                            No assets discovered for this selection yet.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    )}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Tabs.Panel>

            <Tabs.Panel value="groups" pt="sm">
              <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
                <Paper withBorder p="xs">
                  <Group justify="space-between" mb="xs">
                    <Text fw={700} size="sm">
                      Synced groups
                    </Text>
                    <Badge variant="light">{directoryGroupsQ.data?.total ?? 0}</Badge>
                  </Group>
                  <ScrollArea type="auto" h={280}>
                    <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Group</Table.Th>
                          <Table.Th>Members</Table.Th>
                          <Table.Th>Unmatched</Table.Th>
                          <Table.Th>Policies</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {(directoryGroupsQ.data?.items ?? []).map((item) => (
                          <Table.Tr
                            key={item.group_id}
                            onClick={() => setSelectedDirectoryGroupId(item.group_id)}
                            style={{
                              cursor: "pointer",
                              background:
                                selectedDirectoryGroupId === item.group_id ? "var(--mantine-color-gray-0)" : undefined,
                            }}
                          >
                            <Table.Td>
                              <Stack gap={2}>
                                <Text size="sm" fw={600}>
                                  {item.name}
                                </Text>
                                <Text size="xs" c="dimmed">
                                  {item.last_synced_at
                                    ? `Synced ${new Date(item.last_synced_at).toLocaleString()}`
                                    : "Never synced"}
                                </Text>
                              </Stack>
                            </Table.Td>
                            <Table.Td>{item.synced_member_count}</Table.Td>
                            <Table.Td>
                              <Badge color={item.unmatched_member_count > 0 ? "yellow" : "green"} variant="light">
                                {item.unmatched_member_count}
                              </Badge>
                            </Table.Td>
                            <Table.Td>{item.assigned_policies}</Table.Td>
                          </Table.Tr>
                        ))}
                        {!(directoryGroupsQ.data?.items.length ?? 0) && (
                          <Table.Tr>
                            <Table.Td colSpan={4}>
                              <Text size="sm" c="dimmed">
                                No integration-managed groups found for this provider.
                              </Text>
                            </Table.Td>
                          </Table.Tr>
                        )}
                      </Table.Tbody>
                    </Table>
                  </ScrollArea>
                </Paper>

                <Paper withBorder p="xs">
                  <Group justify="space-between" mb="xs">
                    <Text fw={700} size="sm">
                      Group membership mapping
                    </Text>
                    <Badge variant="light">{directoryMembershipsQ.data?.items.length ?? 0}</Badge>
                  </Group>
                  {!selectedDirectoryGroupId ? (
                    <Text size="sm" c="dimmed">
                      Select a synced group to inspect how Entra members mapped to Baseliner devices.
                    </Text>
                  ) : (
                    <ScrollArea type="auto" h={280}>
                      <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                        <Table.Thead>
                          <Table.Tr>
                            <Table.Th>Status</Table.Th>
                            <Table.Th>Member</Table.Th>
                            <Table.Th>Mapped device</Table.Th>
                            <Table.Th>Match</Table.Th>
                          </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                          {(directoryMembershipsQ.data?.items ?? []).map((member, index) => (
                            <Table.Tr key={`${member.member_external_id ?? "unknown"}:${index}`}>
                              <Table.Td>
                                <Badge color={member.matched ? "green" : "yellow"} variant="light">
                                  {member.matched ? "Matched" : "Unmatched"}
                                </Badge>
                              </Table.Td>
                              <Table.Td>
                                <Stack gap={2}>
                                  <Text size="sm">{member.member_display_name ?? "Unknown member"}</Text>
                                  <Text size="xs" c="dimmed">
                                    {member.member_external_id ?? "No external ID"}
                                  </Text>
                                </Stack>
                              </Table.Td>
                              <Table.Td>
                                {member.hostname || member.device_key ? (
                                  <Stack gap={2}>
                                    <Text size="sm">{member.hostname ?? "Unknown host"}</Text>
                                    <Text size="xs" c="dimmed">
                                      {member.device_key ?? member.device_id ?? "No device key"}
                                    </Text>
                                  </Stack>
                                ) : (
                                  <Text size="sm" c="dimmed">
                                    Not mapped
                                  </Text>
                                )}
                              </Table.Td>
                              <Table.Td>{member.match_strategy ?? "none"}</Table.Td>
                            </Table.Tr>
                          ))}
                          {!(directoryMembershipsQ.data?.items.length ?? 0) && (
                            <Table.Tr>
                              <Table.Td colSpan={4}>
                                <Text size="sm" c="dimmed">
                                  No membership rows available for this group yet.
                                </Text>
                              </Table.Td>
                            </Table.Tr>
                          )}
                        </Table.Tbody>
                      </Table>
                    </ScrollArea>
                  )}
                </Paper>
              </SimpleGrid>
            </Tabs.Panel>

            <Tabs.Panel value="insights" pt="sm">
              <ScrollArea type="auto" h={280}>
                <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Software</Table.Th>
                      <Table.Th>Issue</Table.Th>
                      <Table.Th>Severity</Table.Th>
                      <Table.Th>Devices</Table.Th>
                      <Table.Th>Action</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(insightsQ.data?.items ?? []).map((item) => {
                      const packageId = String(item.recommended_action_payload?.package_id ?? "").trim();
                      return (
                        <Table.Tr key={item.id}>
                          <Table.Td>
                            <Stack gap={2}>
                              <Text size="sm" fw={600}>
                                {item.software_name ?? item.title}
                              </Text>
                              <Text size="xs" c="dimmed">
                                {item.recommended_version
                                  ? `Target ${item.recommended_version}`
                                  : item.software_version || item.software_vendor || "No version target"}
                              </Text>
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={2}>
                              <Text size="sm">{item.title}</Text>
                              <Text size="xs" c="dimmed" lineClamp={2}>
                                {item.summary ?? "—"}
                              </Text>
                              {packageId ? (
                                <Code>{packageId}</Code>
                              ) : null}
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Group gap="xs">
                              <Badge color={item.severity === "critical" ? "red" : item.severity === "high" ? "orange" : "yellow"}>
                                {item.severity}
                              </Badge>
                              <Badge variant="light">{item.status}</Badge>
                            </Group>
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={4}>
                              <Text size="sm">{item.affected_asset_count}</Text>
                              {getIntegrationInsightAffectedAssetLabels(item, 2).length > 0 ? (
                                <Group gap={4}>
                                  {getIntegrationInsightAffectedAssetLabels(item, 2).map((label) => (
                                    <Badge key={`${item.id}-${label}`} size="xs" variant="light" color="gray">
                                      {label}
                                    </Badge>
                                  ))}
                                  {item.affected_asset_count >
                                  getIntegrationInsightAffectedAssetLabels(item, 2).length ? (
                                    <Badge size="xs" variant="outline" color="gray">
                                      +
                                      {item.affected_asset_count -
                                        getIntegrationInsightAffectedAssetLabels(item, 2).length}
                                    </Badge>
                                  ) : null}
                                </Group>
                              ) : null}
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Group gap="xs">
                              <Button
                                size="xs"
                                variant="light"
                                onClick={() => {
                                  setRemediationInsight(item);
                                  setRemediationFinding(null);
                                  setRemediationPolicyId(null);
                                  setRemediationDeviceIds([]);
                                }}
                              >
                                Remediate
                              </Button>
                              <Button
                                size="xs"
                                variant="default"
                                onClick={() => acceptInsightM.mutate(item.id)}
                                loading={acceptInsightM.isPending && acceptInsightM.variables === item.id}
                              >
                                Accept
                              </Button>
                              <Button
                                size="xs"
                                variant="subtle"
                                color="gray"
                                onClick={() => dismissInsightM.mutate(item.id)}
                                loading={dismissInsightM.isPending && dismissInsightM.variables === item.id}
                              >
                                Dismiss
                              </Button>
                            </Group>
                          </Table.Td>
                        </Table.Tr>
                      );
                    })}
                    {!(insightsQ.data?.items.length ?? 0) && (
                      <Table.Tr>
                        <Table.Td colSpan={5}>
                          <Text size="sm" c="dimmed">
                            No actionable insights generated yet.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    )}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Tabs.Panel>

            <Tabs.Panel value="findings" pt="sm">
              <ScrollArea type="auto" h={280}>
                <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Control</Table.Th>
                      <Table.Th>Title</Table.Th>
                      <Table.Th>Severity</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Asset</Table.Th>
                      <Table.Th>Action</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(findingsQ.data?.items ?? []).map((item) => (
                      <Table.Tr key={item.id}>
                        <Table.Td>{item.control_id ?? "—"}</Table.Td>
                        <Table.Td>{item.title}</Table.Td>
                        <Table.Td>{item.severity}</Table.Td>
                        <Table.Td>
                          <Badge color={item.status === "open" ? "red" : "green"}>{item.status}</Badge>
                        </Table.Td>
                        <Table.Td>{item.asset_external_id ?? "—"}</Table.Td>
                        <Table.Td>
                          <Group gap="xs">
                            <Button
                              size="xs"
                              variant="light"
                              onClick={() => {
                                setRemediationFinding(item);
                                setRemediationInsight(null);
                                setRemediationPolicyId(null);
                                setRemediationDeviceIds([]);
                              }}
                            >
                              Remediate
                            </Button>
                            <Button
                              size="xs"
                              variant="default"
                              disabled={availableTicketProviders.length === 0}
                              onClick={() => {
                                setTicketFinding(item);
                                setTicketProvider(availableTicketProviders[0]?.value ?? "halopsa");
                                setTicketTitle(`[Baseliner] ${item.title}`);
                                setTicketDescription(
                                  [
                                    `Baseliner finding: ${item.title}`,
                                    `Key: ${item.finding_key}`,
                                    `Control: ${item.control_id ?? "unknown"}`,
                                    `Severity: ${item.severity}`,
                                    `Asset: ${item.asset_external_id ?? "unknown"}`,
                                    `Status: ${item.status}`,
                                  ].join("\n")
                                );
                                const normalizedSeverity = item.severity.toLowerCase();
                                setTicketSeverity(
                                  normalizedSeverity === "low" ||
                                    normalizedSeverity === "medium" ||
                                    normalizedSeverity === "high" ||
                                    normalizedSeverity === "critical"
                                    ? (normalizedSeverity as "low" | "medium" | "high" | "critical")
                                    : "medium"
                                );
                              }}
                            >
                              Create ticket
                            </Button>
                          </Group>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                    {!(findingsQ.data?.items.length ?? 0) && (
                      <Table.Tr>
                        <Table.Td colSpan={6}>
                          <Text size="sm" c="dimmed">
                            No findings generated yet.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    )}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Tabs.Panel>

            <Tabs.Panel value="mappings" pt="sm">
              <ScrollArea type="auto" h={280}>
                <Table striped withTableBorder withColumnBorders highlightOnHover stickyHeader>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Control</Table.Th>
                      <Table.Th>Title</Table.Th>
                      <Table.Th>Findings</Table.Th>
                      <Table.Th>Open</Table.Th>
                      <Table.Th>Sample assets</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(mappingsQ.data?.items ?? []).map((item) => (
                      <Table.Tr key={`${item.provider}:${item.control_id}`}>
                        <Table.Td>{item.control_id}</Table.Td>
                        <Table.Td>{item.title}</Table.Td>
                        <Table.Td>{item.finding_count}</Table.Td>
                        <Table.Td>{item.open_count}</Table.Td>
                        <Table.Td>{item.sample_assets.join(", ") || "—"}</Table.Td>
                      </Table.Tr>
                    ))}
                    {!(mappingsQ.data?.items.length ?? 0) && (
                      <Table.Tr>
                        <Table.Td colSpan={5}>
                          <Text size="sm" c="dimmed">
                            No control mappings available yet.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    )}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Tabs.Panel>
          </Tabs>
        )}
      </Paper>

      <Modal opened={!!inspectedAsset} onClose={() => setInspectedAsset(null)} title="Asset details" size="lg" centered>
        {inspectedAsset ? (
          <Stack gap="xs">
            <SimpleGrid cols={{ base: 1, md: 2 }}>
              <Text size="sm"><strong>Type:</strong> {inspectedAsset.asset_type}</Text>
              <Text size="sm"><strong>Status:</strong> {inspectedAsset.status ?? "unknown"}</Text>
              <Text size="sm"><strong>Name:</strong> {inspectedAsset.display_name ?? "—"}</Text>
              <Text size="sm"><strong>External ID:</strong> {inspectedAsset.external_id}</Text>
              <Text size="sm"><strong>Discovered:</strong> {new Date(inspectedAsset.discovered_at).toLocaleString()}</Text>
              <Text size="sm"><strong>Last seen:</strong> {new Date(inspectedAsset.last_seen_at).toLocaleString()}</Text>
            </SimpleGrid>
            <Code block>{JSON.stringify(inspectedAsset, null, 2)}</Code>
          </Stack>
        ) : null}
      </Modal>

      <Modal
        opened={!!remediationFinding || !!remediationInsight}
        onClose={() => {
          setRemediationFinding(null);
          setRemediationInsight(null);
          setRemediationPolicyId(null);
          setRemediationDeviceIds([]);
        }}
        title={remediationInsight ? "Remediate insight" : "Remediate finding"}
        size="lg"
        centered
      >
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            {remediationInsight?.title ?? remediationFinding?.title ?? ""}
          </Text>
          {remediationInsight?.summary ? (
            <Alert color="blue" title="Insight summary">
              {remediationInsight.summary}
            </Alert>
          ) : null}
          {!remediationRecommendationsLoading &&
          (remediationFinding || remediationInsight) &&
          remediationRecommendations.length === 0 ? (
            <Alert color="blue" title="No direct policy match found">
              No direct policy match was found for this {remediationMatchSubject}. Select a policy manually if
              remediation is still appropriate.
            </Alert>
          ) : null}
          <Select
            label="Policy"
            placeholder="Select policy"
            data={[
              ...remediationRecommendations.map((item) => ({
                value: item.policy_id,
                label: `${item.policy_name} (${item.execution_detail || item.rationale})`,
              })),
              ...((tenantPoliciesQ.data?.items ?? []) as Array<{ id: string; name?: string | null }>)
                .filter((item) =>
                  !remediationRecommendations.some((x) => x.policy_id === item.id)
                )
                .map((item) => ({ value: item.id, label: item.name || item.id })),
            ]}
            value={remediationPolicyId}
            searchable
            onChange={(value) => setRemediationPolicyId(value)}
          />
          <Group grow>
            <Select
              label="Mode"
              data={[
                { value: "enforce", label: "Enforce" },
                { value: "audit", label: "Audit" },
              ]}
              value={remediationMode}
              onChange={(value) => setRemediationMode((value as "enforce" | "audit") ?? "enforce")}
            />
            <NumberInput
              label="Priority"
              min={0}
              max={1000}
              value={remediationPriority}
              onChange={(value) => setRemediationPriority(Number(value) || 100)}
            />
          </Group>
          <MultiSelect
            label="Target devices (optional)"
            description={
              remediationInsight
                ? "Leave empty to target the affected matched devices from this insight."
                : "Leave empty to apply to all active devices."
            }
            data={((tenantDevicesQ.data?.items ?? []) as Array<{ id: string; hostname?: string | null }>).map((d) => ({
              value: d.id,
              label: d.hostname ? `${d.hostname} (${d.id.slice(0, 8)}…)` : d.id,
            }))}
            value={remediationDeviceIds}
            searchable
            onChange={setRemediationDeviceIds}
          />
          {remediateM.data ? (
            <Alert color="green" title="Remediation queued">
              Assigned {remediateM.data.assigned_count}, updated {remediateM.data.updated_count}, unsupported{" "}
              {remediateM.data.skipped_unsupported_count}.
            </Alert>
          ) : null}
          {remediateM.isError ? (
            <Alert color="red" title="Remediation failed">
              {adminApi.formatAdminError(remediateM.error)}
            </Alert>
          ) : null}
          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => {
                setRemediationFinding(null);
                setRemediationInsight(null);
              }}
            >
              Cancel
            </Button>
            <Button
              onClick={() => remediateM.mutate()}
              disabled={!remediationPolicyId}
              loading={remediateM.isPending}
            >
              Apply remediation
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal
        opened={!!ticketFinding}
        onClose={() => {
          setTicketFinding(null);
          setTicketTitle("");
          setTicketDescription("");
          setTicketProvider("halopsa");
          setTicketSeverity("medium");
        }}
        title="Create ticket from finding"
        size="lg"
        centered
      >
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            {ticketFinding?.title ?? ""}
          </Text>
          <Select
            label="Provider"
            data={availableTicketProviders}
            value={ticketProvider}
            onChange={(value) => setTicketProvider(value ?? "halopsa")}
            disabled={!availableTicketProviders.length}
          />
          {!availableTicketProviders.length ? (
            <Alert color="yellow" title="No ticket integration available">
              Configure and enable HaloPSA integration for this tenant to create external tickets.
            </Alert>
          ) : null}
          <Select
            label="Severity"
            data={[
              { value: "low", label: "Low" },
              { value: "medium", label: "Medium" },
              { value: "high", label: "High" },
              { value: "critical", label: "Critical" },
            ]}
            value={ticketSeverity}
            onChange={(value) =>
              setTicketSeverity(
                (value as "low" | "medium" | "high" | "critical" | null) ?? "medium"
              )
            }
          />
          <TextInput
            label="Title"
            value={ticketTitle}
            onChange={(event) => setTicketTitle(event.currentTarget.value)}
            maxLength={256}
          />
          <Textarea
            label="Description"
            minRows={6}
            autosize
            value={ticketDescription}
            onChange={(event) => setTicketDescription(event.currentTarget.value)}
            maxLength={4096}
          />
          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => {
                setTicketFinding(null);
                setTicketTitle("");
                setTicketDescription("");
                setTicketProvider("halopsa");
                setTicketSeverity("medium");
              }}
            >
              Cancel
            </Button>
            <Button
              onClick={() => createTicketM.mutate()}
              disabled={!availableTicketProviders.length}
              loading={createTicketM.isPending}
            >
              Create ticket
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
