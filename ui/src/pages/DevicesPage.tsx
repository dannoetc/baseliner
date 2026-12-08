import {
  Alert,
  Anchor,
  Box,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  Modal,
  NumberInput,
  Loader,
  Select,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
  Menu,
} from "@mantine/core";
import {
  IconChecklist,
  IconPlus,
  IconRocket,
  IconSearch,
  IconStack2,
  IconX,
  IconActivity,
  IconChevronDown,
  IconUsers,
} from "@tabler/icons-react";
import { useDebouncedValue } from "@mantine/hooks";
import { useEffect, useLayoutEffect, useMemo, useState, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import * as adminApi from "../lib/adminApi";
import { loadSession } from "../lib/auth";
import {
  Link,
  useLocation,
  useNavigate,
  useSearchParams,
  useParams,
} from "react-router-dom";
import { notifications } from "@mantine/notifications";
import RunLibraryScriptModal from "../components/library/RunLibraryScriptModal";
import QueryStateCard from "../components/states/QueryStateCard";
import DynamicGroupList from "../components/dynamicGroups/DynamicGroupList";
import DeviceDetailConsole from "../components/devices/DeviceDetailConsole";
import StatusSignal from "../components/status/StatusSignal";
import { healthSignalMeta, lifecycleSignalMeta, runSignalMeta } from "../lib/statusSignals";
import { relativeTimeLabel } from "../lib/relativeTime";
import workspace from "../styles/workspaceChrome.module.css";
import classes from "./DevicesPage.module.css";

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
  device_groups?: { name?: string | null }[];
  health?: { status?: string | null; offline?: boolean } | null;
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

function isDeviceOffline(device: DeviceRow) {
  return device.health?.offline === true || device.health?.status?.toLowerCase() === "offline";
}

function deviceGroupNames(device: DeviceRow) {
  const groups = device.device_groups?.flatMap(group => group.name ? [group.name] : []) ?? [];
  if (groups.length) return groups;
  if (device.device_group_names?.length) return device.device_group_names;
  return device.device_group_name ? [device.device_group_name] : [];
}

export default function DevicesPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { deviceId: routeDeviceId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const limit = 50;
  const initialState = parseDevicesQueryState(searchParams, limit);

  const [q, setQ] = useState(initialState.q);
  const [debouncedQ] = useDebouncedValue(q, 300);
  const [offset, setOffset] = useState(initialState.offset);
  const [deviceGroupId, setDeviceGroupId] = useState(initialState.deviceGroupId);
  const [statusFilter, setStatusFilter] = useState(initialState.statusFilter);
  const [activeOnly, setActiveOnly] = useState(initialState.activeOnly);
  const [sortKey, setSortKey] = useState(initialState.sortKey);
  const [quickView, setQuickView] = useState(initialState.quickView);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const selectedDeviceId = initialState.selectedDeviceId;
  const isConsoleOpen = !!routeDeviceId;
  const listPosition = useRef<{ scrollY: number; link: HTMLAnchorElement } | null>(null);
  const inspector = useRef<HTMLElement>(null);

  const [assignPolicyOpen, setAssignPolicyOpen] = useState(false);
  const [moveGroupOpen, setMoveGroupOpen] = useState(false);
  const [addDeviceOpen, setAddDeviceOpen] = useState(false);
  const [manageGroupsOpen, setManageGroupsOpen] = useState(false);
  const [runScriptOpen, setRunScriptOpen] = useState(false);
  const [agentUpgradeOpen, setAgentUpgradeOpen] = useState(false);
  const [agentUpgradeTab, setAgentUpgradeTab] = useState<"existing" | "quick-release">("existing");
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const [confirmText, setConfirmText] = useState("");
  const [selectedReleaseId, setSelectedReleaseId] = useState<string | null>(null);
  const [rolloutParallel, setRolloutParallel] = useState(25);
  const [newReleaseVersion, setNewReleaseVersion] = useState("");
  const [newReleaseUrl, setNewReleaseUrl] = useState("");
  const [newReleaseSha, setNewReleaseSha] = useState("");
  const [policyId, setPolicyId] = useState<string | null>(null);
  const [targetGroupId, setTargetGroupId] = useState<string | null>(null);
  const [bundleTokenKind, setBundleTokenKind] = useState<"single" | "bulk">("single");
  const [bundleMaxUses, setBundleMaxUses] = useState<number | "">("");
  const [bundleDeviceKey, setBundleDeviceKey] = useState("");
  const [bundleIdentityMode, setBundleIdentityMode] = useState<"hostname" | "explicit">("hostname");
  const [tokenKind, setTokenKind] = useState<"single" | "bulk">("single");
  const [tokenMaxUses, setTokenMaxUses] = useState<number | "">("");
  const [tokenNote, setTokenNote] = useState("");
  const [tokenGroupId, setTokenGroupId] = useState<string | null>(null);
  const [createdToken, setCreatedToken] = useState<any>(null);

  const qc = useQueryClient();
  const tenantId = loadSession()?.tenantId ?? "";

  const effectiveStatus = activeOnly ? "active" : (statusFilter === "all" ? undefined : statusFilter);

  const devicesQuery = useQuery({
    queryKey: ["devices", tenantId, { limit, offset, include_health: true, q: debouncedQ, device_group_id: deviceGroupId, status: effectiveStatus, sort: sortKey }],
    queryFn: () => api.listDevices({ limit, offset, include_health: true, q: debouncedQ, device_group_id: deviceGroupId === "all" ? undefined : deviceGroupId, status: effectiveStatus, sort: sortKey }),
    staleTime: 1000 * 60 * 5
  });

  const deviceGroupsQuery = useQuery({ queryKey: ["device-groups", tenantId], queryFn: () => api.listDeviceGroups(tenantId, { limit: 200, offset: 0 }), enabled: !!tenantId });
  const policiesQuery = useQuery({ queryKey: ["policies", tenantId], queryFn: () => api.listPolicies({ limit: 200, offset: 0, include_inactive: true }), enabled: !!tenantId });
  const agentReleasesQuery = useQuery({ queryKey: ["agent-releases", tenantId], queryFn: () => adminApi.listAgentReleases(tenantId, { limit: 200, offset: 0 }), enabled: !!tenantId });
  useQuery({ queryKey: ["agent-rollouts", tenantId], queryFn: () => adminApi.listAgentRollouts(tenantId, { limit: 10, offset: 0 }), enabled: !!tenantId && agentUpgradeOpen, refetchInterval: 10000 });

  const items = (devicesQuery.data?.items ?? []) as DeviceRow[];
  const total = devicesQuery.data?.total ?? items.length;
  const visibleItems = useMemo(() => {
    if (quickView === "all") return items;
    if (quickView === "needs-attention") return items.filter(d => d.health?.status?.toLowerCase() === "warn" || isDeviceOffline(d) || d.last_run?.status?.toLowerCase() === "failed");
    if (quickView === "offline") return items.filter(isDeviceOffline);
    return items.filter(d => deviceGroupNames(d).length === 0);
  }, [items, quickView]);

  const deviceGroups = (deviceGroupsQuery.data as any)?.items ?? [];
  const deviceGroupOptions = [{ value: "all", label: "All groups" }, ...deviceGroups.map((g: any) => ({ value: String(g.id), label: String(g.name ?? g.id) }))];
  const policyOptions = ((policiesQuery.data as any)?.items ?? []).map((p: any) => ({ value: String(p.id), label: String(p.name ?? p.id) }));
  const agentReleaseItems = agentReleasesQuery.data?.items ?? [];

  useEffect(() => {
    const nextParams = buildDevicesQueryStateParams({ q, deviceGroupId, statusFilter, activeOnly, sortKey, quickView, offset, selectedDeviceId });
    
    // Merge in sub-params from the console if it's open, preserving them
    const currentParams = new URLSearchParams(location.search);
    ['tab', 'historyFilter', 'runId', 'commandId'].forEach(key => {
      const val = currentParams.get(key);
      if (val) nextParams.set(key, val);
    });

    const currentStr = currentParams.toString();
    if (nextParams.toString() !== currentStr) {
      setSearchParams(nextParams, { replace: true });
    }
  }, [q, deviceGroupId, statusFilter, activeOnly, sortKey, quickView, offset, selectedDeviceId, location.search, setSearchParams]);

  const runBulkAction = async (action: () => Promise<any>, successMessage: string) => {
    try { await action(); setSelectedIds([]); await qc.invalidateQueries({ queryKey: ["devices"] }); notifications.show({ title: "Success", message: successMessage, color: "olive" }); }
    catch (err: any) { notifications.show({ title: "Action failed", message: err.message, color: "red" }); }
  };

  const queueCommand = async (label: string, ids: string[], cmd: any) => {
    if (!tenantId) return;
    try { await Promise.all(ids.map(id => adminApi.enqueueDeviceCommand(tenantId, id, cmd))); notifications.show({ title: "Success", message: `Queued ${label} for ${ids.length} devices.`, color: "olive" }); await qc.invalidateQueries({ queryKey: ["devices"] }); }
    catch (err: any) { notifications.show({ title: "Error", message: err.message, color: "red" }); }
  };

  const handleAssignPolicy = async () => {
    if (!policyId) return;
    await runBulkAction(() => Promise.all(selectedIds.map(id => api.assignPolicyTarget({ target_kind: "device", target_id: id, policy_id: policyId, priority: 50, mode: "enforce", active: true }))), "Policy assigned.");
    setAssignPolicyOpen(false);
  };

  const handleMoveGroup = async () => {
    if (!targetGroupId) return;
    await runBulkAction(() => api.addDeviceGroupMembers(tenantId, targetGroupId, { device_ids: selectedIds }), "Devices moved.");
    setMoveGroupOpen(false);
  };

  const handleDownloadBundle = async () => {
    try {
      const blob = await api.generateAgentInstaller(tenantId, { enroll_token_kind: bundleTokenKind, max_uses: bundleTokenKind === "bulk" ? Number(bundleMaxUses) : undefined, device_key: bundleIdentityMode === "explicit" ? bundleDeviceKey : undefined });
      const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = "baseliner-agent.zip"; a.click(); URL.revokeObjectURL(url);
      notifications.show({ title: "Bundle ready", message: "Download started." });
    } catch (err: any) { notifications.show({ title: "Bundle failed", message: err.message, color: "red" }); }
  };

  const handleCreateEnrollToken = async () => {
    try { const resp = await adminApi.createEnrollToken(tenantId, { kind: tokenKind, max_uses: tokenKind === "bulk" ? Number(tokenMaxUses) : undefined, note: tokenNote.trim() || undefined, device_group_id: tokenGroupId ?? undefined }); setCreatedToken(resp); notifications.show({ title: "Token created", message: "Generated successfully." }); }
    catch (err: any) { notifications.show({ title: "Token failed", message: err.message, color: "red" }); }
  };

  const handleRunScript = async (sid: string, p: any) => { await runBulkAction(() => adminApi.enqueueRunLibraryScript(tenantId, selectedIds, sid, p), "Script queued."); setRunScriptOpen(false); };

  const handleLaunchAgentUpgrade = async () => {
    if (!selectedReleaseId) return;
    try { await adminApi.createAgentRollout(tenantId, { release_id: selectedReleaseId, device_ids: selectedIds, max_parallel: Math.max(1, rolloutParallel) }); notifications.show({ title: "Upgrade started", message: "Rollout queued." }); setAgentUpgradeOpen(false); }
    catch (err: any) { notifications.show({ title: "Upgrade failed", message: err.message, color: "red" }); }
  };

  const handleCreateRelease = async () => {
    if (!newReleaseVersion || !newReleaseUrl || !newReleaseSha) return;
    try { const r = await adminApi.createAgentRelease(tenantId, { version: newReleaseVersion, channel: "stable", artifact_storage_key: newReleaseUrl, sha256: newReleaseSha.toLowerCase(), installer_kind: "powershell_installer", active: true }); notifications.show({ title: "Release created", message: `Added ${r.release.version}.` }); setNewReleaseVersion(""); setNewReleaseUrl(""); setNewReleaseSha(""); await agentReleasesQuery.refetch(); setSelectedReleaseId(r.release.id); setAgentUpgradeTab("existing"); }
    catch (err: any) { notifications.show({ title: "Create failed", message: err.message, color: "red" }); }
  };

  const handleConfirmedAction = async () => {
    if (confirmText.toLowerCase() !== 'confirm') return;
    if (confirmAction === "delete") await runBulkAction(() => Promise.all(selectedIds.map(id => api.deleteDevice(id))), "Devices deleted.");
    if (confirmAction === "revoke") await runBulkAction(() => Promise.all(selectedIds.map(id => api.revokeDeviceToken(id))), "Tokens revoked.");
    setConfirmAction(null); setConfirmText("");
  };

  const allVisibleSelected = visibleItems.length > 0 && visibleItems.every(d => selectedIds.includes(d.id));
  const someVisibleSelected = !allVisibleSelected && visibleItems.some(d => selectedIds.includes(d.id));
  const listParams = new URLSearchParams(location.search);
  ["tab", "historyFilter", "runId", "commandId"].forEach(key => listParams.delete(key));
  const listSearch = listParams.toString();

  useLayoutEffect(() => {
    if (routeDeviceId) {
      inspector.current?.focus({ preventScroll: true });
      if (window.matchMedia("(max-width: 74.99em)").matches) window.scrollTo(0, 0);
    } else if (listPosition.current) {
      const { scrollY, link } = listPosition.current;
      window.scrollTo(0, scrollY);
      link.focus({ preventScroll: true });
      listPosition.current = null;
    }
  }, [routeDeviceId]);

  return (
    <Box className={classes.devicesRoot} data-console-open={isConsoleOpen}>
      <Stack gap="md" className={classes.inventorySection}>
        <Card className={workspace.heroCard} p="lg">
          <Group justify="space-between">
            <Title order={1} className={workspace.pageTitle}>Devices</Title>
            <Group gap="xs">
              <Button variant="default" leftSection={<IconUsers size={16} />} onClick={() => setManageGroupsOpen(true)}>Manage groups</Button>
              <Button leftSection={<IconPlus size={16} />} onClick={() => setAddDeviceOpen(true)}>Add device</Button>
            </Group>
          </Group>
        </Card>

        <Box className={workspace.tableShell}>
          <Stack gap="sm" className={`${workspace.tableToolbar} ${classes.toolbar}`}>
            <div className={classes.filters}>
              <TextInput label="Search" placeholder="Hostname" leftSection={<IconSearch size={16} />} value={q} onChange={(event) => { setQ(event.currentTarget.value); setOffset(0); }} />
              <Select label="Group" data={deviceGroupOptions} value={deviceGroupId} onChange={(value) => { setDeviceGroupId(value ?? "all"); setOffset(0); }} />
              <Select label="Lifecycle" data={[{ value: "all", label: "All statuses" }, { value: "active", label: "Active" }, { value: "deleted", label: "Deleted" }]} value={activeOnly ? "active" : statusFilter} onChange={(value) => { setStatusFilter(value ?? "all"); setActiveOnly(false); setOffset(0); }} />
              <Select label="Sort" data={[{ value: "last_seen_desc", label: "Last check-in (newest)" }, { value: "last_seen_asc", label: "Last check-in (oldest)" }, { value: "hostname_asc", label: "Hostname (A–Z)" }]} value={sortKey} onChange={(value) => { setSortKey(value ?? "last_seen_desc"); setOffset(0); }} />
            </div>
            <Group justify="space-between" gap="xs">
              <SegmentedControl
                aria-label="Device quick view"
                className={classes.quickViews}
                size="xs"
                value={quickView}
                onChange={(value) => { setQuickView(value as QuickView); setOffset(0); }}
                data={[
                  { value: "all", label: "All devices" },
                  { value: "needs-attention", label: "Needs attention" },
                  { value: "offline", label: "Offline" },
                  { value: "unassigned", label: "Ungrouped" },
                ]}
              />
              {devicesQuery.isSuccess && (
                <Text size="sm" c="dimmed">{quickView === "all" ? `${total} ${total === 1 ? "device" : "devices"}` : `${visibleItems.length} on this page`}</Text>
              )}
            </Group>
          </Stack>

          {selectedIds.length > 0 && (
            <Group className={`${workspace.tableToolbar} ${classes.toolbar}`} justify="space-between">
              <Text size="sm" fw={600} role="status">{selectedIds.length} {selectedIds.length === 1 ? "device" : "devices"} selected</Text>
              <Group gap="xs">
                <Button size="xs" variant="subtle" onClick={() => setSelectedIds([])}>Clear selection</Button>

              <Menu position="top-end" withinPortal shadow="xl" width={220}>
                <Menu.Target><Button size="xs" variant="light" rightSection={<IconChevronDown size={14} />}>Bulk actions</Button></Menu.Target>
                <Menu.Dropdown>
                  <Menu.Label>Operational Commands</Menu.Label>
                  <Menu.Item leftSection={<IconRocket size={14} />} onClick={() => queueCommand("Bulk Sync", selectedIds, { type: "trigger_run", priority: 10 })}>Force Sync All</Menu.Item>
                  <Menu.Item leftSection={<IconActivity size={14} />} onClick={() => queueCommand("Bulk Diagnostics", selectedIds, { type: "one_off", priority: 20, payload: { op: "collect_diagnostics" } })}>Collect Diagnostics</Menu.Item>
                  <Menu.Item leftSection={<IconPlus size={14} />} onClick={() => setRunScriptOpen(true)}>Run Script</Menu.Item>
                  <Menu.Divider />
                  <Menu.Label>Asset Management</Menu.Label>
                  <Menu.Item leftSection={<IconChecklist size={14} />} onClick={() => setAssignPolicyOpen(true)}>Assign Policy</Menu.Item>
                  <Menu.Item leftSection={<IconStack2 size={14} />} onClick={() => setMoveGroupOpen(true)}>Move to Group</Menu.Item>
                  <Menu.Item leftSection={<IconRocket size={14} />} onClick={() => setAgentUpgradeOpen(true)}>Upgrade Agent</Menu.Item>
                  <Menu.Divider />
                  <Menu.Item color="red" leftSection={<IconX size={14} />} onClick={() => { setConfirmAction("delete"); setConfirmText(""); }}>Delete Selected</Menu.Item>
                </Menu.Dropdown>
              </Menu>
              </Group>
            </Group>
          )}

          {devicesQuery.isLoading ? (
            <Group className={classes.state} role="status"><Loader size="xs" /><Text size="sm">Loading devices…</Text></Group>
          ) : devicesQuery.isError ? (
            <QueryStateCard title="Could not load devices" message="Try refreshing the inventory." onRetry={() => devicesQuery.refetch()} technicalDetails={devicesQuery.error} />
          ) : visibleItems.length === 0 ? (
            <Stack className={classes.state} gap={4}>
              <Text fw={600}>{q || deviceGroupId !== "all" || effectiveStatus || quickView !== "all" ? "No matching devices" : "No devices to display"}</Text>
              <Text size="sm" c="dimmed">{quickView !== "all" ? "Try another view or page." : "Adjust the filters or add a device to populate this list."}</Text>
            </Stack>
          ) : (
            <Table.ScrollContainer minWidth={510} type="native">
              <Table aria-label="Device inventory">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th w={44}>
                      <Checkbox aria-label="Select all visible devices" checked={allVisibleSelected} indeterminate={someVisibleSelected} onChange={(event) => {
                        const checked = event.currentTarget.checked;
                        const visibleIds = new Set(visibleItems.map(device => device.id));
                        setSelectedIds(previous => checked ? [...new Set([...previous, ...visibleIds])] : previous.filter(id => !visibleIds.has(id)));
                      }} />
                    </Table.Th>
                    <Table.Th>Device</Table.Th>
                    <Table.Th>Health</Table.Th>
                    <Table.Th>Last check-in</Table.Th>
                    <Table.Th>Last run</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {visibleItems.map(device => {
                    const name = device.hostname || "Unnamed device";
                    const checkIn = device.last_seen_at ? new Date(device.last_seen_at) : null;
                    const validCheckIn = checkIn && Number.isFinite(checkIn.getTime()) ? checkIn : null;
                    const platform = [device.os, device.arch].filter(Boolean).join(" ");
                    const metadata = [platform, ...deviceGroupNames(device)].filter(Boolean).join(" · ");
                    return (
                      <Table.Tr key={device.id} className={`${workspace.interactiveRow} ${routeDeviceId === device.id ? workspace.interactiveRowActive : ""}`}>
                        <Table.Td>
                          <Checkbox aria-label={`Select ${name}`} checked={selectedIds.includes(device.id)} onChange={(event) => {
                            const checked = event.currentTarget.checked;
                            setSelectedIds(previous => checked ? [...previous, device.id] : previous.filter(id => id !== device.id));
                          }} />
                        </Table.Td>
                        <Table.Td>
                          <Anchor
                            component={Link}
                            to={{ pathname: `/devices/${encodeURIComponent(device.id)}`, search: listSearch }}
                            aria-current={routeDeviceId === device.id ? "page" : undefined}
                            fw={700}
                            className={classes.hostnameLink}
                            onClick={(event) => {
                              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                              listPosition.current = { link: event.currentTarget, scrollY: window.scrollY };
                            }}
                          >{name}</Anchor>
                          {metadata && <Text size="xs" c="dimmed">{metadata}</Text>}
                          {device.status === "deleted" && <StatusSignal meta={lifecycleSignalMeta(device.status)} mode="compact" />}
                        </Table.Td>
                        <Table.Td><StatusSignal meta={healthSignalMeta(isDeviceOffline(device) ? "offline" : device.health)} mode="compact" /></Table.Td>
                        <Table.Td>
                          {validCheckIn ? (
                            <Text component="time" dateTime={validCheckIn.toISOString()} title={validCheckIn.toLocaleString()} size="sm" className={classes.checkIn}>
                              {relativeTimeLabel(device.last_seen_at)}
                            </Text>
                          ) : <Text size="sm" c="dimmed">No check-in</Text>}
                        </Table.Td>
                        <Table.Td><StatusSignal meta={runSignalMeta(device.last_run?.status)} mode="compact" /></Table.Td>
                      </Table.Tr>
                    );
                  })}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}

          {(offset > 0 || total > limit) && (
            <Group className={`${workspace.tableFooter} ${classes.toolbar}`} justify="space-between">
              <Text size="sm" c="dimmed">Page {Math.floor(offset / limit) + 1}</Text>
              <Group gap="xs">
                <Button size="xs" variant="default" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>Previous</Button>
                <Button size="xs" variant="default" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)}>Next</Button>
              </Group>
            </Group>
          )}
        </Box>
      </Stack>

      {routeDeviceId && (
        <Box component="aside" className={`${workspace.panelCard} ${classes.consoleSection}`} aria-label="Device details" ref={inspector} tabIndex={-1}>
          <DeviceDetailConsole
            key={routeDeviceId}
            deviceId={routeDeviceId}
            onClose={() => navigate({ pathname: "/devices", search: listSearch })}
          />
        </Box>
      )}

      <RunLibraryScriptModal opened={runScriptOpen} onClose={() => setRunScriptOpen(false)} onSubmit={handleRunScript} deviceCount={selectedIds.length} />
      <Modal opened={assignPolicyOpen} onClose={() => setAssignPolicyOpen(false)} title="Assign policy" centered><Stack><Select label="Policy" placeholder="Select policy" data={policyOptions} value={policyId} onChange={setPolicyId} searchable nothingFoundMessage="No policies found" /><Group justify="flex-end"><Button variant="default" onClick={() => setAssignPolicyOpen(false)}>Cancel</Button><Button onClick={handleAssignPolicy} disabled={!policyId}>Assign</Button></Group></Stack></Modal>
      <Modal opened={moveGroupOpen} onClose={() => setMoveGroupOpen(false)} title="Move to group" centered><Stack><Select label="Device group" placeholder="Select group" data={deviceGroupOptions.filter((opt) => opt.value !== "all")} value={targetGroupId} onChange={setTargetGroupId} searchable nothingFoundMessage="No groups found" /><Group justify="flex-end"><Button variant="default" onClick={() => setMoveGroupOpen(false)}>Cancel</Button><Button onClick={handleMoveGroup} disabled={!targetGroupId}>Move</Button></Group></Stack></Modal>
      <Modal opened={confirmAction !== null} onClose={() => setConfirmAction(null)} title="Confirm Action" centered><Stack><Text size="sm">Type <b>confirm</b> to proceed with {confirmAction}.</Text><TextInput value={confirmText} onChange={(e) => setConfirmText(e.currentTarget.value)} /><Button color="red" disabled={confirmText.toLowerCase() !== 'confirm'} onClick={handleConfirmedAction}>Continue</Button></Stack></Modal>
      <Modal opened={addDeviceOpen} onClose={() => setAddDeviceOpen(false)} title="Add device" size="xl" centered><Tabs defaultValue="bundle" variant="outline"><Tabs.List grow><Tabs.Tab value="bundle">Installer bundle</Tabs.Tab><Tabs.Tab value="token">Enrollment token</Tabs.Tab></Tabs.List><Tabs.Panel value="bundle" pt="md"><SimpleGrid cols={{ base: 1, md: 2 }} spacing="md"><Stack><Card withBorder radius="md" p="md"><Stack gap="md"><Text fw={700} size="sm">Bundle profile</Text><SegmentedControl fullWidth value={bundleTokenKind} onChange={(v) => setBundleTokenKind(v as any)} data={[{ value: "single", label: "Single" }, { value: "bulk", label: "Bulk" }]} />{bundleTokenKind === "bulk" && <NumberInput label="Max enrollments" min={1} value={bundleMaxUses} onChange={(v) => setBundleMaxUses(typeof v === 'number' ? v : '')} />}<Divider /><Text fw={600} size="xs">Identity strategy</Text><SegmentedControl value={bundleIdentityMode} onChange={(v) => setBundleIdentityMode(v as any)} data={[{ value: "hostname", label: "Hostname" }, { value: "explicit", label: "Explicit" }]} size="xs" />{bundleIdentityMode === "explicit" && <TextInput label="Device key override" placeholder="dbcheck-node-1" value={bundleDeviceKey} onChange={(e) => setBundleDeviceKey(e.currentTarget.value)} />}<Button fullWidth color="olive" leftSection={<IconRocket size={15} />} onClick={handleDownloadBundle}>Download bundle</Button></Stack></Card></Stack><Stack><Alert color="blue" title="About bundles">Bundles contain the agent, installer scripts, and tenant config. Single mode is one-use; Bulk mode uses token + secret.</Alert></Stack></SimpleGrid></Tabs.Panel><Tabs.Panel value="token" pt="md"><SimpleGrid cols={{ base: 1, md: 2 }} spacing="md"><Stack><Card withBorder radius="md" p="md"><Stack gap="md"><Text fw={700} size="sm">Create token</Text><Select label="Type" data={[{ value: "single", label: "Single use" }, { value: "bulk", label: "Bulk" }]} value={tokenKind} onChange={(v) => setTokenKind(v as any)} />{tokenKind === "bulk" && <NumberInput label="Max uses" min={1} value={tokenMaxUses} onChange={(v) => setTokenMaxUses(typeof v === 'number' ? v : '')} />}<Select label="Group" data={deviceGroupOptions.filter(o => o.value !== "all")} value={tokenGroupId} onChange={setTokenGroupId} clearable /><TextInput label="Note" value={tokenNote} onChange={(e) => setTokenNote(e.currentTarget.value)} /><Button color="olive" onClick={handleCreateEnrollToken}>Create token</Button></Stack></Card></Stack><Stack>{createdToken ? <Alert color="olive" title="New token"><Text size="xs" ff="monospace">Token: {createdToken.token}</Text></Alert> : <Text size="sm" c="dimmed">Generated token will appear here.</Text>}</Stack></SimpleGrid></Tabs.Panel></Tabs></Modal>
      <Modal opened={agentUpgradeOpen} onClose={() => setAgentUpgradeOpen(false)} title="Upgrade Agent" size="xl" centered><Stack gap="md"><Tabs value={agentUpgradeTab} onChange={(v) => setAgentUpgradeTab(v as any)}><Tabs.List grow><Tabs.Tab value="existing">Existing release</Tabs.Tab><Tabs.Tab value="quick-release">Quick add</Tabs.Tab></Tabs.List><Tabs.Panel value="existing" pt="md"><Select label="Release catalog" data={agentReleaseItems.map(r => ({ value: r.id, label: `${r.version} • ${r.channel}` }))} value={selectedReleaseId} onChange={setSelectedReleaseId} searchable /></Tabs.Panel><Tabs.Panel value="quick-release" pt="md"><Stack gap="xs"><TextInput label="Version" value={newReleaseVersion} onChange={(e) => setNewReleaseVersion(e.currentTarget.value)} /><TextInput label="URL" value={newReleaseUrl} onChange={(e) => setNewReleaseUrl(e.currentTarget.value)} /><TextInput label="SHA256" value={newReleaseSha} onChange={(e) => setNewReleaseSha(e.currentTarget.value)} /><Button size="xs" onClick={handleCreateRelease}>Register Release</Button></Stack></Tabs.Panel></Tabs><Group justify="flex-end"><Button variant="default" onClick={() => setAgentUpgradeOpen(false)}>Cancel</Button><Button color="olive" onClick={handleLaunchAgentUpgrade} disabled={!selectedReleaseId}>Start rollout</Button></Group></Stack></Modal>

      <Modal
        opened={manageGroupsOpen}
        onClose={() => {
          setManageGroupsOpen(false);
          qc.invalidateQueries({ queryKey: ["device-groups", tenantId] });
        }}
        title="Manage Groups"
        size="xl"
      >
        <DynamicGroupList />
      </Modal>
    </Box>
  );
}
