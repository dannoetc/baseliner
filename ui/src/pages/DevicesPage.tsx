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
  Drawer,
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
  IconActivity,
  IconArrowUpRight,
  IconCpu,
  IconChevronDown,
  IconUsers,
  IconFolderPlus,
} from "@tabler/icons-react";
import { useDebouncedValue, useDisclosure } from "@mantine/hooks";
import { useEffect, useMemo, useState, useRef } from "react";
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
import DynamicGroupEditor from "../components/dynamicGroups/DynamicGroupEditor";
import DynamicGroupList from "../components/dynamicGroups/DynamicGroupList";
import {
  complianceSignalMeta,
  healthSignalMeta,
  lifecycleSignalMeta,
  runSignalMeta,
} from "../lib/statusSignals";
import classes from "./DevicesPage.module.css";
import { Doughnut } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  ArcElement,
  Tooltip as ChartTooltip,
} from 'chart.js';

ChartJS.register(ArcElement, ChartTooltip);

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

const resolveCssColor = (name: string, fallback: string) => {
  if (typeof window === 'undefined') return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name);
  return value ? value.trim() : fallback;
};

const microGaugePlugin = {
  id: 'microGaugeInstruments',
  afterDatasetDraw(chart: any) {
    const { ctx, data } = chart;
    if (!data.datasets || !data.datasets[0]) return;
    const meta = chart.getDatasetMeta(0);
    if (!meta || !meta.data || !meta.data[0]) return;
    const { x: centerX, y: centerY, innerRadius, outerRadius } = meta.data[0];
    const dataset = data.datasets[0];
    const value = dataset.data[0];
    const total = dataset.data[0] + dataset.data[1];
    const needleColor = dataset.backgroundColor[0];

    ctx.save();
    const needleAngle = (value / total) * 240 + 150;
    const needleRad = (needleAngle * Math.PI) / 180;
    const xBase1 = centerX + Math.cos(needleRad - 0.08) * (innerRadius - 2);
    const yBase1 = centerY + Math.sin(needleRad - 0.08) * (innerRadius - 2);
    const xBase2 = centerX + Math.cos(needleRad + 0.08) * (innerRadius - 2);
    const yBase2 = centerY + Math.sin(needleRad + 0.08) * (innerRadius - 2);
    const xTip = centerX + Math.cos(needleRad) * (outerRadius + 3);
    const yTip = centerY + Math.sin(needleRad) * (outerRadius + 3);

    ctx.beginPath(); ctx.moveTo(xBase1, yBase1); ctx.lineTo(xBase2, yBase2); ctx.lineTo(xTip, yTip); ctx.closePath();
    ctx.fillStyle = needleColor; ctx.fill(); ctx.restore();
  }
};

function MicroGauge({ value, color = 'olive' }: { value: number, color?: string }) {
  const arcColor = resolveCssColor(`--mantine-color-${color}-6`, '#6c8b3d');
  const trackColor = resolveCssColor('--mantine-color-gray-2', '#e9ecef');
  const data = {
    datasets: [{
      data: [value, 100 - value],
      backgroundColor: [arcColor, trackColor],
      borderWidth: 0, circumference: 240, rotation: 240, cutout: '75%',
    }],
  };
  return (
    <Box className={classes.microGaugeContainer}>
      <Doughnut data={data} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { enabled: false } } }} plugins={[microGaugePlugin]} />
    </Box>
  );
}

function NeonStatusDot({ online }: { online: boolean }) {
  return (
    <div style={{ position: 'relative', width: 14, height: 14, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div className={online ? classes.neonLiveDot : classes.neonOfflineDot} />
    </div>
  );
}

const isDeviceOnline = (device: DeviceRow) => {
  if (!device.last_seen_at) return false;
  const lastSeen = new Date(device.last_seen_at).getTime();
  const now = Date.now();
  return (now - lastSeen) < (300 * 1000); // 5 mins
};

export default function DevicesPage() {
  const navigate = useNavigate();
  const location = useLocation();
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
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(initialState.selectedDeviceId);

  const [assignPolicyOpen, setAssignPolicyOpen] = useState(false);
  const [moveGroupOpen, setMoveGroupOpen] = useState(false);
  const [addDeviceOpen, setAddDeviceOpen] = useState(false);
  const [createGroupOpen, setCreateGroupOpen] = useState(false);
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

  const [hudOpened, { open: openHud, close: closeHud }] = useDisclosure(false);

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
    if (quickView === "needs-attention") return items.filter(d => (d.health?.status || '').toLowerCase() === "warn" || !isDeviceOnline(d) || (d.last_run?.status || '').toLowerCase() === "failed");
    if (quickView === "offline") return items.filter(d => !isDeviceOnline(d));
    return items.filter(d => !d.device_group_names?.length && !d.device_group_name);
  }, [items, quickView]);

  const selectedDevice = useMemo(() => visibleItems.find(item => item.id === selectedDeviceId) ?? null, [visibleItems, selectedDeviceId]);
  const deviceGroups = (deviceGroupsQuery.data as any)?.items ?? [];
  const deviceGroupOptions = [{ value: "all", label: "All groups" }, ...deviceGroups.map((g: any) => ({ value: String(g.id), label: String(g.name ?? g.id) }))];
  const policyOptions = ((policiesQuery.data as any)?.items ?? []).map((p: any) => ({ value: String(p.id), label: String(p.name ?? p.id) }));
  const agentReleaseItems = agentReleasesQuery.data?.items ?? [];

  useEffect(() => {
    const nextParams = buildDevicesQueryStateParams({ q, deviceGroupId, statusFilter, activeOnly, sortKey, quickView, offset, selectedDeviceId });
    const current = new URLSearchParams(location.search).toString();
    if (nextParams.toString() !== current) setSearchParams(nextParams, { replace: true });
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

  const openInspector = (id: string) => { setSelectedDeviceId(id); openHud(); };

  const allVisibleSelected = visibleItems.length > 0 && visibleItems.every(d => selectedIds.includes(d.id));
  const someVisibleSelected = selectedIds.length > 0 && !allVisibleSelected;

  if (devicesQuery.isLoading) return <Box p="xl"><Title order={2}>Fleet Matrix</Title><Text c="dimmed">Initializing hardware diagnostic link...</Text></Box>;
  if (devicesQuery.isError) return <QueryStateCard title="Connection Interrupted" message="Unable to establish link with Fleet Matrix." onRetry={() => devicesQuery.refetch()} technicalDetails={devicesQuery.error} />;

  return (
    <Box className={classes.devicesRoot}>
      <div className={classes.grain} />
      <Stack gap="lg">
        <Card radius="lg" p="md" className={`${classes.glassCard} ${classes.auraBox} ${classes.headerAura}`}>
          <Group justify="space-between" align="flex-end" wrap="nowrap">
            <Stack gap={2}><Title order={2} fz={24} fw={900} style={{ letterSpacing: '-1px' }}>Fleet Matrix</Title><Text fz={11} fw={800} c="gray.6" tt="uppercase" style={{ letterSpacing: '1px' }}>Inventory // Diagnostic Hub</Text></Stack>
            <Group gap="sm">
              <Button leftSection={<IconPlus size={16} />} color="olive" onClick={() => setAddDeviceOpen(true)}>Add Device</Button>
              <Button leftSection={<IconFolderPlus size={16} />} color="olive" variant="light" onClick={() => setCreateGroupOpen(true)}>Create Group</Button>
              <Button leftSection={<IconUsers size={16} />} color="neon" onClick={() => setManageGroupsOpen(true)}>Manage Groups</Button>
            </Group>
          </Group>
          <SimpleGrid cols={{ base: 1, sm: 2, md: 5 }} spacing="md" mt="xl">
            <TextInput placeholder="Search hostname..." leftSection={<IconSearch size={16} />} value={q} onChange={(e) => setQ(e.currentTarget.value)} className={classes.tacticalSearch} />
            <Select data={deviceGroupOptions} value={deviceGroupId} onChange={(v) => setDeviceGroupId(v || 'all')} variant="filled" />
            <Select data={[{ value: 'all', label: 'All Status' }, { value: 'active', label: 'Active' }, { value: 'deleted', label: 'Deleted' }]} value={statusFilter} onChange={(v) => setStatusFilter(v || 'all')} variant="filled" />
            <Select data={[{ value: 'last_seen_desc', label: 'Last seen (newest)' }, { value: 'last_seen_asc', label: 'Last seen (oldest)' }, { value: 'hostname_asc', label: 'Hostname (A–Z)' }]} value={sortKey} onChange={(v) => setSortKey(v || 'last_seen_desc')} variant="filled" />
            <SegmentedControl value={quickView} onChange={(v) => setQuickView(v as QuickView)} data={["all", "needs-attention", "offline"].map(v => ({ label: v.replace('-', ' ').toUpperCase(), value: v }))} size="xs" />
          </SimpleGrid>
        </Card>

        <Card radius="lg" p={0} className={`${classes.glassCard} ${classes.inventoryTableContainer}`}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th style={{ width: 40 }}><Checkbox checked={allVisibleSelected} indeterminate={someVisibleSelected} onChange={(e) => setSelectedIds(e.currentTarget.checked ? visibleItems.map(d => d.id) : [])} /></Table.Th>
                <Table.Th className={classes.monoHeader}>Endpoint // Identifier</Table.Th>
                <Table.Th className={classes.monoHeader}>OS_Platform</Table.Th>
                <Table.Th className={classes.monoHeader}>Compliance</Table.Th>
                <Table.Th className={classes.monoHeader}>Status</Table.Th>
                <Table.Th className={classes.monoHeader}>Last_Seen</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {visibleItems.map((device) => {
                const online = isDeviceOnline(device);
                const score = device.health?.compliance_score ?? 100;
                const isActive = selectedDeviceId === device.id;
                const isSelected = selectedIds.includes(device.id);

                return (
                  <Table.Tr key={device.id} className={`${classes.diagnosticStrip} ${isActive ? classes.diagnosticStripActive : ''}`} onClick={() => openInspector(device.id)}>
                    <Table.Td onClick={(e) => e.stopPropagation()}><Checkbox checked={isSelected} onChange={(e) => { const on = e.currentTarget.checked; setSelectedIds(prev => on ? [...prev, device.id] : prev.filter(id => id !== device.id)) }} /></Table.Td>
                    <Table.Td><Stack gap={0}><Text className={classes.hostnameLink}>{device.hostname || 'UNNAMED_HOST'}</Text><Text fz={10} c="dimmed" ff="monospace">{device.id.slice(0, 8)}...{device.device_key}</Text></Stack></Table.Td>
                    <Table.Td><Group gap="xs"><IconDeviceDesktop size={14} color="gray" /><Text fz="xs" fw={600}>{device.os} {device.arch}</Text></Group></Table.Td>
                    <Table.Td><Group gap="sm"><MicroGauge value={score} color={score < 100 ? 'orange' : 'olive'} /><Text fz="xs" fw={800}>{score}%</Text></Group></Table.Td>
                    <Table.Td><Group gap="xs"><NeonStatusDot online={online} /><Text fz={10} fw={800} tt="uppercase" c={online ? "olive.7" : "gray.6"}>{online ? "Online" : "Offline"}</Text></Group></Table.Td>
                    <Table.Td><Text fz="xs" fw={600}>{new Date(device.last_seen_at || '').toLocaleTimeString()}</Text></Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </Card>
      </Stack>

      <Drawer opened={hudOpened} onClose={closeHud} position="right" size="md" title="[ HARDWARE_DIAGNOSTIC_HUD ]" className={classes.hardwareHud} styles={{ content: { background: 'rgba(15, 20, 18, 0.98)', color: 'white' }, header: { background: 'transparent', borderBottom: '1px solid rgba(108, 139, 61, 0.3)', padding: '20px' }, title: { fontFamily: 'IBM Plex Mono', fontWeight: 800, color: 'var(--mantine-color-olive-5)' } }}>
        {selectedDevice && (
          <Stack p="md" gap="xl">
            <Box><Text className={classes.hudSectionLabel}>// SYSTEM_IDENTIFIER</Text><Stack gap={4}><div className={classes.hudEntry}><span className={classes.hudKey}>HOSTNAME</span><span className={classes.hudValue}>{selectedDevice.hostname}</span></div><div className={classes.hudEntry}><span className={classes.hudKey}>DEVICE_ID</span><span className={classes.hudValue}>{selectedDevice.id}</span></div><div className={classes.hudEntry}><span className={classes.hudKey}>OS_BUILD</span><span className={classes.hudValue}>{selectedDevice.os_version}</span></div></Stack></Box>
            <Box><Text className={classes.hudSectionLabel}>// TELEMETRY_SNAPSHOT</Text><Card withBorder p="md" radius="md" style={{ background: 'rgba(255,255,255,0.03)', borderColor: 'rgba(108,139,61,0.2)' }}><Group justify="space-between"><Stack gap={0}><Text fz={10} fw={800} c="olive.5">COMPLIANCE</Text><Text fz={24} fw={900}>{selectedDevice.health?.compliance_score ?? 100}%</Text></Stack><IconShieldCheck size={40} color="var(--mantine-color-olive-6)" /></Group></Card></Box>
            <Box><Text className={classes.hudSectionLabel}>// QUICK_COMMANDS</Text><SimpleGrid cols={2} spacing="sm"><Button variant="outline" color="olive" leftSection={<IconRocket size={14} />} className={classes.monoHeader} onClick={() => queueCommand("Force Sync", [selectedDevice.id], { type: "trigger_run", priority: 10 })}>FORCE_SYNC</Button><Button variant="outline" color="orange" leftSection={<IconActivity size={14} />} className={classes.monoHeader} onClick={() => queueCommand("Diagnostics", [selectedDevice.id], { type: "one_off", priority: 20, payload: { op: "collect_diagnostics" } })}>DIAGNOSTICS</Button></SimpleGrid></Box>
            <Button fullWidth component={Link} to={`/devices/${selectedDevice.id}`} rightSection={<IconArrowUpRight size={16} />}>OPEN_FULL_BLUEPRINT</Button>
          </Stack>
        )}
      </Drawer>

      {selectedIds.length > 0 && (
        <Box className={classes.bulkDock}>
          <Group justify="space-between" align="center">
            <Text className={classes.bulkDockLabel}>[ {selectedIds.length}_ASSETS_LOCKED ]</Text>
            <Group gap="sm">
              <Button size="xs" variant="subtle" color="gray" className={classes.monoHeader} onClick={() => setSelectedIds([])}>[ RELEASE_LOCK ]</Button>
              <Menu position="top-end" withinPortal shadow="xl" width={220}>
                <Menu.Target><Button size="sm" color="olive" rightSection={<IconChevronDown size={14} />}>EXECUTE_COMMAND</Button></Menu.Target>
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
        </Box>
      )}

      <RunLibraryScriptModal opened={runScriptOpen} onClose={() => setRunScriptOpen(false)} onSubmit={handleRunScript} deviceCount={selectedIds.length} />
      <Modal opened={assignPolicyOpen} onClose={() => setAssignPolicyOpen(false)} title="Assign policy" centered><Stack><Select label="Policy" placeholder="Select policy" data={policyOptions} value={policyId} onChange={setPolicyId} searchable nothingFoundMessage="No policies found" /><Group justify="flex-end"><Button variant="default" onClick={() => setAssignPolicyOpen(false)}>Cancel</Button><Button onClick={handleAssignPolicy} disabled={!policyId}>Assign</Button></Group></Stack></Modal>
      <Modal opened={moveGroupOpen} onClose={() => setMoveGroupOpen(false)} title="Move to group" centered><Stack><Select label="Device group" placeholder="Select group" data={deviceGroupOptions.filter((opt) => opt.value !== "all")} value={targetGroupId} onChange={setTargetGroupId} searchable nothingFoundMessage="No groups found" /><Group justify="flex-end"><Button variant="default" onClick={() => setMoveGroupOpen(false)}>Cancel</Button><Button onClick={handleMoveGroup} disabled={!targetGroupId}>Move</Button></Group></Stack></Modal>
      <Modal opened={confirmAction !== null} onClose={() => setConfirmAction(null)} title="Confirm Action" centered><Stack><Text size="sm">Type <b>confirm</b> to proceed with {confirmAction}.</Text><TextInput value={confirmText} onChange={(e) => setConfirmText(e.currentTarget.value)} /><Button color="red" disabled={confirmText.toLowerCase() !== 'confirm'} onClick={handleConfirmedAction}>Continue</Button></Stack></Modal>
      <Modal opened={addDeviceOpen} onClose={() => setAddDeviceOpen(false)} title="Add device" size="xl" centered><Tabs defaultValue="bundle" variant="outline"><Tabs.List grow><Tabs.Tab value="bundle">Installer bundle</Tabs.Tab><Tabs.Tab value="token">Enrollment token</Tabs.Tab></Tabs.List><Tabs.Panel value="bundle" pt="md"><SimpleGrid cols={{ base: 1, md: 2 }} spacing="md"><Stack><Card withBorder radius="md" p="md"><Stack gap="md"><Text fw={700} size="sm">Bundle profile</Text><SegmentedControl fullWidth value={bundleTokenKind} onChange={(v) => setBundleTokenKind(v as any)} data={[{ value: "single", label: "Single" }, { value: "bulk", label: "Bulk" }]} />{bundleTokenKind === "bulk" && <NumberInput label="Max enrollments" min={1} value={bundleMaxUses} onChange={(v) => setBundleMaxUses(typeof v === 'number' ? v : '')} />}<Divider /><Text fw={600} size="xs">Identity strategy</Text><SegmentedControl value={bundleIdentityMode} onChange={(v) => setBundleIdentityMode(v as any)} data={[{ value: "hostname", label: "Hostname" }, { value: "explicit", label: "Explicit" }]} size="xs" />{bundleIdentityMode === "explicit" && <TextInput label="Device key override" placeholder="dbcheck-node-1" value={bundleDeviceKey} onChange={(e) => setBundleDeviceKey(e.currentTarget.value)} />}<Button fullWidth color="olive" leftSection={<IconRocket size={15} />} onClick={handleDownloadBundle}>Download bundle</Button></Stack></Card></Stack><Stack><Alert color="blue" title="About bundles">Bundles contain the agent, installer scripts, and tenant config. Single mode is one-use; Bulk mode uses token + secret.</Alert></Stack></SimpleGrid></Tabs.Panel><Tabs.Panel value="token" pt="md"><SimpleGrid cols={{ base: 1, md: 2 }} spacing="md"><Stack><Card withBorder radius="md" p="md"><Stack gap="md"><Text fw={700} size="sm">Create token</Text><Select label="Type" data={[{ value: "single", label: "Single use" }, { value: "bulk", label: "Bulk" }]} value={tokenKind} onChange={(v) => setTokenKind(v as any)} />{tokenKind === "bulk" && <NumberInput label="Max uses" min={1} value={tokenMaxUses} onChange={(v) => setTokenMaxUses(typeof v === 'number' ? v : '')} />}<Select label="Group" data={deviceGroupOptions.filter(o => o.value !== "all")} value={tokenGroupId} onChange={setTokenGroupId} clearable /><TextInput label="Note" value={tokenNote} onChange={(e) => setTokenNote(e.currentTarget.value)} /><Button color="olive" onClick={handleCreateEnrollToken}>Create token</Button></Stack></Card></Stack><Stack>{createdToken ? <Alert color="olive" title="New token"><Text size="xs" ff="monospace">Token: {createdToken.token}</Text></Alert> : <Text size="sm" c="dimmed">Generated token will appear here.</Text>}</Stack></SimpleGrid></Tabs.Panel></Tabs></Modal>
      <Modal opened={agentUpgradeOpen} onClose={() => setAgentUpgradeOpen(false)} title="Upgrade Agent" size="xl" centered><Stack gap="md"><Tabs value={agentUpgradeTab} onChange={(v) => setAgentUpgradeTab(v as any)}><Tabs.List grow><Tabs.Tab value="existing">Existing release</Tabs.Tab><Tabs.Tab value="quick-release">Quick add</Tabs.Tab></Tabs.List><Tabs.Panel value="existing" pt="md"><Select label="Release catalog" data={agentReleaseItems.map(r => ({ value: r.id, label: `${r.version} • ${r.channel}` }))} value={selectedReleaseId} onChange={setSelectedReleaseId} searchable /></Tabs.Panel><Tabs.Panel value="quick-release" pt="md"><Stack gap="xs"><TextInput label="Version" value={newReleaseVersion} onChange={(e) => setNewReleaseVersion(e.currentTarget.value)} /><TextInput label="URL" value={newReleaseUrl} onChange={(e) => setNewReleaseUrl(e.currentTarget.value)} /><TextInput label="SHA256" value={newReleaseSha} onChange={(e) => setNewReleaseSha(e.currentTarget.value)} /><Button size="xs" onClick={handleCreateRelease}>Register Release</Button></Stack></Tabs.Panel></Tabs><Group justify="flex-end"><Button variant="default" onClick={() => setAgentUpgradeOpen(false)}>Cancel</Button><Button color="olive" onClick={handleLaunchAgentUpgrade} disabled={!selectedReleaseId}>Start rollout</Button></Group></Stack></Modal>

      <DynamicGroupEditor
        opened={createGroupOpen}
        onClose={() => setCreateGroupOpen(false)}
        onSaved={async () => {
          setCreateGroupOpen(false);
          await qc.invalidateQueries({ queryKey: ["device-groups", tenantId] });
        }}
      />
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
