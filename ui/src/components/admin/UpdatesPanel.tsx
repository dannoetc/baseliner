import { useMemo, useState } from "react";
import {
  Alert,
  Anchor,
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
import { Link } from "react-router-dom";
import * as adminApi from "../../lib/adminApi";
import { api, type SoftwareLibraryListItem } from "../../lib/api";

type UpdateScopeType = "tenant" | "device" | "group";
type UpdateSource = "winget" | "windows_update";
type UpdateClass = "security" | "quality";
type RebootPolicy = "defer" | "allow";

type OfferFreshnessMeta = {
  state: "fresh" | "aging" | "stale" | "unknown";
  label: string;
  tone: "olive" | "yellow" | "orange" | "gray";
  detail: string;
};

type OfferOwnershipMeta = {
  state:
    | "managed_by_policy"
    | "library_managed"
    | "ad_hoc"
    | "windows_update"
    | "unclassified";
  label: string;
  tone: "olive" | "teal" | "gray" | "blue" | "yellow";
  detail: string;
};

type ApplicationOwnershipSummary = {
  state: "managed_by_policy" | "library_managed" | "ad_hoc" | "mixed" | "unclassified";
  label: string;
  tone: "olive" | "teal" | "gray" | "yellow";
  detail: string;
};

type ApplicationMaintenanceRow = {
  key: string;
  name: string;
  deviceCount: number;
  deviceLabel: string;
  offerCount: number;
  versionLabel: string;
  rebootRequiredCount: number;
  freshness: OfferFreshnessMeta;
  ownership: ApplicationOwnershipSummary;
  maintenanceLabel: string;
  maintenanceDetail: string;
  libraryHref: string | null;
};

const UPDATE_OFFER_LIMIT = 500;
const APPLICATION_ROW_LIMIT = 12;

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

function normalizeLookupValue(value?: string | null) {
  return String(value ?? "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}

function relativeTimeLabelFrom(value?: string | null, nowMs: number = Date.now()) {
  if (!value) return "—";
  const ts = new Date(value).getTime();
  if (Number.isNaN(ts)) return "—";
  const diff = nowMs - ts;
  if (diff < 0) return "just now";
  const seconds = Math.floor(diff / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months}mo ago`;
  const years = Math.floor(months / 12);
  return `${years}y ago`;
}

function formatTimestampLabel(value?: string | null) {
  if (!value) return "Unknown";
  const ts = new Date(value).getTime();
  if (Number.isNaN(ts)) return "Unknown";
  return new Date(ts).toLocaleString();
}

function mapOfferFreshness(offer: adminApi.DeviceUpdateOfferRecord): OfferFreshnessMeta {
  const relativeLabel = relativeTimeLabelFrom(offer.detected_at);
  const absoluteLabel = formatTimestampLabel(offer.detected_at);
  if (offer.freshness_state === "fresh" && offer.freshness_age_hours != null) {
    return {
      state: "fresh",
      label: "Fresh",
      tone: "olive",
      detail: `Detected ${relativeLabel} (${absoluteLabel}).`,
    };
  }
  if (offer.freshness_state === "aging" && offer.freshness_age_hours != null) {
    return {
      state: "aging",
      label: "Aging",
      tone: "yellow",
      detail: `Detected ${relativeLabel}. Run another scan if you need same-day confidence.`,
    };
  }
  if (offer.freshness_state === "stale" && offer.freshness_age_hours != null) {
    return {
      state: "stale",
      label: "Stale",
      tone: "orange",
      detail: `Detected ${relativeLabel}. Cached data is older than 3 days.`,
    };
  }

  const detectedMs = new Date(offer.detected_at).getTime();
  if (Number.isNaN(detectedMs)) {
    return {
      state: "unknown",
      label: "Unknown",
      tone: "gray",
      detail: "Detection time could not be parsed for this cached offer.",
    };
  }

  const ageHours = Math.max(0, (Date.now() - detectedMs) / (1000 * 60 * 60));
  if (ageHours < 24) {
    return {
      state: "fresh",
      label: "Fresh",
      tone: "olive",
      detail: `Detected ${relativeLabel} (${absoluteLabel}).`,
    };
  }
  if (ageHours < 72) {
    return {
      state: "aging",
      label: "Aging",
      tone: "yellow",
      detail: `Detected ${relativeLabel}. Run another scan if you need same-day confidence.`,
    };
  }
  return {
    state: "stale",
    label: "Stale",
    tone: "orange",
    detail: `Detected ${relativeLabel}. Cached data is older than 3 days.`,
  };
}

function mapOfferOwnership(offer: adminApi.DeviceUpdateOfferRecord): OfferOwnershipMeta {
  if (offer.source !== "winget" || offer.ownership_state === "windows_update") {
    return {
      state: "windows_update",
      label: "Windows Update",
      tone: "blue",
      detail: "Handled as an operating system update, not a Software Library application.",
    };
  }
  if (offer.ownership_state === "managed_by_policy") {
    return {
      state: "managed_by_policy",
      label: "Managed by policy",
      tone: "olive",
      detail: offer.ownership_library_item_name
        ? `${offer.ownership_library_item_name} is already declared in policy.`
        : "This application is already declared in policy.",
    };
  }
  if (offer.ownership_state === "library_managed") {
    return {
      state: "library_managed",
      label: "Library managed",
      tone: "teal",
      detail: offer.ownership_library_item_name
        ? `${offer.ownership_library_item_name} exists in Software Library, but is not assigned to policy yet.`
        : "Exists in Software Library, but is not assigned to policy yet.",
    };
  }
  if (offer.ownership_state === "ad_hoc") {
    return {
      state: "ad_hoc",
      label: "Ad hoc",
      tone: "gray",
      detail: "Detected as a raw update offer. Baseliner is not managing this application yet.",
    };
  }
  return {
    state: "unclassified",
    label: "Unclassified",
    tone: "yellow",
    detail: "Ownership data was not returned for this offer.",
  };
}

function buildSoftwareLibraryById(items: SoftwareLibraryListItem[]) {
  return new Map(items.map((item) => [item.id, item] as const));
}

function buildSoftwareLibraryItemHref(item: Pick<SoftwareLibraryListItem, "id" | "scope">) {
  const params = new URLSearchParams();
  params.set("tab", "software");
  params.set("softwareId", item.id);
  params.set("softwareScope", item.scope === "global" ? "global" : "local");
  return `/library?${params.toString()}`;
}

function summarizeApplicationOwnership(ownerships: OfferOwnershipMeta[]): ApplicationOwnershipSummary {
  const counts = ownerships.reduce(
    (acc, ownership) => {
      acc[ownership.state] = (acc[ownership.state] ?? 0) + 1;
      return acc;
    },
    {} as Record<OfferOwnershipMeta["state"], number>
  );
  const activeStates = Object.entries(counts).filter(([, count]) => count > 0);
  if (activeStates.length <= 1) {
    const state = (activeStates[0]?.[0] ?? "unclassified") as OfferOwnershipMeta["state"];
    if (state === "managed_by_policy") {
      return {
        state,
        label: "Managed by policy",
        tone: "olive",
        detail: "Every loaded device offer for this application is already governed by policy.",
      };
    }
    if (state === "library_managed") {
      return {
        state,
        label: "Library managed",
        tone: "teal",
        detail: "The application exists in Software Library, but the loaded offers are not yet policy-managed.",
      };
    }
    if (state === "ad_hoc") {
      return {
        state,
        label: "Ad hoc",
        tone: "gray",
        detail: "The loaded offers are raw update detections without Software Library or policy ownership.",
      };
    }
    return {
      state: "unclassified",
      label: "Unclassified",
      tone: "yellow",
      detail: "Ownership data is incomplete for the loaded offers in this application group.",
    };
  }

  const mixedSummary = [
    counts.managed_by_policy ? `${counts.managed_by_policy} policy-managed` : null,
    counts.library_managed ? `${counts.library_managed} library-managed` : null,
    counts.ad_hoc ? `${counts.ad_hoc} ad hoc` : null,
    counts.unclassified ? `${counts.unclassified} unclassified` : null,
  ]
    .filter(Boolean)
    .join(", ");

  return {
    state: "mixed",
    label: "Mixed ownership",
    tone: "yellow",
    detail: `Loaded offers span multiple ownership states: ${mixedSummary}.`,
  };
}

function summarizeApplicationFreshness(
  offers: adminApi.DeviceUpdateOfferRecord[],
  freshnessItems: OfferFreshnessMeta[]
): OfferFreshnessMeta {
  const stale = freshnessItems.filter((item) => item.state === "stale").length;
  const aging = freshnessItems.filter((item) => item.state === "aging").length;
  const oldest = offers
    .map((offer) => new Date(offer.detected_at).getTime())
    .filter((value) => !Number.isNaN(value))
    .sort((left, right) => left - right)[0];
  const oldestLabel = oldest ? relativeTimeLabelFrom(new Date(oldest).toISOString()) : "—";

  if (stale > 0) {
    return {
      state: "stale",
      label: "Stale",
      tone: "orange",
      detail: `${stale} device offer(s) are stale. Oldest cached offer ${oldestLabel}.`,
    };
  }
  if (aging > 0) {
    return {
      state: "aging",
      label: "Aging",
      tone: "yellow",
      detail: `${aging} device offer(s) are aging. Oldest cached offer ${oldestLabel}.`,
    };
  }
  if (freshnessItems.some((item) => item.state === "fresh")) {
    return {
      state: "fresh",
      label: "Fresh",
      tone: "olive",
      detail: `All loaded offers for this application were detected recently. Oldest cached offer ${oldestLabel}.`,
    };
  }
  return {
    state: "unknown",
    label: "Unknown",
    tone: "gray",
    detail: "Detection age could not be established for the loaded offers in this application group.",
  };
}

function applicationMaintenanceCopy(ownership: ApplicationOwnershipSummary) {
  if (ownership.state === "managed_by_policy") {
    return {
      label: "Governed by policy",
      detail: "Use the raw device rows below when you need to inspect or trigger execution.",
    };
  }
  if (ownership.state === "library_managed") {
    return {
      label: "Assign to policy",
      detail: "The package exists in Software Library, but it is not yet being enforced through policy.",
    };
  }
  if (ownership.state === "ad_hoc") {
    return {
      label: "Candidate for onboarding",
      detail: "This application is only showing up as a raw update target today.",
    };
  }
  return {
    label: "Normalize ownership",
    detail: "The loaded offers do not agree on one ownership path yet.",
  };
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
  const [applicationSearch, setApplicationSearch] = useState("");
  const [showAllApplications, setShowAllApplications] = useState(false);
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
        limit: UPDATE_OFFER_LIMIT,
      }),
    enabled: !!tenantId,
  });
  const softwareLibraryQ = useQuery({
    queryKey: ["software-library-v2", "updates-panel", tenantId],
    enabled: !!tenantId,
    queryFn: () => api.listSoftwareLibraryV2({ scope: "all", limit: 500, include_inactive: false }),
    staleTime: 60_000,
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

  const offers = offersQ.data ?? [];
  const softwareLibraryById = useMemo(
    () => buildSoftwareLibraryById(softwareLibraryQ.data?.items ?? []),
    [softwareLibraryQ.data?.items]
  );
  const applicationRows = useMemo<ApplicationMaintenanceRow[]>(() => {
    const grouped = new Map<
      string,
      {
        name: string;
        offers: adminApi.DeviceUpdateOfferRecord[];
        ownerships: OfferOwnershipMeta[];
        freshnessItems: OfferFreshnessMeta[];
        deviceIds: Set<string>;
        versions: Set<string>;
        rebootRequiredCount: number;
        libraryItemIds: Set<string>;
      }
    >();

    for (const offer of offers) {
      if (offer.source !== "winget") continue;
      const key = normalizeLookupValue(offer.update_key || offer.title) || offer.id;
      const existing = grouped.get(key) ?? {
        name: offer.title || offer.update_key || "Unknown application",
        offers: [],
        ownerships: [],
        freshnessItems: [],
        deviceIds: new Set<string>(),
        versions: new Set<string>(),
        rebootRequiredCount: 0,
        libraryItemIds: new Set<string>(),
      };
      existing.offers.push(offer);
      existing.ownerships.push(mapOfferOwnership(offer));
      existing.freshnessItems.push(mapOfferFreshness(offer));
      existing.deviceIds.add(offer.device_id);
      if (offer.available_version || offer.current_version) {
        existing.versions.add(offer.available_version || offer.current_version || "");
      }
      if (offer.reboot_required) existing.rebootRequiredCount += 1;
      if (offer.ownership_library_item_id) {
        existing.libraryItemIds.add(offer.ownership_library_item_id);
      }
      grouped.set(key, existing);
    }

    return Array.from(grouped.entries())
      .map(([key, group]) => {
        const ownership = summarizeApplicationOwnership(group.ownerships);
        const freshness = summarizeApplicationFreshness(group.offers, group.freshnessItems);
        const maintenance = applicationMaintenanceCopy(ownership);
        const [singleLibraryItemId] = Array.from(group.libraryItemIds);
        const libraryItem =
          group.libraryItemIds.size === 1 && singleLibraryItemId
            ? softwareLibraryById.get(singleLibraryItemId) ?? null
            : null;
        return {
          key,
          name: group.name,
          deviceCount: group.deviceIds.size,
          deviceLabel: group.deviceIds.size === 1 ? "1 device" : `${group.deviceIds.size} devices`,
          offerCount: group.offers.length,
          versionLabel:
            group.versions.size === 0
              ? "—"
              : group.versions.size === 1
                ? Array.from(group.versions)[0] || "—"
                : `${group.versions.size} versions`,
          rebootRequiredCount: group.rebootRequiredCount,
          freshness,
          ownership,
          maintenanceLabel: maintenance.label,
          maintenanceDetail: maintenance.detail,
          libraryHref: libraryItem ? buildSoftwareLibraryItemHref(libraryItem) : null,
        } satisfies ApplicationMaintenanceRow;
      })
      .sort((left, right) => {
        const ownershipRank = (row: ApplicationMaintenanceRow) => {
          if (row.ownership.state === "mixed") return 0;
          if (row.ownership.state === "ad_hoc") return 1;
          if (row.ownership.state === "library_managed") return 2;
          if (row.ownership.state === "managed_by_policy") return 3;
          return 4;
        };
        const freshnessRank = (row: ApplicationMaintenanceRow) => {
          if (row.freshness.state === "stale") return 0;
          if (row.freshness.state === "aging") return 1;
          if (row.freshness.state === "fresh") return 2;
          return 3;
        };
        return (
          ownershipRank(left) - ownershipRank(right) ||
          freshnessRank(left) - freshnessRank(right) ||
          right.deviceCount - left.deviceCount ||
          left.name.localeCompare(right.name)
        );
      });
  }, [offers, softwareLibraryById]);
  const filteredApplicationRows = useMemo(() => {
    const query = applicationSearch.trim().toLowerCase();
    if (!query) return applicationRows;
    return applicationRows.filter((row) => {
      return (
        row.name.toLowerCase().includes(query) ||
        row.ownership.label.toLowerCase().includes(query) ||
        row.maintenanceLabel.toLowerCase().includes(query)
      );
    });
  }, [applicationRows, applicationSearch]);
  const visibleApplicationRows =
    showAllApplications || filteredApplicationRows.length <= APPLICATION_ROW_LIMIT
      ? filteredApplicationRows
      : filteredApplicationRows.slice(0, APPLICATION_ROW_LIMIT);
  const hasApplicationOverflow = filteredApplicationRows.length > APPLICATION_ROW_LIMIT;
  const applicationSummary = useMemo(() => {
    return applicationRows.reduce(
      (acc, row) => {
        acc.total += 1;
        if (row.ownership.state === "managed_by_policy") acc.managedByPolicy += 1;
        else if (row.ownership.state === "library_managed") acc.libraryManaged += 1;
        else if (row.ownership.state === "ad_hoc") acc.adHoc += 1;
        else if (row.ownership.state === "mixed") acc.mixed += 1;
        if (row.freshness.state === "stale") acc.stale += 1;
        return acc;
      },
      { total: 0, managedByPolicy: 0, libraryManaged: 0, adHoc: 0, mixed: 0, stale: 0 }
    );
  }, [applicationRows]);
  const estimatedMatchingOffers = useMemo(() => {
    if (offerDeviceId.trim()) return null;
    if (offerSourceFilter === "winget") return summaryQ.data?.winget_available ?? null;
    if (offerSourceFilter === "windows_update") {
      return summaryQ.data?.windows_update_available ?? null;
    }
    return summaryQ.data?.total_available ?? null;
  }, [offerDeviceId, offerSourceFilter, summaryQ.data]);
  const partialOfferWindow =
    estimatedMatchingOffers != null && offers.length < estimatedMatchingOffers;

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
            <Title order={5}>Applications needing attention</Title>
            <Text c="dimmed" size="sm">
              Group winget-backed updates by application so ownership and next action are readable
              before you inspect raw device rows. Windows Update patches stay in the raw offer
              table below.
            </Text>
          </div>
          <TextInput
            label="Filter applications"
            placeholder="Name, ownership, or next step"
            value={applicationSearch}
            onChange={(e) => {
              setApplicationSearch(e.currentTarget.value);
              setShowAllApplications(false);
            }}
            w={280}
          />
        </Group>

        <Group gap="xs" mb="sm">
          <Badge variant="light" color="gray">
            {applicationSummary.total} applications
          </Badge>
          <Badge variant="light" color="olive">
            {applicationSummary.managedByPolicy} managed
          </Badge>
          <Badge variant="light" color="teal">
            {applicationSummary.libraryManaged} library only
          </Badge>
          <Badge variant="light" color="gray">
            {applicationSummary.adHoc} ad hoc
          </Badge>
          {applicationSummary.mixed > 0 ? (
            <Badge variant="light" color="yellow">
              {applicationSummary.mixed} mixed
            </Badge>
          ) : null}
          {applicationSummary.stale > 0 ? (
            <Badge variant="light" color="orange">
              {applicationSummary.stale} stale
            </Badge>
          ) : null}
        </Group>

        {partialOfferWindow ? (
          <Alert color="yellow" mb="sm" title="Partial offer window">
            Loaded the first {offers.length} of {estimatedMatchingOffers} matching offer rows for
            this view. Narrow the filters if you need an exact grouped application count.
          </Alert>
        ) : null}

        <Table withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Application</Table.Th>
              <Table.Th>Devices</Table.Th>
              <Table.Th>Ownership</Table.Th>
              <Table.Th>Freshness</Table.Th>
              <Table.Th>Version</Table.Th>
              <Table.Th>Next step</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {offerSourceFilter === "windows_update" ? (
              <Table.Tr>
                <Table.Td colSpan={6}>
                  <Text size="sm" c="dimmed">
                    The applications view groups winget-backed software updates only. Switch the
                    source filter back to `All sources` or `winget` to review application
                    ownership.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : visibleApplicationRows.length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={6}>
                  <Text size="sm" c="dimmed">
                    No application rows match the current filters. Queue a scan to populate winget
                    offers, or broaden the filters.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              visibleApplicationRows.map((row) => (
                <Table.Tr key={row.key}>
                  <Table.Td>
                    <Stack gap={2}>
                      <Text size="sm" fw={600}>
                        {row.name}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {row.offerCount} offer row{row.offerCount === 1 ? "" : "s"} across{" "}
                        {row.deviceLabel}
                      </Text>
                    </Stack>
                  </Table.Td>
                  <Table.Td>
                    <Stack gap={2}>
                      <Text size="sm">{row.deviceLabel}</Text>
                      <Text size="xs" c="dimmed">
                        {row.rebootRequiredCount > 0
                          ? `${row.rebootRequiredCount} require reboot`
                          : "No reboot signal"}
                      </Text>
                    </Stack>
                  </Table.Td>
                  <Table.Td>
                    <Stack gap={2}>
                      <Badge variant="light" color={row.ownership.tone}>
                        {row.ownership.label}
                      </Badge>
                      <Text size="xs" c="dimmed">
                        {row.ownership.detail}
                      </Text>
                      {row.libraryHref ? (
                        <Anchor size="xs" component={Link} to={row.libraryHref}>
                          Library item
                        </Anchor>
                      ) : null}
                    </Stack>
                  </Table.Td>
                  <Table.Td>
                    <Stack gap={2}>
                      <Badge variant="light" color={row.freshness.tone}>
                        {row.freshness.label}
                      </Badge>
                      <Text size="xs" c="dimmed">
                        {row.freshness.detail}
                      </Text>
                    </Stack>
                  </Table.Td>
                  <Table.Td>{row.versionLabel}</Table.Td>
                  <Table.Td>
                    <Stack gap={2}>
                      <Text size="sm" fw={600}>
                        {row.maintenanceLabel}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {row.maintenanceDetail}
                      </Text>
                    </Stack>
                  </Table.Td>
                </Table.Tr>
              ))
            )}
          </Table.Tbody>
        </Table>

        {hasApplicationOverflow ? (
          <Group justify="space-between" mt="sm">
            <Text size="sm" c="dimmed">
              Showing {visibleApplicationRows.length} of {filteredApplicationRows.length}{" "}
              applications based on the current loaded offers.
            </Text>
            <Button
              size="xs"
              variant="light"
              onClick={() => setShowAllApplications((current) => !current)}
            >
              {showAllApplications
                ? "Show fewer"
                : `Show all ${filteredApplicationRows.length}`}
            </Button>
          </Group>
        ) : null}
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" align="flex-end" mb="sm">
          <div>
            <Title order={5}>Detected update offers</Title>
            <Text c="dimmed" size="sm">
              Filter by source or device to inspect the exact cached provider rows returned by the
              last scan. Use this table when you need device-level detail, Windows Update patches,
              or raw evidence behind the grouped application view.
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
              <Table.Th>Ownership</Table.Th>
              <Table.Th>Freshness</Table.Th>
              <Table.Th>Classification</Table.Th>
              <Table.Th>Reboot</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(offersQ.data ?? []).length === 0 ? (
              <Table.Tr>
                <Table.Td colSpan={8}>
                  <Text size="sm" c="dimmed">
                    No detected updates yet. Queue a scan to populate this view.
                  </Text>
                </Table.Td>
              </Table.Tr>
            ) : (
              (offersQ.data ?? []).map((row) => {
                const ownership = mapOfferOwnership(row);
                const freshness = mapOfferFreshness(row);
                const libraryItem =
                  row.ownership_library_item_id &&
                  softwareLibraryById.has(row.ownership_library_item_id)
                    ? softwareLibraryById.get(row.ownership_library_item_id) ?? null
                    : null;
                const libraryHref = libraryItem
                  ? buildSoftwareLibraryItemHref(libraryItem)
                  : null;

                return (
                <Table.Tr key={row.id}>
                  <Table.Td>{row.device_id}</Table.Td>
                  <Table.Td>{prettySource(row.source)}</Table.Td>
                  <Table.Td>{row.title}</Table.Td>
                  <Table.Td>{row.available_version || row.current_version || "—"}</Table.Td>
                  <Table.Td>
                    <Stack gap={2}>
                      <Badge variant="light" color={ownership.tone}>
                        {ownership.label}
                      </Badge>
                      <Text size="xs" c="dimmed">
                        {ownership.detail}
                      </Text>
                      {libraryHref ? (
                        <Anchor size="xs" component={Link} to={libraryHref}>
                          Library item
                        </Anchor>
                      ) : null}
                    </Stack>
                  </Table.Td>
                  <Table.Td>
                    <Stack gap={2}>
                      <Badge variant="light" color={freshness.tone}>
                        {freshness.label}
                      </Badge>
                      <Text size="xs" c="dimmed">
                        {freshness.detail}
                      </Text>
                    </Stack>
                  </Table.Td>
                  <Table.Td>{row.classification || "—"}</Table.Td>
                  <Table.Td>{row.reboot_required ? "Yes" : "No"}</Table.Td>
                </Table.Tr>
                )})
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
