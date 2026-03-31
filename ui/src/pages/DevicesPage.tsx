import {
  Accordion,
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  Modal,
  NumberInput,
  Paper,
  ScrollArea,
  Select,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Tooltip,
  ThemeIcon,
  Title,
  Menu,
} from "@mantine/core";
import {
  IconChecklist,
  IconClock,
  IconAlertTriangle,
  IconDotsVertical,
  IconDeviceDesktop,
  IconInfoCircle,
  IconKey,
  IconPlus,
  IconRocket,
  IconSearch,
  IconShieldCheck,
  IconStack2,
  IconX,
} from "@tabler/icons-react";
import { useDebouncedValue } from "@mantine/hooks";
import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import * as adminApi from "../lib/adminApi";
import { loadSession } from "../lib/auth";
import {
  Link,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { notifications } from "@mantine/notifications";
import RunLibraryScriptModal from "../components/library/RunLibraryScriptModal";
import QueryStateCard from "../components/states/QueryStateCard";
import StatusSignal from "../components/status/StatusSignal";
import {
  complianceSignalMeta,
  healthSignalMeta,
  lifecycleSignalMeta,
  runSignalMeta,
  statusLabel,
} from "../lib/statusSignals";
import classes from "./DevicesPage.module.css";
import workspaceClasses from "../styles/workspaceChrome.module.css";

type DeviceRow = {
  id: string;
  hostname?: string | null;
  device_key?: string | null;
  status?: string | null;
  os?: string | null;
  os_version?: string | null;
  arch?: string | null;
  last_seen_at?: string | null;
  device_group_names?: string[];
  device_group_name?: string | null;
  health?: any;
  last_run?: {
    status?: string | null;
    ended_at?: string | null;
    kind?: string | null;
    summary?: Record<string, any> | null;
  } | null;
};

type ConfirmAction = "revoke" | "delete" | null;
type QuickView = "all" | "needs-attention" | "offline" | "unassigned";

type DevicesQueryState = {
  q: string;
  deviceGroupId: string;
  statusFilter: string;
  activeOnly: boolean;
  sortKey: string;
  quickView: QuickView;
  offset: number;
  selectedDeviceId: string | null;
};

export const AGENT_UPGRADE_TABS = [
  { value: "existing", label: "Use existing release" },
  { value: "quick-release", label: "Quick add release" },
] as const;

export type AgentReleasePickerItem = {
  id: string;
  active: boolean;
};

export function preferredAgentReleaseId(
  releases: AgentReleasePickerItem[],
  selectedReleaseId: string | null
): string | null {
  if (!releases.length) return null;
  const activeRelease = releases.find((release) => release.active) ?? null;
  if (!selectedReleaseId) {
    return activeRelease?.id ?? releases[0]?.id ?? null;
  }
  const selected = releases.find((release) => release.id === selectedReleaseId) ?? null;
  if (selected?.active) return selected.id;
  if (activeRelease && activeRelease.id !== selectedReleaseId) {
    return activeRelease.id;
  }
  return selected?.id ?? activeRelease?.id ?? releases[0]?.id ?? null;
}

const VALID_SORT_KEYS = new Set([
  "last_seen_desc",
  "last_seen_asc",
  "hostname_asc",
]);
const VALID_STATUS_FILTERS = new Set(["all", "active", "deleted"]);
const VALID_QUICK_VIEWS = new Set<QuickView>([
  "all",
  "needs-attention",
  "offline",
  "unassigned",
]);
const INSTALLER_BUNDLE_DOCS_URL =
  "https://docs.baselinerops.com/workflows/devices-inventory-health-actions/#installer-bundle-contents";

function normalizeOffset(value: string | null, limit: number): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed < 0) return 0;
  const floored = Math.floor(parsed);
  return floored - (floored % Math.max(1, limit));
}

export function parseDevicesQueryState(
  params: URLSearchParams,
  limit: number,
): DevicesQueryState {
  const q = params.get("q") ?? "";
  const deviceGroupId = params.get("group") || "all";
  const statusFilter = VALID_STATUS_FILTERS.has(params.get("status") ?? "")
    ? (params.get("status") as string)
    : "all";
  const activeOnly = params.get("activeOnly") === "1";
  const sortCandidate = params.get("sort") ?? "last_seen_desc";
  const sortKey = VALID_SORT_KEYS.has(sortCandidate)
    ? sortCandidate
    : "last_seen_desc";
  const quickCandidate = params.get("quick") as QuickView | null;
  const quickView =
    quickCandidate && VALID_QUICK_VIEWS.has(quickCandidate)
      ? quickCandidate
      : "all";
  const offset = normalizeOffset(params.get("offset"), limit);
  const selectedRaw = (params.get("selected") ?? "").trim();
  const selectedDeviceId = selectedRaw || null;

  return {
    q,
    deviceGroupId,
    statusFilter,
    activeOnly,
    sortKey,
    quickView,
    offset,
    selectedDeviceId,
  };
}

export function buildDevicesQueryStateParams(
  state: DevicesQueryState,
): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q.trim()) params.set("q", state.q.trim());
  if (state.deviceGroupId !== "all") params.set("group", state.deviceGroupId);
  if (state.statusFilter !== "all") params.set("status", state.statusFilter);
  if (state.activeOnly) params.set("activeOnly", "1");
  if (state.sortKey !== "last_seen_desc") params.set("sort", state.sortKey);
  if (state.quickView !== "all") params.set("quick", state.quickView);
  if (state.offset > 0) params.set("offset", String(state.offset));
  if (state.selectedDeviceId) params.set("selected", state.selectedDeviceId);
  return params;
}

function shortValue(value: string | null | undefined, max = 20): string {
  if (!value) return "—";
  if (value.length <= max) return value;
  return `${value.slice(0, max - 1)}…`;
}

function formatAbsoluteTimestamp(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString();
}

function formatRelativeTime(value?: string | null): string {
  if (!value) return "Unknown";
  const ts = new Date(value).getTime();
  if (Number.isNaN(ts)) return "Unknown";
  const deltaSeconds = Math.round((ts - Date.now()) / 1000);
  const absSeconds = Math.abs(deltaSeconds);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

  if (absSeconds < 60) return rtf.format(deltaSeconds, "second");
  if (absSeconds < 3600)
    return rtf.format(Math.round(deltaSeconds / 60), "minute");
  if (absSeconds < 86400)
    return rtf.format(Math.round(deltaSeconds / 3600), "hour");
  return rtf.format(Math.round(deltaSeconds / 86400), "day");
}

export default function DevicesPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const limit = 50;
  const initialState = parseDevicesQueryState(searchParams, limit);

  const [q, setQ] = useState(initialState.q);
  const [debouncedQ] = useDebouncedValue(q, 300);
  const [offset, setOffset] = useState(initialState.offset);
  const [deviceGroupId, setDeviceGroupId] = useState<string>(
    initialState.deviceGroupId,
  );
  const [statusFilter, setStatusFilter] = useState<string>(
    initialState.statusFilter,
  );
  const [activeOnly, setActiveOnly] = useState(initialState.activeOnly);
  const [sortKey, setSortKey] = useState<string>(initialState.sortKey);
  const [quickView, setQuickView] = useState<QuickView>(initialState.quickView);

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(
    initialState.selectedDeviceId,
  );

  const [assignPolicyOpen, setAssignPolicyOpen] = useState(false);
  const [moveGroupOpen, setMoveGroupOpen] = useState(false);
  const [addDeviceOpen, setAddDeviceOpen] = useState(false);
  const [runScriptOpen, setRunScriptOpen] = useState(false);
  const [agentUpgradeOpen, setAgentUpgradeOpen] = useState(false);
  const [agentUpgradeTab, setAgentUpgradeTab] = useState<
    "existing" | "quick-release"
  >("existing");
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const [confirmText, setConfirmText] = useState("");
  const [selectedReleaseId, setSelectedReleaseId] = useState<string | null>(
    null,
  );
  const [rolloutParallel, setRolloutParallel] = useState<number>(25);
  const [newReleaseVersion, setNewReleaseVersion] = useState("");
  const [newReleaseUrl, setNewReleaseUrl] = useState("");
  const [newReleaseSha, setNewReleaseSha] = useState("");

  const [policyId, setPolicyId] = useState<string | null>(null);
  const [targetGroupId, setTargetGroupId] = useState<string | null>(null);

  const [bundleTokenKind, setBundleTokenKind] = useState<"single" | "bulk">(
    "single",
  );
  const [bundleMaxUses, setBundleMaxUses] = useState<number | "">("");
  const [bundleDeviceKey, setBundleDeviceKey] = useState("");
  const [bundleIdentityMode, setBundleIdentityMode] = useState<
    "hostname" | "explicit"
  >("hostname");

  const [tokenKind, setTokenKind] = useState<"single" | "bulk">("single");
  const [tokenMaxUses, setTokenMaxUses] = useState<number | "">("");
  const [tokenNote, setTokenNote] = useState("");
  const [tokenGroupId, setTokenGroupId] = useState<string | null>(null);
  const [createdToken, setCreatedToken] =
    useState<adminApi.CreateEnrollTokenResponse | null>(null);

  const qc = useQueryClient();
  const tenantId = loadSession()?.tenantId ?? "";

  const effectiveStatus = activeOnly
    ? "active"
    : statusFilter === "all"
      ? undefined
      : statusFilter;

  const devicesQuery = useQuery({
    queryKey: [
      "devices",
      tenantId,
      {
        limit,
        offset,
        include_health: true,
        q: debouncedQ,
        device_group_id: deviceGroupId,
        status: effectiveStatus,
        sort: sortKey,
      },
    ],
    queryFn: () =>
      api.listDevices({
        limit,
        offset,
        include_health: true,
        q: debouncedQ,
        device_group_id: deviceGroupId === "all" ? undefined : deviceGroupId,
        status: effectiveStatus,
        sort: sortKey,
      }),
    staleTime: 1000 * 60 * 5,
    refetchOnWindowFocus: false,
  });

  const items = (devicesQuery.data?.items ?? []) as DeviceRow[];
  const total =
    typeof devicesQuery.data?.total === "number"
      ? devicesQuery.data.total
      : items.length;
  const visibleItems = useMemo(() => {
    if (quickView === "all") return items;
    if (quickView === "needs-attention") {
      return items.filter((device) => {
        const health = String(
          device.health?.status ?? device.health ?? "",
        ).toLowerCase();
        const run = String(device.last_run?.status ?? "").toLowerCase();
        return (
          health === "warn" ||
          health === "offline" ||
          run === "failed" ||
          device.status !== "active"
        );
      });
    }
    if (quickView === "offline") {
      return items.filter((device) => {
        const health = String(
          device.health?.status ?? device.health ?? "",
        ).toLowerCase();
        return health === "offline" || device.status === "deleted";
      });
    }
    return items.filter((device) => {
      const groups = Array.isArray(device.device_group_names)
        ? device.device_group_names.filter(Boolean)
        : device.device_group_name
          ? [device.device_group_name]
          : [];
      return groups.length === 0;
    });
  }, [items, quickView]);
  const hasFilterOverrides =
    !!q.trim() ||
    deviceGroupId !== "all" ||
    statusFilter !== "all" ||
    activeOnly ||
    sortKey !== "last_seen_desc" ||
    quickView !== "all";

  const deviceGroupsQuery = useQuery({
    queryKey: ["device-groups", tenantId],
    queryFn: () => api.listDeviceGroups(tenantId, { limit: 200, offset: 0 }),
    enabled: !!tenantId,
  });

  const policiesQuery = useQuery({
    queryKey: ["policies", tenantId],
    queryFn: () =>
      api.listPolicies({ limit: 200, offset: 0, include_inactive: true }),
    enabled: !!tenantId,
  });

  const agentReleasesQuery = useQuery({
    queryKey: ["agent-releases", tenantId],
    queryFn: () =>
      adminApi.listAgentReleases(tenantId, { limit: 200, offset: 0 }),
    enabled: !!tenantId,
  });

  const agentRolloutsQuery = useQuery({
    queryKey: ["agent-rollouts", tenantId],
    queryFn: () =>
      adminApi.listAgentRollouts(tenantId, { limit: 10, offset: 0 }),
    enabled: !!tenantId && agentUpgradeOpen,
    refetchInterval: 10000,
  });
  const agentReleaseItems = agentReleasesQuery.data?.items ?? [];
  const selectedRelease =
    agentReleaseItems.find((release) => release.id === selectedReleaseId) ??
    null;

  useEffect(() => {
    const parsed = parseDevicesQueryState(
      new URLSearchParams(location.search),
      limit,
    );
    setQ((prev) => (prev !== parsed.q ? parsed.q : prev));
    setDeviceGroupId((prev) =>
      prev !== parsed.deviceGroupId ? parsed.deviceGroupId : prev,
    );
    setStatusFilter((prev) =>
      prev !== parsed.statusFilter ? parsed.statusFilter : prev,
    );
    setActiveOnly((prev) =>
      prev !== parsed.activeOnly ? parsed.activeOnly : prev,
    );
    setSortKey((prev) => (prev !== parsed.sortKey ? parsed.sortKey : prev));
    setQuickView((prev) =>
      prev !== parsed.quickView ? parsed.quickView : prev,
    );
    setOffset((prev) => (prev !== parsed.offset ? parsed.offset : prev));
    setSelectedDeviceId((prev) =>
      prev !== parsed.selectedDeviceId ? parsed.selectedDeviceId : prev,
    );
  }, [location.search, limit]);

  useEffect(() => {
    const nextParams = buildDevicesQueryStateParams({
      q,
      deviceGroupId,
      statusFilter,
      activeOnly,
      sortKey,
      quickView,
      offset,
      selectedDeviceId,
    });
    const current = new URLSearchParams(location.search).toString();
    const next = nextParams.toString();
    if (next !== current) {
      setSearchParams(nextParams, { replace: true });
    }
  }, [
    q,
    deviceGroupId,
    statusFilter,
    activeOnly,
    sortKey,
    quickView,
    offset,
    selectedDeviceId,
    location.search,
    setSearchParams,
  ]);

  useEffect(() => {
    setOffset(0);
  }, [debouncedQ, deviceGroupId, statusFilter, sortKey, activeOnly, quickView]);

  useEffect(() => {
    const visibleIds = new Set(visibleItems.map((item) => item.id));
    setSelectedIds((prev) => prev.filter((id) => visibleIds.has(id)));
  }, [visibleItems]);

  useEffect(() => {
    if (!visibleItems.length) {
      setSelectedDeviceId(null);
      return;
    }
    if (
      !selectedDeviceId ||
      !visibleItems.some((item) => item.id === selectedDeviceId)
    ) {
      setSelectedDeviceId(visibleItems[0].id);
    }
  }, [visibleItems, selectedDeviceId]);

  useEffect(() => {
    if (!addDeviceOpen) setCreatedToken(null);
  }, [addDeviceOpen]);

  useEffect(() => {
    if (agentUpgradeOpen) return;
    setAgentUpgradeTab("existing");
  }, [agentUpgradeOpen]);

  useEffect(() => {
    if (!agentUpgradeOpen) return;
    const preferred = preferredAgentReleaseId(
      agentReleaseItems.map((release) => ({
        id: release.id,
        active: release.active,
      })),
      selectedReleaseId
    );
    if (preferred && preferred !== selectedReleaseId) {
      setSelectedReleaseId(preferred);
    }
  }, [agentUpgradeOpen, selectedReleaseId, agentReleaseItems]);

  useEffect(() => {
    if (!selectedReleaseId) return;
    const knownIds = new Set(agentReleaseItems.map((row) => row.id));
    if (knownIds.size > 0 && !knownIds.has(selectedReleaseId)) {
      setSelectedReleaseId(null);
    }
  }, [selectedReleaseId, agentReleaseItems]);

  const selectedDevice = useMemo(
    () => visibleItems.find((item) => item.id === selectedDeviceId) ?? null,
    [visibleItems, selectedDeviceId],
  );

  const selectedInViewCount = visibleItems.reduce(
    (acc, item) => acc + (selectedIds.includes(item.id) ? 1 : 0),
    0,
  );
  const allVisibleSelected =
    visibleItems.length > 0 && selectedInViewCount === visibleItems.length;
  const someVisibleSelected = selectedInViewCount > 0 && !allVisibleSelected;

  const deviceGroups =
    (deviceGroupsQuery.data as any)?.items ??
    (deviceGroupsQuery.data as any)?.device_groups ??
    [];
  const deviceGroupOptions = [
    { value: "all", label: "All groups" },
    ...deviceGroups.map((group: any) => ({
      value: String(group.id),
      label: String(group.name ?? group.id),
    })),
  ];
  const policyOptions = ((policiesQuery.data as any)?.items ?? []).map(
    (policy: any) => ({
      value: String(policy.id),
      label: String(policy.name ?? policy.id),
    }),
  );

  const runBulkAction = async (
    action: () => Promise<any>,
    successMessage: string,
  ) => {
    try {
      await action();
      setSelectedIds([]);
      await qc.invalidateQueries({ queryKey: ["devices"] });
      notifications.show({
        title: "Success",
        message: (
          <Group gap="xs" wrap="wrap">
            <Text size="sm">{successMessage}</Text>
            <Button
              size="compact-xs"
              variant="subtle"
              onClick={() => navigate("/logs?tab=runs")}
            >
              Open Runs & Logs
            </Button>
          </Group>
        ),
      });
    } catch (err: any) {
      notifications.show({
        title: "Action failed",
        message: String(err?.detail || err?.message || err),
        color: "red",
      });
    }
  };

  const queueCommandForDevices = async (
    label: string,
    deviceIds: string[],
    command: { type: string; priority?: number; payload?: Record<string, any> },
    options: { clearSelection?: boolean } = {},
  ) => {
    if (!tenantId) {
      notifications.show({
        title: "Tenant required",
        message: "Select a tenant first.",
      });
      return;
    }
    const uniqueDeviceIds = Array.from(new Set(deviceIds.filter(Boolean)));
    if (!uniqueDeviceIds.length) {
      notifications.show({
        title: "No devices selected",
        message: "Select at least one device.",
      });
      return;
    }

    try {
      const records = await Promise.all(
        uniqueDeviceIds.map((deviceId) =>
          adminApi.enqueueDeviceCommand(tenantId, deviceId, {
            type: command.type,
            priority: command.priority,
            payload: {
              ...(command.payload ?? {}),
              source:
                command.payload?.source ??
                `devices_page.${uniqueDeviceIds.length === 1 ? "single" : "bulk"}`,
            },
          }),
        ),
      );

      if (options.clearSelection ?? true) {
        setSelectedIds([]);
      }
      await qc.invalidateQueries({ queryKey: ["devices"] });
      notifications.show({
        title: `${label} queued`,
        message: (
          <Group gap="xs" wrap="wrap">
            <Text size="sm">
              Queued {records.length} command{records.length === 1 ? "" : "s"}{" "}
              across {uniqueDeviceIds.length} device
              {uniqueDeviceIds.length === 1 ? "" : "s"}.
            </Text>
            <Button
              size="compact-xs"
              variant="subtle"
              onClick={() => navigate("/logs?tab=runs")}
            >
              Open Runs & Logs
            </Button>
          </Group>
        ),
        color: "olive",
      });
    } catch (err: any) {
      notifications.show({
        title: `${label} failed`,
        message: String(err?.detail || err?.message || err),
        color: "red",
      });
    }
  };

  const openRunScriptForDevices = (deviceIds: string[]) => {
    const unique = Array.from(new Set(deviceIds.filter(Boolean)));
    if (!unique.length) {
      notifications.show({
        title: "No devices selected",
        message: "Select at least one device.",
      });
      return;
    }
    setSelectedIds(unique);
    setRunScriptOpen(true);
  };

  const handleAssignPolicy = async () => {
    if (!policyId) {
      notifications.show({
        title: "Policy required",
        message: "Select a policy first.",
      });
      return;
    }
    await runBulkAction(
      () =>
        Promise.all(
          selectedIds.map((id) =>
            api.assignPolicyTarget({
              target_kind: "device",
              target_id: id,
              policy_id: policyId,
              priority: 50,
              mode: "enforce",
              active: true,
            }),
          ),
        ),
      "Policy assigned to selected devices.",
    );
    setAssignPolicyOpen(false);
  };

  const handleMoveGroup = async () => {
    if (!tenantId || !targetGroupId) {
      notifications.show({
        title: "Group required",
        message: "Select a device group first.",
      });
      return;
    }
    await runBulkAction(
      () =>
        api.addDeviceGroupMembers(tenantId, targetGroupId, {
          device_ids: selectedIds,
        }),
      "Devices moved to group.",
    );
    setMoveGroupOpen(false);
  };

  const handleDownloadBundle = async () => {
    if (!tenantId) {
      notifications.show({
        title: "Tenant required",
        message: "Select a tenant first.",
      });
      return;
    }
    const explicitDeviceKey = bundleDeviceKey.trim();
    if (bundleIdentityMode === "explicit" && !explicitDeviceKey) {
      notifications.show({
        title: "Device key required",
        message: "Enter a device key override or switch to hostname mode.",
      });
      return;
    }
    if (bundleTokenKind === "bulk") {
      if (!bundleMaxUses || Number(bundleMaxUses) < 1) {
        notifications.show({
          title: "Max uses required",
          message: "Bulk bundles require a max uses value.",
        });
        return;
      }
    }

    try {
      const blob = await api.generateAgentInstaller(tenantId, {
        enroll_token_kind: bundleTokenKind,
        max_uses:
          bundleTokenKind === "bulk" ? Number(bundleMaxUses) : undefined,
        device_key:
          bundleIdentityMode === "explicit" ? explicitDeviceKey : undefined,
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "baseliner-agent.zip";
      link.click();
      URL.revokeObjectURL(url);
      notifications.show({
        title: "Bundle ready",
        message: "Installer bundle downloaded.",
      });
    } catch (err: any) {
      notifications.show({
        title: "Bundle failed",
        message: String(err?.detail || err?.message || err),
        color: "red",
      });
    }
  };

  const handleCreateEnrollToken = async () => {
    if (!tenantId) {
      notifications.show({
        title: "Tenant required",
        message: "Select a tenant first.",
      });
      return;
    }
    if (tokenKind === "bulk" && (!tokenMaxUses || Number(tokenMaxUses) < 1)) {
      notifications.show({
        title: "Max uses required",
        message: "Bulk tokens require a max uses value.",
      });
      return;
    }
    try {
      const resp = await adminApi.createEnrollToken(tenantId, {
        kind: tokenKind,
        max_uses: tokenKind === "bulk" ? Number(tokenMaxUses) : undefined,
        note: tokenNote.trim() || undefined,
        device_group_id: tokenGroupId ?? undefined,
      });
      setCreatedToken(resp);
      notifications.show({
        title: "Enroll token created",
        message: "Token generated.",
      });
    } catch (err: any) {
      notifications.show({
        title: "Token failed",
        message: String(err?.detail || err?.message || err),
        color: "red",
      });
    }
  };

  const handleRunScript = async (
    scriptId: string,
    params: Record<string, any>,
  ) => {
    if (!tenantId) {
      notifications.show({
        title: "Tenant required",
        message: "Select a tenant first.",
      });
      return;
    }
    await runBulkAction(
      () =>
        adminApi.enqueueRunLibraryScript(
          tenantId,
          selectedIds,
          scriptId,
          params,
        ),
      `Script queued for ${selectedIds.length} device(s).`,
    );
    setRunScriptOpen(false);
  };

  const handleLaunchAgentUpgrade = async () => {
    if (!tenantId) {
      notifications.show({
        title: "Tenant required",
        message: "Select a tenant first.",
      });
      return;
    }
    if (!selectedReleaseId) {
      notifications.show({
        title: "Release required",
        message: "Select an agent release first.",
      });
      return;
    }
    if (!selectedIds.length) {
      notifications.show({
        title: "No devices selected",
        message: "Select at least one device.",
      });
      return;
    }
    try {
      await adminApi.createAgentRollout(tenantId, {
        release_id: selectedReleaseId,
        device_ids: selectedIds,
        max_parallel: Math.max(1, Number(rolloutParallel || 1)),
      });
      notifications.show({
        title: "Agent rollout started",
        message: `Upgrade rollout queued for ${selectedIds.length} device(s).`,
      });
      setAgentUpgradeOpen(false);
      await agentRolloutsQuery.refetch();
    } catch (err: any) {
      notifications.show({
        title: "Upgrade failed",
        message: String(err?.detail || err?.message || err),
        color: "red",
      });
    }
  };

  const handleCreateRelease = async () => {
    if (!tenantId) return;
    if (
      !newReleaseVersion.trim() ||
      !newReleaseUrl.trim() ||
      !newReleaseSha.trim()
    ) {
      notifications.show({
        title: "Missing release fields",
        message: "Version, download URL, and SHA256 are required.",
        color: "red",
      });
      return;
    }
    try {
      const created = await adminApi.createAgentRelease(tenantId, {
        version: newReleaseVersion.trim(),
        channel: "stable",
        artifact_storage_key: newReleaseUrl.trim(),
        sha256: newReleaseSha.trim().toLowerCase(),
        installer_kind: "powershell_installer",
        active: true,
      });
      notifications.show({
        title: "Release created",
        message: `Added ${created.release.version}.`,
      });
      setNewReleaseVersion("");
      setNewReleaseUrl("");
      setNewReleaseSha("");
      await agentReleasesQuery.refetch();
      setSelectedReleaseId(created.release.id);
      setAgentUpgradeTab("existing");
    } catch (err: any) {
      notifications.show({
        title: "Create release failed",
        message: String(err?.detail || err?.message || err),
        color: "red",
      });
    }
  };

  const handleConfirmedAction = async () => {
    if (confirmText.trim().toLowerCase() !== "confirm") return;
    if (confirmAction === "revoke") {
      await runBulkAction(
        () => Promise.all(selectedIds.map((id) => api.revokeDeviceToken(id))),
        "Tokens revoked for selected devices.",
      );
    }
    if (confirmAction === "delete") {
      await runBulkAction(
        () => Promise.all(selectedIds.map((id) => api.deleteDevice(id))),
        "Selected devices deleted.",
      );
    }
    setConfirmAction(null);
    setConfirmText("");
  };

  if (devicesQuery.isLoading) {
    return (
      <Card withBorder radius="lg" padding="md">
        <Title order={2} m={0} fz={18} c="gray.9">
          Devices
        </Title>
        <Text size="sm" c="dimmed" mt="xs">
          Loading device inventory...
        </Text>
      </Card>
    );
  }

  if (devicesQuery.isError) {
    return (
      <QueryStateCard
        title="Unable to load devices"
        message="We couldn't load device inventory. Retry to try again."
        onRetry={() => devicesQuery.refetch()}
        technicalDetails={devicesQuery.error}
      />
    );
  }

  return (
    <Stack gap="md">
      <Modal
        opened={assignPolicyOpen}
        onClose={() => setAssignPolicyOpen(false)}
        title="Assign policy"
        centered
      >
        <Stack>
          <Select
            label="Policy"
            placeholder="Select policy"
            data={policyOptions}
            value={policyId}
            onChange={setPolicyId}
            searchable
            nothingFoundMessage="No policies found"
          />
          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => setAssignPolicyOpen(false)}
            >
              Cancel
            </Button>
            <Button onClick={handleAssignPolicy} disabled={!policyId}>
              Assign
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={moveGroupOpen}
        onClose={() => setMoveGroupOpen(false)}
        title="Move to group"
        centered
      >
        <Stack>
          <Select
            label="Device group"
            placeholder="Select group"
            data={deviceGroupOptions.filter((opt) => opt.value !== "all")}
            value={targetGroupId}
            onChange={setTargetGroupId}
            searchable
            nothingFoundMessage="No groups found"
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setMoveGroupOpen(false)}>
              Cancel
            </Button>
            <Button onClick={handleMoveGroup} disabled={!targetGroupId}>
              Move
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={addDeviceOpen}
        onClose={() => setAddDeviceOpen(false)}
        title="Add device"
        size="xl"
        centered
        classNames={{
          content: classes.addDeviceModal,
          header: classes.addDeviceModalHeader,
          title: classes.addDeviceModalTitle,
          body: classes.addDeviceModalBody,
        }}
      >
        <Tabs defaultValue="bundle" variant="unstyled">
          <Tabs.List className={classes.addDeviceTabList}>
            <Tabs.Tab value="bundle" className={classes.addDeviceTab}>
              Installer bundle
            </Tabs.Tab>
            <Tabs.Tab value="token" className={classes.addDeviceTab}>
              Enrollment token
            </Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="bundle" pt="md">
            <SimpleGrid cols={{ base: 1, md: 12 }} spacing="sm">
              <Stack gap="sm" style={{ gridColumn: "span 7" }}>
                <Card
                  withBorder
                  radius="lg"
                  className={classes.addDeviceSurface}
                >
                  <Stack gap="md">
                    <Group justify="space-between" align="center" wrap="wrap">
                      <Group gap="xs">
                        <ThemeIcon variant="light" color="olive" radius="xl">
                          <IconChecklist size={16} />
                        </ThemeIcon>
                        <Text fw={700}>Bundle profile</Text>
                      </Group>
                      <Badge color="olive" variant="light">
                        Ready-to-run package
                      </Badge>
                    </Group>
                    <Text size="sm" c="dimmed">
                      Configure enrollment mode, then download the package for
                      endpoint install.
                    </Text>
                    <SegmentedControl
                      fullWidth
                      value={bundleTokenKind}
                      onChange={(value) =>
                        setBundleTokenKind(value as "single" | "bulk")
                      }
                      data={[
                        { value: "single", label: "Single enroll" },
                        { value: "bulk", label: "Bulk enroll" },
                      ]}
                    />
                    {bundleTokenKind === "bulk" ? (
                      <NumberInput
                        label="Max enrollments"
                        description="Upper bound for how many endpoints can consume this bundle."
                        min={1}
                        value={bundleMaxUses}
                        onChange={(value) =>
                          setBundleMaxUses(
                            typeof value === "number" ? value : "",
                          )
                        }
                      />
                    ) : null}
                    <Divider />
                    <Stack gap="xs">
                      <Group justify="space-between" align="center" wrap="wrap">
                        <Text fw={600}>Device identity strategy</Text>
                        <SegmentedControl
                          value={bundleIdentityMode}
                          onChange={(value) =>
                            setBundleIdentityMode(
                              (value as "hostname" | "explicit") ?? "hostname",
                            )
                          }
                          data={[
                            { value: "hostname", label: "Use hostname" },
                            { value: "explicit", label: "Override key" },
                          ]}
                          size="xs"
                        />
                      </Group>
                      {bundleIdentityMode === "explicit" ? (
                        <TextInput
                          label="Device key override"
                          placeholder="dbcheck-rack-a-node-1"
                          value={bundleDeviceKey}
                          onChange={(e) =>
                            setBundleDeviceKey(e.currentTarget.value)
                          }
                        />
                      ) : (
                        <Alert
                          color="blue"
                          variant="light"
                          title="No fixed device key needed"
                        >
                          Each endpoint derives its device key from local
                          hostname at install time.
                        </Alert>
                      )}
                    </Stack>
                    <Accordion variant="separated" className={classes.bundleDisclosure}>
                      <Accordion.Item value="contents">
                        <Accordion.Control icon={<IconStack2 size={15} />}>
                          <Stack gap={2}>
                            <Text fw={600} size="sm">
                              Bundle contents
                            </Text>
                            <Text size="xs" c="dimmed">
                              4 core artifacts plus runtime libraries.
                            </Text>
                          </Stack>
                        </Accordion.Control>
                        <Accordion.Panel>
                          <Stack gap="xs">
                            <Paper
                              withBorder
                              p="xs"
                              radius="md"
                              className={classes.bundleItem}
                            >
                              <Group justify="space-between" wrap="wrap">
                                <Text fw={600} size="sm" ff="monospace">
                                  agent/baseliner-agent.exe
                                </Text>
                                <Text size="xs" c="dimmed">
                                  Agent executable
                                </Text>
                              </Group>
                            </Paper>
                            <Paper
                              withBorder
                              p="xs"
                              radius="md"
                              className={classes.bundleItem}
                            >
                              <Group justify="space-between" wrap="wrap">
                                <Text fw={600} size="sm" ff="monospace">
                                  agent/_internal/*
                                </Text>
                                <Text size="xs" c="dimmed">
                                  Runtime dependencies
                                </Text>
                              </Group>
                            </Paper>
                            <Paper
                              withBorder
                              p="xs"
                              radius="md"
                              className={classes.bundleItem}
                            >
                              <Group justify="space-between" wrap="wrap">
                                <Text fw={600} size="sm" ff="monospace">
                                  agent/Install-BaselinerAgent.ps1
                                </Text>
                                <Text size="xs" c="dimmed">
                                  Install + enroll script
                                </Text>
                              </Group>
                            </Paper>
                            <Paper
                              withBorder
                              p="xs"
                              radius="md"
                              className={classes.bundleItem}
                            >
                              <Group justify="space-between" wrap="wrap">
                                <Text fw={600} size="sm" ff="monospace">
                                  agent.toml + install-tenant.ps1
                                </Text>
                                <Text size="xs" c="dimmed">
                                  Tenant config wrapper
                                </Text>
                              </Group>
                            </Paper>
                            <Text size="xs" c="dimmed">
                              Canonical list:{" "}
                              <Anchor
                                href={INSTALLER_BUNDLE_DOCS_URL}
                                target="_blank"
                                rel="noreferrer"
                              >
                                Devices docs
                              </Anchor>
                              .
                            </Text>
                          </Stack>
                        </Accordion.Panel>
                      </Accordion.Item>
                    </Accordion>
                  </Stack>
                </Card>
              </Stack>

              <Stack gap="sm" style={{ gridColumn: "span 5" }}>
                <Card
                  withBorder
                  radius="lg"
                  className={`${classes.addDeviceActionRail} ${classes.addDeviceBundleActionRail}`}
                >
                  <Stack gap="sm">
                    <Group gap="xs">
                      <ThemeIcon variant="light" color="teal" radius="xl">
                        <IconDeviceDesktop size={16} />
                      </ThemeIcon>
                      <Text fw={700}>Deployment snapshot</Text>
                    </Group>
                    <Text size="sm" c="dimmed">
                      Review enrollment settings before downloading the
                      installer bundle.
                    </Text>
                    <Paper
                      withBorder
                      radius="md"
                      p="sm"
                      className={classes.snapshotRow}
                    >
                      <Group justify="space-between">
                        <Text size="sm" c="dimmed">
                          Enrollment mode
                        </Text>
                        <Badge
                          color={
                            bundleTokenKind === "bulk" ? "orange" : "olive"
                          }
                          variant="light"
                        >
                          {bundleTokenKind === "bulk" ? "Bulk" : "Single"}
                        </Badge>
                      </Group>
                    </Paper>
                    {bundleTokenKind === "bulk" ? (
                      <Paper
                        withBorder
                        radius="md"
                        p="sm"
                        className={classes.snapshotRow}
                      >
                        <Group justify="space-between">
                          <Text size="sm" c="dimmed">
                            Max enrollments
                          </Text>
                          <Text fw={700}>{bundleMaxUses || "Unset"}</Text>
                        </Group>
                      </Paper>
                    ) : null}
                    <Paper
                      withBorder
                      radius="md"
                      p="sm"
                      className={classes.snapshotRow}
                    >
                      <Group justify="space-between">
                        <Text size="sm" c="dimmed">
                          Identity mode
                        </Text>
                        <Group gap={6}>
                          <IconKey size={14} />
                          <Text fw={700} size="sm">
                            {bundleIdentityMode === "explicit"
                              ? "Override key"
                              : "Hostname-derived"}
                          </Text>
                        </Group>
                      </Group>
                    </Paper>
                    <Alert color="blue" variant="light" title="Enrollment note">
                      {bundleTokenKind === "bulk"
                        ? "Bulk mode uses token ID + secret; endpoints are not bound to one fixed device key."
                        : "Single mode produces one-use enrollment for tightly scoped installs."}
                    </Alert>
                    <Button
                      fullWidth
                      color="olive"
                      leftSection={<IconRocket size={15} />}
                      onClick={handleDownloadBundle}
                    >
                      Download installer bundle
                    </Button>
                  </Stack>
                </Card>
              </Stack>
            </SimpleGrid>
          </Tabs.Panel>

          <Tabs.Panel value="token" pt="md">
            <SimpleGrid cols={{ base: 1, md: 12 }} spacing="md">
              <Card
                withBorder
                radius="lg"
                className={classes.addDeviceSurface}
                style={{ gridColumn: "span 8" }}
              >
                <Stack>
                  <Group justify="space-between" wrap="wrap">
                    <Group gap="xs">
                      <ThemeIcon variant="light" color="olive" radius="xl">
                        <IconShieldCheck size={16} />
                      </ThemeIcon>
                      <Text fw={700}>Create enrollment token</Text>
                    </Group>
                    <Badge color="gray" variant="light">
                      Shown once on creation
                    </Badge>
                  </Group>
                  <Select
                    label="Token type"
                    data={[
                      { value: "single", label: "Single use" },
                      { value: "bulk", label: "Bulk (multi-use)" },
                    ]}
                    value={tokenKind}
                    onChange={(value) =>
                      setTokenKind((value as "single" | "bulk") ?? "single")
                    }
                  />
                  {tokenKind === "bulk" ? (
                    <NumberInput
                      label="Max uses"
                      min={1}
                      value={tokenMaxUses}
                      onChange={(value) =>
                        setTokenMaxUses(typeof value === "number" ? value : "")
                      }
                    />
                  ) : null}
                  <Select
                    label="Device group (optional)"
                    data={deviceGroupOptions.filter(
                      (opt) => opt.value !== "all",
                    )}
                    value={tokenGroupId}
                    onChange={setTokenGroupId}
                    clearable
                  />
                  <TextInput
                    label="Note (optional)"
                    value={tokenNote}
                    onChange={(e) => setTokenNote(e.currentTarget.value)}
                  />
                  <Group justify="flex-end">
                    <Button color="olive" onClick={handleCreateEnrollToken}>
                      Create token
                    </Button>
                  </Group>
                </Stack>
              </Card>

              <Card
                withBorder
                radius="lg"
                className={classes.addDeviceActionRail}
                style={{ gridColumn: "span 4" }}
              >
                <Stack>
                  <Text fw={700}>Token output</Text>
                  <Text size="sm" c="dimmed">
                    Token values are only shown one time. Capture and store in
                    your password vault.
                  </Text>
                  {createdToken ? (
                    <Alert color="olive" title="New token">
                      <Stack gap={4}>
                        <Text size="sm">Token: {createdToken.token}</Text>
                        {createdToken.kind === "bulk" &&
                        createdToken.token_id ? (
                          <Text size="sm">
                            Bulk token ID: {createdToken.token_id}
                          </Text>
                        ) : null}
                        {createdToken.bulk_secret ? (
                          <Text size="sm">
                            Bulk secret: {createdToken.bulk_secret}
                          </Text>
                        ) : null}
                        {createdToken.bulk_token_instructions ? (
                          <Text size="sm">
                            {createdToken.bulk_token_instructions}
                          </Text>
                        ) : null}
                      </Stack>
                    </Alert>
                  ) : (
                    <Paper
                      withBorder
                      radius="md"
                      p="sm"
                      className={classes.snapshotRow}
                    >
                      <Text size="sm" c="dimmed">
                        Generate a token to view it here.
                      </Text>
                    </Paper>
                  )}
                </Stack>
              </Card>
            </SimpleGrid>
          </Tabs.Panel>
        </Tabs>
      </Modal>

      <Modal
        opened={confirmAction !== null}
        onClose={() => {
          setConfirmAction(null);
          setConfirmText("");
        }}
        title={
          confirmAction === "delete"
            ? "Delete selected devices"
            : "Revoke tokens for selected devices"
        }
        centered
      >
        <Stack>
          <Text size="sm" c="dimmed">
            Type{" "}
            <Text span fw={700}>
              confirm
            </Text>{" "}
            to continue.
          </Text>
          <TextInput
            value={confirmText}
            onChange={(event) => setConfirmText(event.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConfirmAction(null)}>
              Cancel
            </Button>
            <Button
              color={confirmAction === "delete" ? "red" : "orange"}
              disabled={confirmText.trim().toLowerCase() !== "confirm"}
              onClick={() => void handleConfirmedAction()}
            >
              Continue
            </Button>
          </Group>
        </Stack>
      </Modal>

      <RunLibraryScriptModal
        opened={runScriptOpen}
        onClose={() => setRunScriptOpen(false)}
        onSubmit={handleRunScript}
        deviceCount={selectedIds.length}
      />

      <Modal
        opened={agentUpgradeOpen}
        onClose={() => setAgentUpgradeOpen(false)}
        title="Upgrade Baseliner Agent"
        size="xl"
        centered
      >
        <Stack gap="lg">
          <Text size="sm" c="dimmed">
            Queue a tracked agent rollout for the selected devices. Use an
            existing release by default, or switch to Quick add when you need
            to register a new artifact first.
          </Text>

          <Tabs
            value={agentUpgradeTab}
            onChange={(value) =>
              setAgentUpgradeTab(
                (value as "existing" | "quick-release") ?? "existing",
              )
            }
          >
            <Tabs.List grow>
              {AGENT_UPGRADE_TABS.map((tab) => (
                <Tabs.Tab
                  key={tab.value}
                  value={tab.value}
                  leftSection={
                    tab.value === "existing" ? (
                      <IconChecklist size={15} />
                    ) : (
                      <IconPlus size={15} />
                    )
                  }
                >
                  {tab.label}
                </Tabs.Tab>
              ))}
            </Tabs.List>

            <Tabs.Panel value="existing" pt="md">
              <Stack gap="sm">
                <Select
                  label="Release catalog"
                  placeholder="Select agent release"
                  value={selectedReleaseId}
                  onChange={setSelectedReleaseId}
                  data={agentReleaseItems.map((release) => ({
                    value: release.id,
                    label: `${release.version} • ${release.channel} • ${release.installer_kind}`,
                  }))}
                  searchable
                  nothingFoundMessage="No releases found"
                />
                <Paper withBorder radius="md" p="sm">
                  {selectedRelease ? (
                    <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
                      <div>
                        <Text size="xs" c="dimmed">
                          Selected release
                        </Text>
                        <Text fw={700}>{selectedRelease.version}</Text>
                      </div>
                      <div>
                        <Text size="xs" c="dimmed">
                          Channel
                        </Text>
                        <Text fw={600}>{selectedRelease.channel}</Text>
                      </div>
                      <div>
                        <Text size="xs" c="dimmed">
                          Installer
                        </Text>
                        <Text fw={600}>{selectedRelease.installer_kind}</Text>
                      </div>
                      <div>
                        <Text size="xs" c="dimmed">
                          SHA256
                        </Text>
                        <Text fw={600}>{selectedRelease.sha256.slice(0, 12)}...</Text>
                      </div>
                    </SimpleGrid>
                  ) : (
                    <Text size="sm" c="dimmed">
                      Pick a release to review the rollout payload.
                    </Text>
                  )}
                </Paper>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="quick-release" pt="md">
              <Paper withBorder radius="md" p="sm">
                <Stack gap="xs">
                  <Text size="sm" fw={600}>
                    Register a release, then launch the rollout
                  </Text>
                  <Text size="xs" c="dimmed">
                    This adds the artifact to the release catalog and selects it
                    automatically when creation succeeds.
                  </Text>
                  <TextInput
                    label="Version"
                    placeholder="1.2.3"
                    value={newReleaseVersion}
                    onChange={(e) => setNewReleaseVersion(e.currentTarget.value)}
                  />
                  <TextInput
                    label="Download URL"
                    placeholder="https://storage.../baseliner-agent-1.2.3.ps1"
                    value={newReleaseUrl}
                    onChange={(e) => setNewReleaseUrl(e.currentTarget.value)}
                  />
                  <TextInput
                    label="SHA256"
                    placeholder="64-char hex digest"
                    value={newReleaseSha}
                    onChange={(e) => setNewReleaseSha(e.currentTarget.value)}
                  />
                  <Group justify="flex-end">
                    <Button size="xs" variant="light" onClick={handleCreateRelease}>
                      Create release
                    </Button>
                  </Group>
                </Stack>
              </Paper>
            </Tabs.Panel>
          </Tabs>

          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            <Paper withBorder radius="md" p="sm">
              <Text size="xs" c="dimmed">
                Selected devices
              </Text>
              <Text fw={700}>{selectedIds.length}</Text>
            </Paper>
            <NumberInput
              label="Max parallel devices"
              min={1}
              max={500}
              value={rolloutParallel}
              onChange={(value) => setRolloutParallel(Number(value) || 1)}
            />
          </SimpleGrid>

          <Divider />

          <Stack gap={6}>
            <Text fw={600} size="sm">
              Recent rollouts
            </Text>
            {(agentRolloutsQuery.data?.items ?? []).slice(0, 3).map((row) => (
              <Paper key={row.id} withBorder radius="md" p="xs">
                <Group justify="space-between">
                  <Text size="sm" fw={600}>
                    {row.status.toUpperCase()}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {new Date(row.created_at).toLocaleString()}
                  </Text>
                </Group>
                <Text size="xs" c="dimmed">
                  {row.summary_json?.succeeded ?? 0} succeeded •{" "}
                  {row.summary_json?.failed ?? 0} failed •{" "}
                  {row.summary_json?.pending ?? 0} pending
                </Text>
              </Paper>
            ))}
            {(agentRolloutsQuery.data?.items ?? []).length === 0 ? (
              <Text size="sm" c="dimmed">
                No rollouts yet.
              </Text>
            ) : null}
          </Stack>

          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => setAgentUpgradeOpen(false)}
            >
              Cancel
            </Button>
            <Button
              color="olive"
              leftSection={<IconRocket size={15} />}
              disabled={!selectedReleaseId || selectedIds.length === 0}
              onClick={handleLaunchAgentUpgrade}
            >
              Start rollout
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" align="flex-start" wrap="wrap" mb="sm">
          <Box>
            <Title order={2} m={0} fz={18} c="gray.9">
              Devices
            </Title>
            <Text fz={12} c="dimmed">
              Review inventory, filter endpoints, and run scoped actions.
            </Text>
          </Box>
          <Group gap="sm">
            {hasFilterOverrides ? (
              <Button
                variant="default"
                onClick={() => {
                  setQ("");
                  setDeviceGroupId("all");
                  setStatusFilter("all");
                  setActiveOnly(false);
                  setSortKey("last_seen_desc");
                  setQuickView("all");
                  setOffset(0);
                }}
              >
                Reset filters
              </Button>
            ) : null}
            <Button variant="light" onClick={() => void devicesQuery.refetch()}>
              Refresh
            </Button>
            <Button
              leftSection={<IconPlus size={16} />}
              color="olive"
              onClick={() => setAddDeviceOpen(true)}
            >
              Add device
            </Button>
          </Group>
        </Group>

        <SimpleGrid
          cols={{ base: 1, sm: 2, md: 6 }}
          spacing="sm"
          verticalSpacing="sm"
          mb="md"
        >
          <TextInput
            label="Search"
            value={q}
            onChange={(e) => setQ(e.currentTarget.value)}
            placeholder="Hostname or device key"
            leftSection={<IconSearch size={16} />}
            style={{ gridColumn: "span 2" }}
          />
          <Select
            label="Group"
            data={deviceGroupOptions}
            value={deviceGroupId}
            onChange={(value) => setDeviceGroupId(value ?? "all")}
            clearable={false}
          />
          <Select
            label="Status"
            data={[
              { value: "all", label: "All" },
              { value: "active", label: "Active" },
              { value: "deleted", label: "Deleted" },
            ]}
            value={statusFilter}
            onChange={(value) => setStatusFilter(value ?? "all")}
            clearable={false}
          />
          <Select
            label="Sort"
            data={[
              { value: "last_seen_desc", label: "Last seen (newest)" },
              { value: "last_seen_asc", label: "Last seen (oldest)" },
              { value: "hostname_asc", label: "Hostname (A–Z)" },
            ]}
            value={sortKey}
            onChange={(value) => setSortKey(value ?? "last_seen_desc")}
          />
          <Stack gap={4}>
            <Checkbox
              mt={22}
              label="Active only"
              checked={activeOnly}
              onChange={(event) => setActiveOnly(event.currentTarget.checked)}
            />
          </Stack>
        </SimpleGrid>
        <SegmentedControl
          value={quickView}
          onChange={(value) => setQuickView(value as QuickView)}
          data={[
            { label: "All devices", value: "all" },
            { label: "Needs attention", value: "needs-attention" },
            { label: "Offline", value: "offline" },
            { label: "Unassigned", value: "unassigned" },
          ]}
          size="xs"
          mb="md"
        />

        {selectedIds.length > 0 ? (
          <Card
            withBorder
            radius="md"
            p="xs"
            mb="md"
            className={`${classes.bulkActionBar} ${workspaceClasses.toolbarCard}`}
          >
            <Group justify="space-between" wrap="wrap">
              <Group gap="xs">
                <Badge color="olive" variant="light">
                  {selectedIds.length} selected
                </Badge>
                <Button
                  variant="subtle"
                  size="xs"
                  leftSection={<IconX size={14} />}
                  onClick={() => setSelectedIds([])}
                >
                  Clear selection
                </Button>
              </Group>
              <Group gap="xs" wrap="wrap">
                <Menu position="bottom-end" withinPortal>
                  <Menu.Target>
                    <Button
                      size="xs"
                      color="olive"
                      rightSection={<IconDotsVertical size={14} />}
                    >
                      Actions
                    </Button>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Label>Bulk actions</Menu.Label>
                    <Menu.Item
                      onClick={() =>
                        void queueCommandForDevices(
                          "Run now",
                          selectedIds,
                          { type: "trigger_run", priority: 10 },
                          { clearSelection: false },
                        )
                      }
                    >
                      Run now
                    </Menu.Item>
                    <Menu.Item
                      onClick={() =>
                        void queueCommandForDevices(
                          "Refresh inventory",
                          selectedIds,
                          {
                            type: "one_off",
                            priority: 20,
                            payload: { op: "preflight_summary" },
                          },
                          { clearSelection: false },
                        )
                      }
                    >
                      Refresh inventory
                    </Menu.Item>
                    <Menu.Item
                      onClick={() =>
                        void queueCommandForDevices(
                          "Collect diagnostics",
                          selectedIds,
                          {
                            type: "one_off",
                            priority: 20,
                            payload: { op: "collect_diagnostics" },
                          },
                          { clearSelection: false },
                        )
                      }
                    >
                      Collect diagnostics
                    </Menu.Item>
                    <Menu.Item
                      onClick={() => openRunScriptForDevices(selectedIds)}
                    >
                      Run script
                    </Menu.Item>
                    <Menu.Divider />
                    <Menu.Item onClick={() => setAssignPolicyOpen(true)}>
                      Assign policy
                    </Menu.Item>
                    <Menu.Item
                      onClick={() => setMoveGroupOpen(true)}
                      disabled={!tenantId || deviceGroups.length === 0}
                    >
                      Move group
                    </Menu.Item>
                    <Menu.Item onClick={() => setAgentUpgradeOpen(true)}>
                      Upgrade agent
                    </Menu.Item>
                    <Menu.Divider />
                    <Menu.Item
                      color="orange"
                      onClick={() => setConfirmAction("revoke")}
                    >
                      Revoke token
                    </Menu.Item>
                    <Menu.Item
                      color="red"
                      onClick={() => setConfirmAction("delete")}
                    >
                      Delete
                    </Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              </Group>
            </Group>
          </Card>
        ) : null}

        <SimpleGrid cols={{ base: 1, lg: 12 }} spacing="md">
          <Box style={{ gridColumn: "span 8" }}>
            <Card
              withBorder
              radius="md"
              p={0}
              className={`${classes.inventorySurface} ${workspaceClasses.tableShell}`}
            >
              <ScrollArea h={540}>
                <Table
                  withTableBorder
                  highlightOnHover
                  stickyHeader
                  stickyHeaderOffset={0}
                  verticalSpacing="sm"
                  horizontalSpacing="sm"
                >
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th style={{ width: 40 }}>
                        <Checkbox
                          aria-label="Select all devices"
                          checked={allVisibleSelected}
                          indeterminate={someVisibleSelected}
                          onChange={(event) => {
                            if (event.currentTarget.checked) {
                              setSelectedIds(visibleItems.map((d) => d.id));
                            } else {
                              setSelectedIds([]);
                            }
                          }}
                        />
                      </Table.Th>
                      <Table.Th>Device</Table.Th>
                      <Table.Th>Compliance</Table.Th>
                      <Table.Th>Last seen</Table.Th>
                      <Table.Th>
                        <Group gap={4} wrap="nowrap" className={classes.signalHeader}>
                          <Text component="span" inherit className={classes.signalHeaderLabel}>
                            Signals
                          </Text>
                          <Tooltip
                            label="Three status signals per device — Lifecycle (enrolled/deleted), Run (last run result), Health (endpoint health). Hover each icon for details."
                            withArrow
                            multiline
                            w={280}
                          >
                            <ActionIcon
                              variant="subtle"
                              color="gray"
                              size="xs"
                              aria-label="Explain device signals"
                              className={classes.signalInfoButton}
                            >
                              <IconInfoCircle size={12} />
                            </ActionIcon>
                          </Tooltip>
                        </Group>
                      </Table.Th>
                      <Table.Th style={{ width: 56, textAlign: "right" }} />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {visibleItems.length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={6}>
                          <Stack align="center" py="md" gap={4}>
                            <Text fw={600}>No devices found</Text>
                            <Text size="sm" c="dimmed">
                              {debouncedQ ||
                              deviceGroupId !== "all" ||
                              statusFilter !== "all"
                                ? "No devices match current filters."
                                : "No devices are enrolled yet."}
                            </Text>
                          </Stack>
                        </Table.Td>
                      </Table.Tr>
                    ) : null}
                    {visibleItems.map((device) => {
                      const checked = selectedIds.includes(device.id);
                      const groups = Array.isArray(device.device_group_names)
                        ? device.device_group_names
                        : device.device_group_name
                          ? [device.device_group_name]
                          : [];
                      const compliance = complianceSignalMeta(device);
                      const lifecycle = lifecycleSignalMeta(device.status);
                      const runSignal = runSignalMeta(device.last_run?.status);
                      const healthSignal = healthSignalMeta(device.health);
                      const active = selectedDeviceId === device.id;

                      return (
                        <Table.Tr
                          key={device.id}
                          className={
                            active
                              ? `${classes.deviceRow} ${classes.deviceRowActive} ${workspaceClasses.interactiveRow} ${workspaceClasses.interactiveRowActive}`
                              : `${classes.deviceRow} ${workspaceClasses.interactiveRow}`
                          }
                          onClick={() => setSelectedDeviceId(device.id)}
                        >
                          <Table.Td
                            onClick={(event) => event.stopPropagation()}
                          >
                            <Checkbox
                              aria-label={`Select device ${device.hostname ?? device.id}`}
                              checked={checked}
                              onChange={(event) => {
                                event.stopPropagation();
                                const on = event.currentTarget.checked;
                                setSelectedIds((prev) =>
                                  on
                                    ? [...prev, device.id]
                                    : prev.filter((id) => id !== device.id),
                                );
                              }}
                            />
                          </Table.Td>
                          <Table.Td>
                            <Text
                              component={Link}
                              to={`/devices/${device.id}`}
                              fw={700}
                              className={classes.deviceLink}
                            >
                              {device.hostname ||
                                device.device_key ||
                                device.id}
                            </Text>
                            <Text c="dimmed" fz={12} ff="monospace">
                              key: {shortValue(device.device_key, 34)}
                            </Text>
                            <Group gap={4} mt={4}>
                              {groups.length > 0 ? (
                                groups.slice(0, 3).map((group) => (
                                  <Badge
                                    key={`${device.id}-${group}`}
                                    variant="light"
                                    color="gray"
                                    size="xs"
                                  >
                                    {group}
                                  </Badge>
                                ))
                              ) : (
                                <Text size="xs" c="dimmed">
                                  No groups
                                </Text>
                              )}
                            </Group>
                          </Table.Td>
                          <Table.Td>
                            <StatusSignal meta={compliance} mode="inline" withTooltip={false} />
                          </Table.Td>
                          <Table.Td>
                            <Stack gap={0}>
                              <Text size="sm">
                                {formatAbsoluteTimestamp(device.last_seen_at)}
                              </Text>
                              <Text c="dimmed" size="xs">
                                {formatRelativeTime(device.last_seen_at)}
                              </Text>
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Group gap={8} wrap="nowrap">
                              <Tooltip
                                label={`Lifecycle: ${lifecycle.label}. ${lifecycle.detail}`}
                                withArrow
                              >
                                <span>
                                  <StatusSignal meta={lifecycle} mode="icon" withTooltip={false} />
                                </span>
                              </Tooltip>
                              <Tooltip
                                label={`Run: ${runSignal.label}. ${runSignal.detail}`}
                                withArrow
                              >
                                <span>
                                  <StatusSignal meta={runSignal} mode="icon" withTooltip={false} />
                                </span>
                              </Tooltip>
                              <Tooltip
                                label={`Health: ${healthSignal.label}. ${healthSignal.detail}`}
                                withArrow
                              >
                                <span>
                                  <StatusSignal meta={healthSignal} mode="icon" withTooltip={false} />
                                </span>
                              </Tooltip>
                            </Group>
                          </Table.Td>
                          <Table.Td
                            onClick={(event) => event.stopPropagation()}
                            style={{ textAlign: "right" }}
                          >
                            <Menu position="bottom-end" withinPortal>
                              <Menu.Target>
                                <ActionIcon
                                  size="sm"
                                  color="olive"
                                  variant="light"
                                  aria-label={`Actions for ${device.hostname || device.device_key || "device"}`}
                                >
                                  <IconDotsVertical size={14} />
                                </ActionIcon>
                              </Menu.Target>
                              <Menu.Dropdown>
                                <Menu.Label>Device actions</Menu.Label>
                                <Menu.Item
                                  onClick={() =>
                                    void queueCommandForDevices(
                                      "Run now",
                                      [device.id],
                                      { type: "trigger_run", priority: 10 },
                                      { clearSelection: false },
                                    )
                                  }
                                >
                                  Run now
                                </Menu.Item>
                                <Menu.Item
                                  onClick={() =>
                                    void queueCommandForDevices(
                                      "Refresh inventory",
                                      [device.id],
                                      {
                                        type: "one_off",
                                        priority: 20,
                                        payload: { op: "preflight_summary" },
                                      },
                                      { clearSelection: false },
                                    )
                                  }
                                >
                                  Refresh inventory
                                </Menu.Item>
                                <Menu.Item
                                  onClick={() =>
                                    void queueCommandForDevices(
                                      "Collect diagnostics",
                                      [device.id],
                                      {
                                        type: "one_off",
                                        priority: 20,
                                        payload: { op: "collect_diagnostics" },
                                      },
                                      { clearSelection: false },
                                    )
                                  }
                                >
                                  Collect diagnostics
                                </Menu.Item>
                                <Menu.Item
                                  onClick={() =>
                                    openRunScriptForDevices([device.id])
                                  }
                                >
                                  Run script
                                </Menu.Item>
                                <Menu.Divider />
                                <Menu.Item
                                  component={Link}
                                  to={`/devices/${device.id}`}
                                >
                                  Open detail
                                </Menu.Item>
                              </Menu.Dropdown>
                            </Menu>
                          </Table.Td>
                        </Table.Tr>
                      );
                    })}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>

            <Group justify="space-between" mt="sm">
              <Stack gap={2}>
                <Text c="dimmed" size="sm">
                  Showing {items.length ? offset + 1 : 0}-
                  {offset + items.length} of {total}
                </Text>
                {quickView !== "all" ? (
                  <Text c="dimmed" size="xs">
                    {visibleItems.length} matching current quick view on this
                    page
                  </Text>
                ) : null}
              </Stack>
              <Group gap="xs">
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                  disabled={offset === 0}
                >
                  Prev
                </Button>
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => setOffset(offset + limit)}
                  disabled={offset + limit >= total}
                >
                  Next
                </Button>
              </Group>
            </Group>
          </Box>

          <Box style={{ gridColumn: "span 4" }}>
            <Card
              withBorder
              radius="md"
              p="md"
              h="100%"
              className={`${classes.inspectorSurface} ${workspaceClasses.utilityRailCard}`}
            >
              {!selectedDevice ? (
                <Stack align="center" justify="center" h="100%">
                  <Text c="dimmed">Select a device to inspect details.</Text>
                </Stack>
              ) : (
                <Stack gap="sm">
                  <Group justify="space-between" align="flex-start">
                    <Box>
                      <Text fw={700} size="lg">
                        {selectedDevice.hostname || selectedDevice.device_key}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {selectedDevice.id}
                      </Text>
                    </Box>
                    <StatusSignal meta={complianceSignalMeta(selectedDevice)} mode="compact" withTooltip={false} />
                  </Group>

                  <SimpleGrid cols={2} spacing="xs">
                    <Card withBorder radius="md" p="xs" className={workspaceClasses.metricCard}>
                      <Text size="xs" c="dimmed">
                        Health
                      </Text>
                      <Group mt={4} gap={6}>
                        <StatusSignal meta={healthSignalMeta(selectedDevice.health)} mode="compact" withTooltip={false} />
                      </Group>
                    </Card>
                    <Card withBorder radius="md" p="xs" className={workspaceClasses.metricCard}>
                      <Text size="xs" c="dimmed">
                        Last run
                      </Text>
                      <Group mt={4} gap={6}>
                        <StatusSignal meta={runSignalMeta(selectedDevice.last_run?.status)} mode="compact" withTooltip={false} />
                      </Group>
                    </Card>
                    <Card
                      withBorder
                      radius="md"
                      p="xs"
                      style={{ gridColumn: "span 2" }}
                      className={workspaceClasses.metricCard}
                    >
                      <Text size="xs" c="dimmed">
                        Last seen
                      </Text>
                      <Text size="sm" fw={600}>
                        {selectedDevice.last_seen_at
                          ? new Date(
                              selectedDevice.last_seen_at,
                            ).toLocaleString()
                          : "—"}
                      </Text>
                    </Card>
                    <Card
                      withBorder
                      radius="md"
                      p="xs"
                      style={{ gridColumn: "span 2" }}
                      className={workspaceClasses.metricCard}
                    >
                      <Text size="xs" c="dimmed">
                        Platform
                      </Text>
                      <Text size="sm" fw={600}>
                        {[
                          selectedDevice.os,
                          selectedDevice.os_version,
                          selectedDevice.arch,
                        ]
                          .filter(Boolean)
                          .join(" • ") || "Unknown"}
                      </Text>
                    </Card>
                  </SimpleGrid>

                  <Card withBorder radius="md" p="xs" className={workspaceClasses.metricCard}>
                    <Text size="xs" c="dimmed" mb={4}>
                      Group membership
                    </Text>
                    <Group gap={4}>
                      {(Array.isArray(selectedDevice.device_group_names)
                        ? selectedDevice.device_group_names
                        : selectedDevice.device_group_name
                          ? [selectedDevice.device_group_name]
                          : []
                      ).map((group) => (
                        <Badge
                          key={`${selectedDevice.id}-inspector-${group}`}
                          size="xs"
                          variant="light"
                          color="gray"
                        >
                          {group}
                        </Badge>
                      ))}
                      {!selectedDevice.device_group_name &&
                      !selectedDevice.device_group_names?.length ? (
                        <Text size="xs" c="dimmed">
                          No groups
                        </Text>
                      ) : null}
                    </Group>
                  </Card>

                </Stack>
              )}
            </Card>
          </Box>
        </SimpleGrid>
      </Card>
    </Stack>
  );
}
