import { ApiError, apiFetch } from "./api";
import type { DeviceListResponse, PolicyListResponse } from "./adminTypes";

export type AdminScope = "tenant_admin" | "superadmin" | string;

export interface AdminWhoAmI {
  tenant_id: string;
  effective_tenant_id: string;
  requested_tenant_id?: string | null;
  tenant_mismatch?: boolean;
  admin_key?: {
    id: string;
    tenant_id: string;
    scope: AdminScope;
    created_at: string;
    revoked_at?: string | null;
    note?: string | null;
  } | null;
  oidc_admin?: {
    user_id: string;
    email?: string | null;
    display_name?: string | null;
  } | null;
}

export interface TenantSummary {
  id: string;
  name: string;
  created_at: string;
  is_active: boolean;
}

export interface TenantListResponse {
  items: TenantSummary[];
}

export interface CreateTenantResponse {
  id: string;
  name: string;
  created_at: string;
  is_active: boolean;
}

export interface TenantMemberSummary {
  membership_id: string;
  user_id: string;
  email: string;
  display_name?: string | null;
  role: string;
  created_at: string;
  issuer?: string | null;
  subject?: string | null;
}

export interface TenantMembersListResponse {
  items: TenantMemberSummary[];
}

export interface AdminKeySummary {
  id: string;
  note?: string | null;
  prefix: string;
  scope?: string | null;
  scopes?: string[];
  created_at: string;
  created_by?: string | null;
  revoked_at?: string | null;
  expires_at?: string | null;
  last_used_at?: string | null;
}

export interface AdminKeyListResponse {
  items: AdminKeySummary[];
}

export interface IssueAdminKeyResponse {
  key_id: string;
  tenant_id: string;
  note?: string | null;
  scope: string;
  key: string; // plaintext - show once
  admin_key?: string;
  token?: string;
  created_at: string;
  expires_at?: string | null;
}

export interface ServiceKeySummary {
  id: string;
  name?: string | null;
  note?: string | null;
  prefix: string;
  scopes: string[];
  created_at: string;
  created_by?: string | null;
  revoked_at?: string | null;
  expires_at?: string | null;
  last_used_at?: string | null;
}

export interface ServiceKeyListResponse {
  items: ServiceKeySummary[];
}

export interface CreateServiceKeyResponse {
  key_id: string;
  tenant_id: string;
  name?: string | null;
  key: string; // plaintext - show once
  scopes: string[];
  created_at: string;
  expires_at?: string | null;
}

export type EnrollTokenStatus = "active" | "expired" | "revoked" | string;

export interface EnrollTokenSummary {
  id: string;
  note?: string | null;
  created_at: string;
  expires_at?: string | null;
  revoked_at?: string | null;
  status: EnrollTokenStatus;
  kind?: "single" | "bulk" | string;
  max_uses?: number | null;
  uses_count?: number | null;
  allowed_prefix?: string | null;
  allowed_tags?: string[] | null;
  device_group_id?: string | null;
}

export interface EnrollTokenListResponse {
  items: EnrollTokenSummary[];
}

export interface CreateEnrollTokenResponse {
  token_id: string;
  tenant_id: string;
  note?: string | null;
  token: string; // plaintext - show once
  created_at: string;
  expires_at?: string | null;
  kind?: "single" | "bulk" | string;
  max_uses?: number | null;
  uses_count?: number | null;
  allowed_prefix?: string | null;
  allowed_tags?: string[] | null;
  device_group_id?: string | null;
  bulk_secret?: string | null;
  bulk_token_instructions?: string | null;
}

export interface PruneResponse {
  dry_run: boolean;
  keep_days: number;
  keep_runs_per_device: number;
  runs_targeted?: number;
  counts?: {
    runs: number;
    run_items: number;
    log_events: number;
  };
  notes?: Record<string, unknown>;
}

export interface AutomationWindowRecord {
  id: string;
  tenant_id: string;
  scope_type: "tenant" | "device" | "group" | string;
  scope_id?: string | null;
  mode: "audit_window" | string;
  starts_at: string;
  ends_at: string;
  reason?: string | null;
  is_active: boolean;
  created_by?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AutomationScheduleRecord {
  id: string;
  tenant_id: string;
  name: string;
  action_type:
    | "trigger_run"
    | "run_library_script"
    | "playbook_scan"
    | "update_scan"
    | "update_install"
    | string;
  scope_type: "tenant" | "device" | "group" | string;
  scope_id?: string | null;
  interval_seconds: number;
  timezone: string;
  jitter_seconds: number;
  enabled: boolean;
  payload_json: Record<string, unknown>;
  next_run_at?: string | null;
  last_run_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface UpdateApprovalRecord {
  id: string;
  tenant_id: string;
  scope_type: "tenant" | "device" | "group" | string;
  scope_id?: string | null;
  status: "approved" | "paused" | string;
  sources: Array<"winget" | "windows_update" | string>;
  windows_classifications: Array<"security" | "quality" | string>;
  reboot_policy: "defer" | "allow" | string;
  approval_required: boolean;
  reason?: string | null;
  created_by?: string | null;
  approved_at?: string | null;
  paused_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DeviceUpdateOfferRecord {
  id: string;
  tenant_id: string;
  device_id: string;
  device_hostname?: string | null;
  source: "winget" | "windows_update" | string;
  update_key: string;
  title: string;
  classification?: string | null;
  kb_ids: string[];
  current_version?: string | null;
  available_version?: string | null;
  reboot_required: boolean;
  status: string;
  raw: Record<string, unknown>;
  detected_at: string;
  last_seen_at: string;
  // Server-computed enrichment
  freshness_state?: "fresh" | "aging" | "stale" | null;
  freshness_age_hours?: number | null;
  ownership_state?: "windows_update" | "managed_by_policy" | "library_managed" | "ad_hoc" | null;
  ownership_library_item_id?: string | null;
  ownership_library_item_name?: string | null;
}

export interface UpdateCommandHistoryRecord {
  command_id: string;
  device_id: string;
  device_hostname?: string | null;
  action: "scan" | "install" | string;
  trigger: string;
  status: string;
  created_at: string;
  finished_at?: string | null;
  payload: Record<string, unknown>;
  output: Record<string, unknown>;
  error?: string | null;
}

export interface UpdatesSummary {
  total_available: number;
  winget_available: number;
  windows_update_available: number;
  reboot_required_devices: number;
  approved_scopes: number;
  paused_scopes: number;
  intune_open_insights: number;
  stale_offer_count: number;
  stale_device_count: number;
  aging_offer_count: number;
}

export interface TenantOidcSettings {
  tenant_id: string;
  enabled: boolean;
  issuer_url?: string | null;
  client_id?: string | null;
  scopes?: string | null;
  email_claim?: string | null;
  name_claim?: string | null;
  groups_claim?: string | null;
  allowed_domains?: string[];
  required_groups?: string[];
  role_mappings?: Record<string, string>;
  has_client_secret: boolean;
  created_at?: string | null;
  updated_at?: string | null;
  updated_by?: string | null;
}

export interface UpsertTenantOidcSettingsRequest {
  enabled?: boolean;
  issuer_url?: string | null;
  client_id?: string | null;
  client_secret?: string | null;
  scopes?: string | null;
  email_claim?: string | null;
  name_claim?: string | null;
  groups_claim?: string | null;
  allowed_domains?: string[] | null;
  required_groups?: string[] | null;
  role_mappings?: Record<string, string> | null;
}

export interface OidcDiscoveryResponse {
  authorization_endpoint: string;
  token_endpoint: string;
  jwks_uri: string;
  issuer: string;
  supported_scopes?: string[] | null;
}

export interface GlobalOidcSettings {
  enabled: boolean;
  required_for_admin: boolean;
  allow_admin_keys_with_oidc: boolean;
  allow_oidc_admin_key_fallback: boolean;
  issuer?: string | null;
  audience?: string | null;
  jwks_url?: string | null;
  discovery_url?: string | null;
  jwks_cache_seconds?: number | null;
  clock_skew_seconds?: number | null;
  superadmin_groups?: string | null;
  superadmin_claim?: string | null;
  updated_at?: string | null;
  updated_by?: string | null;
}

export interface UpsertGlobalOidcSettingsRequest {
  enabled?: boolean;
  required_for_admin?: boolean;
  allow_admin_keys_with_oidc?: boolean;
  allow_oidc_admin_key_fallback?: boolean;
  issuer?: string | null;
  audience?: string | null;
  jwks_url?: string | null;
  discovery_url?: string | null;
  jwks_cache_seconds?: number | null;
  clock_skew_seconds?: number | null;
  superadmin_groups?: string | null;
  superadmin_claim?: string | null;
}

export interface AuditEvent {
  id: string;
  created_at: string;
  actor: string;
  action: string;
  subject?: string | null;
  context?: Record<string, any> | null;
}

type RawAuditEvent = {
  id: string;
  ts: string;
  actor_type?: string | null;
  actor_id?: string | null;
  action: string;
  target_type?: string | null;
  target_id?: string | null;
  request_method?: string | null;
  request_path?: string | null;
  correlation_id?: string | null;
  remote_addr?: string | null;
  data?: Record<string, any> | null;
};

export interface AuditListResponse {
  items: AuditEvent[];
  next_cursor?: string | null;
}

export interface DeviceCommandRecord {
  id: string;
  tenant_id: string;
  device_id: string;
  type: string;
  payload: Record<string, any>;
  status: string;
  created_at: string;
  expires_at?: string | null;
  leased_at?: string | null;
  lease_expires_at?: string | null;
  leased_by_device_id?: string | null;
  completed_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  last_progress_at?: string | null;
  last_progress_message?: string | null;
  progress_state?: string | null;
  output?: string | null;
  error?: string | null;
}

export type CommandRecord = DeviceCommandRecord;

export interface DeviceCommandListResponse {
  items: DeviceCommandRecord[];
  limit: number;
  offset: number;
  total: number;
}

export interface DeviceCommandEventRecord {
  id: string;
  tenant_id: string;
  command_id: string;
  device_id: string;
  sequence: number;
  phase: string;
  level: string;
  message: string;
  data: Record<string, any>;
  created_at: string;
}

export interface DeviceCommandEventListResponse {
  items: DeviceCommandEventRecord[];
  limit: number;
  total: number;
}

export interface AgentReleaseSummary {
  id: string;
  tenant_id: string;
  version: string;
  channel: string;
  artifact_storage_key: string;
  sha256: string;
  size_bytes: number;
  installer_kind: string;
  metadata: Record<string, any>;
  active: boolean;
  created_at: string;
  updated_at: string;
  created_by?: string | null;
}

export interface AgentReleaseRolloutSummary {
  id: string;
  tenant_id: string;
  release_id: string;
  status: string;
  strategy_json: Record<string, any>;
  summary_json: Record<string, any>;
  current_wave: number;
  next_wave_at?: string | null;
  pause_reason?: string | null;
  created_at: string;
  started_at?: string | null;
  ended_at?: string | null;
  created_by?: string | null;
}

export interface AgentReleaseRolloutTargetSummary {
  id: string;
  rollout_id: string;
  device_id: string;
  wave: number;
  status: string;
  command_id?: string | null;
  attempts: number;
  last_error?: string | null;
  updated_at: string;
  created_at: string;
}

export interface DeviceGroupSummary {
  id: string
  tenant_id: string
  name: string
  description?: string | null
  membership_mode: "static" | "dynamic" | string
  priority: number
  created_at: string
  updated_at: string
}

export interface IntegrationProviderField {
  key: string;
  label: string;
  required: boolean;
  secret?: boolean;
  placeholder?: string | null;
  help_text?: string | null;
}

export interface IntegrationProviderSummary {
  provider:
    | "microsoft365"
    | "syncro"
    | "defender"
    | "halopsa"
    | "openvas"
    | "nodeware"
    | "compliancescorecard"
    | string;
  name: string;
  category: string;
  description: string;
  auth_type: string;
  fields: IntegrationProviderField[];
}

export interface IntegrationConnectionSummary {
  id: string;
  tenant_id: string;
  provider:
    | "microsoft365"
    | "syncro"
    | "defender"
    | "halopsa"
    | "openvas"
    | "nodeware"
    | "compliancescorecard"
    | string;
  display_name?: string | null;
  enabled: boolean;
  status: "disconnected" | "connected" | "error" | "pending" | string;
  config: Record<string, unknown>;
  has_secrets: boolean;
  last_sync_at?: string | null;
  last_sync_status?: "ok" | "error" | "pending" | string | null;
  last_sync_message?: string | null;
  created_at: string;
  updated_at: string;
  updated_by?: string | null;
}

export interface IntegrationValidationResult {
  provider: string;
  ok: boolean;
  message: string;
  missing_fields: string[];
}

export interface IntegrationSyncRunSummary {
  id: string;
  tenant_id: string;
  connection_id: string;
  provider: string;
  sync_type: string;
  trigger: string;
  status: string;
  attempt: number;
  reason?: string | null;
  stats: Record<string, unknown>;
  error_summary?: string | null;
  requested_by?: string | null;
  available_at: string;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  lease_owner?: string | null;
  lease_expires_at?: string | null;
}

export interface IntegrationAssetSummary {
  id: string;
  tenant_id: string;
  connection_id: string;
  provider: string;
  asset_type: string;
  external_id: string;
  display_name?: string | null;
  status?: string | null;
  discovered_at: string;
  last_seen_at: string;
}

export interface IntegrationDirectoryGroupSummary {
  group_id: string;
  provider: string;
  external_id: string;
  name: string;
  active: boolean;
  synced_member_count: number;
  unmatched_member_count: number;
  assigned_policies: number;
  last_synced_at?: string | null;
  integration_metadata: Record<string, unknown>;
}

export interface IntegrationDirectoryGroupMemberSummary {
  matched: boolean;
  match_strategy?: string | null;
  member_external_id?: string | null;
  member_display_name?: string | null;
  device_id?: string | null;
  device_key?: string | null;
  hostname?: string | null;
  reason: Record<string, unknown>;
}

export interface IntegrationFindingSummary {
  id: string;
  tenant_id: string;
  connection_id: string;
  provider: string;
  finding_key: string;
  control_id?: string | null;
  title: string;
  severity: string;
  status: string;
  asset_external_id?: string | null;
  evidence: Record<string, unknown>;
  first_seen_at: string;
  last_seen_at: string;
}

export interface IntegrationInsightAffectedAsset {
  device_id?: string | null;
  asset_external_id?: string | null;
  display_name?: string | null;
}

export interface IntegrationInsightSummary {
  id: string;
  tenant_id: string;
  connection_id: string;
  provider: string;
  insight_key: string;
  category: string;
  title: string;
  summary?: string | null;
  severity: string;
  priority_score: number;
  status: string;
  affected_asset_count: number;
  affected_finding_count: number;
  affected_assets: IntegrationInsightAffectedAsset[];
  software_vendor?: string | null;
  software_name?: string | null;
  software_version?: string | null;
  recommended_version?: string | null;
  recommended_action_type?: string | null;
  recommended_action_payload: Record<string, unknown>;
  evidence: Record<string, unknown>;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at?: string | null;
}

export interface IntegrationRemediationPolicySummary {
  policy_id: string;
  policy_name: string;
  score: number;
  rationale: string;
  action_kind?: "assign_policy";
  executable?: boolean;
  execution_detail?: string | null;
}

export interface RemediateIntegrationFindingRequest {
  policy_id: string;
  mode?: "enforce" | "audit";
  priority?: number;
  target_device_ids?: string[];
  reason?: string | null;
}

export interface RemediateIntegrationFindingResponse {
  finding_id: string;
  policy_id: string;
  mode: "enforce" | "audit";
  priority: number;
  targeted_device_count: number;
  assigned_count: number;
  updated_count: number;
  skipped_unsupported_count: number;
  skipped_not_found_count: number;
  affected_device_ids: string[];
  skipped_unsupported_device_ids: string[];
  skipped_not_found_device_ids: string[];
}

export interface RemediateIntegrationInsightRequest {
  policy_id: string;
  mode?: "enforce" | "audit";
  priority?: number;
  target_device_ids?: string[];
  reason?: string | null;
}

export interface RemediateIntegrationInsightResponse {
  insight_id: string;
  policy_id: string;
  mode: "enforce" | "audit";
  priority: number;
  targeted_device_count: number;
  assigned_count: number;
  updated_count: number;
  skipped_unsupported_count: number;
  skipped_not_found_count: number;
  affected_device_ids: string[];
  skipped_unsupported_device_ids: string[];
  skipped_not_found_device_ids: string[];
}

export interface CreateIntegrationFindingTicketRequest {
  provider?: "halopsa" | string;
  title?: string | null;
  description?: string | null;
  severity?: "low" | "medium" | "high" | "critical";
}

export interface CreateIntegrationFindingTicketResponse {
  finding_id: string;
  provider: string;
  ticket_id: string;
  ticket_url?: string | null;
  status: string;
}

export interface IntegrationControlMappingSummary {
  provider: string;
  control_id: string;
  title: string;
  finding_count: number;
  open_count: number;
  sample_assets: string[];
}

export interface IntegrationHealthResult {
  provider: string;
  status: "disconnected" | "connected" | "error" | "pending" | string;
  healthy: boolean;
  message: string;
  checked_at: string;
}

export interface IntegrationWorkerStatusSummary {
  pending: number;
  running: number;
  stale_running: number;
  oldest_pending_at?: string | null;
  last_completed_at?: string | null;
  schedule_enabled: boolean;
  schedule_interval_seconds: number;
  retry_schedule_seconds: number[];
  max_attempts: number;
}

export interface OnboardingPlanSummary {
  id: string
  tenant_id: string
  name: string
  description?: string | null
  mode: "audit" | "enforce" | string
  rollout_strategy: "canary" | "staged" | "immediate" | string
  policy_ids: string[]
  target_group_ids: string[]
  canary_group_ids: string[]
  paused: boolean
  created_by?: string | null
  created_at: string
  updated_at: string
}

export interface OnboardingPlanListResponse {
  items: OnboardingPlanSummary[]
  total: number
  limit: number
  offset: number
}

export interface OnboardingPlanAssignmentResult {
  plan_id: string
  tenant_id: string
  assignment_mode: "audit" | "enforce" | string
  priority: number
  assigned: number
  updated: number
  skipped_existing: number
  targets: Record<string, string[]>
}

export interface PolicyAssignmentPlanMatch {
  id: string
  name: string
}

export interface PolicyAssignmentSummaryItem {
  assignment_id: string
  policy_id: string
  policy_name: string
  policy_active: boolean
  policy_is_baseline_pack: boolean
  target_type: "device" | "group"
  target_id: string
  target_name?: string | null
  mode: string
  priority: number
  active: boolean
  created_at: string
  updated_at: string
  matched_onboarding_plans: PolicyAssignmentPlanMatch[]
}

export interface PolicyAssignmentsSummaryResponse {
  items: PolicyAssignmentSummaryItem[]
  limit: number
  offset: number
  total: number
  total_assignments: number
  device_assignments: number
  group_assignments: number
  baseline_pack_assignments: number
}

function buildQueryString(params: Record<string, unknown> = {}): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    qs.set(key, String(value));
  }
  const query = qs.toString();
  return query ? `?${query}` : "";
}

function withTenant(init: RequestInit | undefined, tenantId?: string): RequestInit | undefined {
  if (!tenantId) return init;
  const headers = new Headers((init?.headers as HeadersInit) ?? {});
  headers.set("X-Tenant-ID", tenantId);
  return { ...(init ?? {}), headers };
}

export function formatAdminError(err: unknown): string {
  if (err && typeof err === "object" && "status" in err) {
    const apiErr = err as ApiError;
    const detail = apiErr.detail;
    if (detail === null || detail === undefined || detail === "") {
      return `HTTP ${apiErr.status}`;
    }
    if (typeof detail === "string") {
      return `HTTP ${apiErr.status}: ${detail}`;
    }
    try {
      return `HTTP ${apiErr.status}: ${JSON.stringify(detail)}`;
    } catch {
      return `HTTP ${apiErr.status}: ${String(detail)}`;
    }
  }
  if (err instanceof Error) return err.message;
  return "Unknown error";
}

export async function adminWhoami(): Promise<AdminWhoAmI> {
  return apiFetch(`/api/v1/admin/whoami`);
}

export async function listTenants(): Promise<TenantSummary[]> {
  const res = (await apiFetch(`/api/v1/admin/tenants`)) as TenantListResponse;
  return res.items ?? [];
}

export async function getTenantOidcSettings(tenantId: string): Promise<TenantOidcSettings> {
  return apiFetch(`/api/v1/admin/tenants/${tenantId}/oidc`);
}

export async function getGlobalOidcSettings(): Promise<GlobalOidcSettings> {
  return apiFetch(`/api/v1/admin/oidc`);
}

export async function upsertTenantOidcSettings(
  tenantId: string,
  body: UpsertTenantOidcSettingsRequest,
): Promise<TenantOidcSettings> {
  const res = (await apiFetch(`/api/v1/admin/tenants/${tenantId}/oidc`, {
    method: "PUT",
    body: JSON.stringify(body ?? {}),
  })) as { settings: TenantOidcSettings };
  return res.settings;
}

export async function upsertGlobalOidcSettings(
  body: UpsertGlobalOidcSettingsRequest,
): Promise<GlobalOidcSettings> {
  const res = (await apiFetch(`/api/v1/admin/oidc`, {
    method: "PUT",
    body: JSON.stringify(body ?? {}),
  })) as { settings: GlobalOidcSettings };
  return res.settings;
}

export async function testTenantOidcSettings(
  tenantId: string,
  body: Pick<UpsertTenantOidcSettingsRequest, "issuer_url">,
): Promise<OidcDiscoveryResponse> {
  return apiFetch(`/api/v1/admin/tenants/${tenantId}/oidc/test`, {
    method: "POST",
    body: JSON.stringify(body ?? {}),
  });
}

export async function testGlobalOidcSettings(
  body: Pick<UpsertGlobalOidcSettingsRequest, "issuer">,
): Promise<OidcDiscoveryResponse> {
  return apiFetch(`/api/v1/admin/oidc/test`, {
    method: "POST",
    body: JSON.stringify(body ?? {}),
  });
}

export async function createTenant(name: string): Promise<CreateTenantResponse> {
  return apiFetch(`/api/v1/admin/tenants`, {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export async function updateTenant(
  tenantId: string,
  patch: { name?: string; is_active?: boolean }
): Promise<TenantSummary> {
  return apiFetch(`/api/v1/admin/tenants/${tenantId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export async function listTenantMembers(tenantId: string): Promise<TenantMemberSummary[]> {
  const res = (await apiFetch(`/api/v1/admin/tenants/${tenantId}/members`)) as TenantMembersListResponse;
  return res.items ?? [];
}

export async function upsertTenantMember(
  tenantId: string,
  payload: { email: string; role: string }
): Promise<TenantMemberSummary> {
  return apiFetch(`/api/v1/admin/tenants/${tenantId}/members`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function removeTenantMember(tenantId: string, membershipId: string): Promise<void> {
  await apiFetch(`/api/v1/admin/tenants/${tenantId}/members/${membershipId}`, { method: "DELETE" });
}

export async function listAdminKeys(tenantId: string): Promise<AdminKeySummary[]> {
  const res = (await apiFetch(`/api/v1/admin/tenants/${tenantId}/admin-keys?limit=200&offset=0`)) as AdminKeyListResponse;
  return (res.items ?? []).map((item) => {
    const scopes = Array.isArray(item.scopes)
      ? item.scopes
      : item.scope
        ? [item.scope]
        : [];
    return { ...item, scopes };
  });
}

export async function issueAdminKey(
  tenantId: string,
  payload: { scope: "tenant_admin" | "superadmin"; note?: string }
): Promise<IssueAdminKeyResponse> {
  const res = (await apiFetch(`/api/v1/admin/tenants/${tenantId}/admin-keys`, {
    method: "POST",
    body: JSON.stringify(payload),
  })) as IssueAdminKeyResponse;
  return {
    ...res,
    key: res.key ?? res.admin_key ?? res.token ?? "",
  };
}

export async function revokeAdminKey(tenantId: string, keyId: string): Promise<void> {
  await apiFetch(`/api/v1/admin/tenants/${tenantId}/admin-keys/${keyId}/revoke`, { method: "POST" });
}

export async function listServiceKeys(tenantId: string): Promise<ServiceKeySummary[]> {
  const res = (await apiFetch(`/api/v1/admin/tenants/${tenantId}/service-keys?limit=200&offset=0`)) as ServiceKeyListResponse;
  return res.items ?? [];
}

export async function createServiceKey(
  tenantId: string,
  payload: { name: string; scopes: string[]; expires_at?: string | null; note?: string }
): Promise<CreateServiceKeyResponse> {
  return apiFetch(`/api/v1/admin/tenants/${tenantId}/service-keys`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function revokeServiceKey(tenantId: string, keyId: string): Promise<void> {
  await apiFetch(`/api/v1/admin/tenants/${tenantId}/service-keys/${keyId}/revoke`, { method: "POST" });
}

export async function listEnrollTokens(tenantId: string, status: "active" | "all" = "active"): Promise<EnrollTokenSummary[]> {
  const qs = status === "all" ? "" : `?status=${encodeURIComponent(status)}&limit=200&offset=0`;
  const res = (await apiFetch(`/api/v1/admin/enroll-tokens${qs}`, withTenant(undefined, tenantId))) as EnrollTokenListResponse;
  return res.items ?? [];
}

export async function createEnrollToken(
  tenantId: string,
  payload: {
    kind?: "single" | "bulk";
    max_uses?: number;
    allowed_prefix?: string | null;
    allowed_tags?: string[] | null;
    device_group_id?: string | null;
    ttl_seconds?: number;
    expires_in_seconds?: number;
    note?: string;
  }
): Promise<CreateEnrollTokenResponse> {
  return apiFetch(`/api/v1/admin/enroll-tokens`, withTenant({
    method: "POST",
    body: JSON.stringify(payload),
  }, tenantId));
}

export async function revokeEnrollToken(tenantId: string, tokenId: string): Promise<void> {
  await apiFetch(
    `/api/v1/admin/enroll-tokens/${tokenId}/revoke`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function pruneTenant(
  tenantId: string,
  payload: { keep_days: number; keep_runs_per_device: number; dry_run: boolean }
): Promise<PruneResponse> {
  return apiFetch(`/api/v1/admin/maintenance/prune`, withTenant({
    method: "POST",
    body: JSON.stringify(payload),
  }, tenantId));
}

export async function listAutomationWindows(tenantId: string): Promise<AutomationWindowRecord[]> {
  return apiFetch(`/api/v1/admin/automation/windows`, withTenant(undefined, tenantId))
}

export async function createAutomationWindow(
  tenantId: string,
  payload: {
    scope_type: "tenant" | "device" | "group"
    scope_id?: string | null
    mode?: "audit_window"
    starts_at: string
    ends_at: string
    reason?: string | null
    is_active?: boolean
  }
): Promise<AutomationWindowRecord> {
  return apiFetch(
    `/api/v1/admin/automation/windows`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  )
}

export async function listAutomationSchedules(tenantId: string): Promise<AutomationScheduleRecord[]> {
  return apiFetch(`/api/v1/admin/automation/schedules`, withTenant(undefined, tenantId))
}

export async function createAutomationSchedule(
  tenantId: string,
  payload: {
    name: string
    action_type: "trigger_run" | "run_library_script" | "playbook_scan" | "update_scan" | "update_install"
    scope_type?: "tenant" | "device" | "group"
    scope_id?: string | null
    interval_seconds?: number
    timezone?: string
    jitter_seconds?: number
    enabled?: boolean
    payload_json?: Record<string, unknown>
  }
): Promise<AutomationScheduleRecord> {
  return apiFetch(
    `/api/v1/admin/automation/schedules`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  )
}

export async function updateAutomationSchedule(
  tenantId: string,
  scheduleId: string,
  payload: {
    name?: string
    interval_seconds?: number
    jitter_seconds?: number
    enabled?: boolean
    payload_json?: Record<string, unknown>
  }
): Promise<AutomationScheduleRecord> {
  return apiFetch(
    `/api/v1/admin/automation/schedules/${scheduleId}`,
    withTenant(
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  )
}

export async function deleteAutomationSchedule(
  tenantId: string,
  scheduleId: string
): Promise<{ ok: boolean }> {
  return apiFetch(
    `/api/v1/admin/automation/schedules/${scheduleId}`,
    withTenant(
      {
        method: "DELETE",
      },
      tenantId
    )
  )
}

export async function getUpdatesSummary(tenantId: string): Promise<UpdatesSummary> {
  return apiFetch(`/api/v1/admin/updates/summary`, withTenant(undefined, tenantId))
}

export async function listUpdateApprovals(tenantId: string): Promise<UpdateApprovalRecord[]> {
  return apiFetch(`/api/v1/admin/updates/approvals`, withTenant(undefined, tenantId))
}

export async function putUpdateApproval(
  tenantId: string,
  payload: {
    scope_type?: "tenant" | "device" | "group"
    scope_id?: string | null
    status: "approved" | "paused"
    sources?: Array<"winget" | "windows_update">
    windows_classifications?: Array<"security" | "quality">
    reboot_policy?: "defer" | "allow"
    approval_required?: boolean
    reason?: string | null
  }
): Promise<UpdateApprovalRecord> {
  return apiFetch(
    `/api/v1/admin/updates/approvals`,
    withTenant(
      {
        method: "PUT",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  )
}

export async function listUpdateOffers(
  tenantId: string,
  params?: { device_id?: string | null; source?: string | null; limit?: number }
): Promise<DeviceUpdateOfferRecord[]> {
  return apiFetch(
    `/api/v1/admin/updates/offers${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  )
}

export async function listUpdateHistory(
  tenantId: string,
  params?: { limit?: number }
): Promise<UpdateCommandHistoryRecord[]> {
  return apiFetch(
    `/api/v1/admin/updates/history${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  )
}

export async function queueUpdateScan(
  tenantId: string,
  payload: {
    scope_type?: "tenant" | "device" | "group"
    scope_id?: string | null
    sources?: Array<"winget" | "windows_update">
    windows_classifications?: Array<"security" | "quality">
    reboot_policy?: "defer" | "allow"
    reason?: string | null
  }
): Promise<{ queued_count: number; device_ids: string[] }> {
  return apiFetch(
    `/api/v1/admin/updates/scan`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  )
}

export async function queueUpdateInstall(
  tenantId: string,
  payload: {
    scope_type?: "tenant" | "device" | "group"
    scope_id?: string | null
    sources?: Array<"winget" | "windows_update">
    windows_classifications?: Array<"security" | "quality">
    reboot_policy?: "defer" | "allow"
    reason?: string | null
  }
): Promise<{ queued_count: number; device_ids: string[] }> {
  return apiFetch(
    `/api/v1/admin/updates/install`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  )
}

export async function listAudit(tenantId: string, cursor?: string | null): Promise<AuditListResponse> {
  const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  const res = (await apiFetch(`/api/v1/admin/audit${qs}`, withTenant(undefined, tenantId))) as {
    items?: RawAuditEvent[];
    next_cursor?: string | null;
  };
  return {
    items: (res.items ?? []).map(normalizeAuditEvent),
    next_cursor: res.next_cursor ?? null,
  };
}

function normalizeAuditEvent(event: RawAuditEvent): AuditEvent {
  const actorParts = [event.actor_type, event.actor_id].filter(Boolean);
  return {
    id: event.id,
    created_at: event.ts,
    actor: actorParts.length > 0 ? actorParts.join(":") : "unknown",
    action: event.action,
    subject: event.target_id ?? null,
    context: {
      ...(event.data ?? {}),
      actor_type: event.actor_type ?? null,
      actor_id: event.actor_id ?? null,
      target_type: event.target_type ?? null,
      target_id: event.target_id ?? null,
      request_method: event.request_method ?? null,
      request_path: event.request_path ?? null,
      correlation_id: event.correlation_id ?? null,
      remote_addr: event.remote_addr ?? null,
    },
  };
}

const listAuditEvents = async (
  tenantId: string | null | undefined,
  params: {
    limit?: number;
    cursor?: string | null;
    action?: string | null;
    target_type?: string | null;
    target_id?: string | null;
    actor?: string | null;
    from?: string | null;
    to?: string | null;
    q?: string | null;
  } = {}
): Promise<AuditListResponse> => {
  const qs = buildQueryString({
    limit: params.limit,
    cursor: params.cursor,
    action: params.action,
    target_type: params.target_type,
    target_id: params.target_id,
    actor_id: params.actor,
    start_ts: params.from,
    end_ts: params.to,
    q: params.q,
  });
  const res = (await apiFetch(`/api/v1/admin/audit${qs}`, withTenant(undefined, tenantId ?? undefined))) as {
    items?: RawAuditEvent[];
    next_cursor?: string | null;
  };
  return {
    items: (res.items ?? []).map(normalizeAuditEvent),
    next_cursor: res.next_cursor ?? null,
  };
};

const listDevices = async (params: Record<string, unknown> = {}): Promise<DeviceListResponse> => {
  return apiFetch(`/api/v1/admin/devices${buildQueryString(params)}`);
};

const listPolicies = async (params: Record<string, unknown> = {}): Promise<PolicyListResponse> => {
  return apiFetch(`/api/v1/admin/policies${buildQueryString(params)}`);
};

const deactivateDevice = async (deviceId: string): Promise<void> => {
  await apiFetch(`/api/v1/admin/devices/${deviceId}/deactivate`, { method: "POST" });
};

export async function listDeviceCommands(
  tenantId: string,
  deviceId: string,
  params: { status?: string; limit?: number; offset?: number } = {}
): Promise<DeviceCommandListResponse> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!deviceId) throw new Error("deviceId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/devices/${deviceId}/commands${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listDeviceGroups(tenantId: string): Promise<DeviceGroupSummary[]> {
  const res = await apiFetch(
    `/api/v1/admin/tenants/${encodeURIComponent(tenantId)}/device-groups`,
    withTenant(undefined, tenantId)
  ) as { items?: DeviceGroupSummary[] }
  return res.items ?? []
}

export async function getDeviceCommand(
  tenantId: string,
  commandId: string
): Promise<DeviceCommandRecord> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!commandId) throw new Error("commandId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/device-commands/${commandId}`,
    withTenant(undefined, tenantId)
  );
}

export async function listDeviceCommandEvents(
  tenantId: string,
  commandId: string,
  params: { after_sequence?: number; limit?: number } = {}
): Promise<DeviceCommandEventListResponse> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!commandId) throw new Error("commandId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/device-commands/${commandId}/events${buildQueryString(
      params
    )}`,
    withTenant(undefined, tenantId)
  );
}

export async function enqueueDeviceCommand(
  tenantId: string,
  deviceId: string,
  payload: { type: string; payload?: Record<string, any>; ttl_seconds?: number; priority?: number }
): Promise<DeviceCommandRecord> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!deviceId) throw new Error("deviceId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/devices/${deviceId}/commands`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  );
}

export async function cancelDeviceCommand(
  tenantId: string,
  commandId: string
): Promise<DeviceCommandRecord> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!commandId) throw new Error("commandId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/device-commands/${commandId}/cancel`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function retryDeviceCommand(
  tenantId: string,
  commandId: string
): Promise<DeviceCommandRecord> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!commandId) throw new Error("commandId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/device-commands/${commandId}/retry`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function enqueueRunLibraryScript(
  tenantId: string,
  deviceIds: string[],
  scriptId: string,
  params?: Record<string, any>
): Promise<DeviceCommandRecord[]> {
  if (!tenantId) throw new Error("tenantId is required");
  if (!deviceIds.length) throw new Error("deviceIds required");
  if (!scriptId) throw new Error("scriptId is required");

  return Promise.all(
    deviceIds.map((deviceId) =>
      enqueueDeviceCommand(tenantId, deviceId, {
        type: "run_library_script",
        payload: {
          script_id: scriptId,
          params: params ?? {},
        },
      })
    )
  );
}

export async function listAgentReleases(
  tenantId: string,
  params: { limit?: number; offset?: number } = {}
): Promise<{ items: AgentReleaseSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/agent-releases${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function createAgentRelease(
  tenantId: string,
  payload: {
    version: string;
    channel?: string;
    artifact_storage_key: string;
    sha256: string;
    size_bytes?: number;
    installer_kind?: string;
    metadata?: Record<string, any>;
    active?: boolean;
  }
): Promise<{ release: AgentReleaseSummary }> {
  return apiFetch(
    `/api/v1/admin/agent-releases`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  );
}

export async function createAgentRollout(
  tenantId: string,
  payload: {
    release_id: string;
    device_ids?: string[];
    group_ids?: string[];
    max_parallel?: number;
    max_attempts?: number;
    wave_delay_seconds?: number;
  }
): Promise<{ rollout: AgentReleaseRolloutSummary }> {
  return apiFetch(
    `/api/v1/admin/agent-rollouts`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  );
}

export async function listAgentRollouts(
  tenantId: string,
  params: { limit?: number; offset?: number } = {}
): Promise<{ items: AgentReleaseRolloutSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/agent-rollouts${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function getAgentRollout(
  tenantId: string,
  rolloutId: string
): Promise<{ rollout: AgentReleaseRolloutSummary; targets: AgentReleaseRolloutTargetSummary[] }> {
  return apiFetch(
    `/api/v1/admin/agent-rollouts/${encodeURIComponent(rolloutId)}`,
    withTenant(undefined, tenantId)
  );
}

export async function pauseAgentRollout(
  tenantId: string,
  rolloutId: string
): Promise<{ rollout: AgentReleaseRolloutSummary; changed: boolean }> {
  return apiFetch(
    `/api/v1/admin/agent-rollouts/${encodeURIComponent(rolloutId)}/pause`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function resumeAgentRollout(
  tenantId: string,
  rolloutId: string
): Promise<{ rollout: AgentReleaseRolloutSummary; changed: boolean }> {
  return apiFetch(
    `/api/v1/admin/agent-rollouts/${encodeURIComponent(rolloutId)}/resume`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function cancelAgentRollout(
  tenantId: string,
  rolloutId: string
): Promise<{ rollout: AgentReleaseRolloutSummary; changed: boolean }> {
  return apiFetch(
    `/api/v1/admin/agent-rollouts/${encodeURIComponent(rolloutId)}/cancel`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function listIntegrationProviders(): Promise<IntegrationProviderSummary[]> {
  const res = (await apiFetch(`/api/v1/admin/integrations/providers`)) as {
    items?: IntegrationProviderSummary[];
  };
  return res.items ?? [];
}

export async function listOnboardingPlans(
  tenantId: string,
  params: { limit?: number; offset?: number } = {}
): Promise<OnboardingPlanListResponse> {
  return apiFetch(
    `/api/v1/admin/onboarding/plans${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  )
}

export async function createOnboardingPlan(
  tenantId: string,
  payload: {
    name: string
    description?: string | null
    mode?: "audit" | "enforce"
    rollout_strategy?: "canary" | "staged" | "immediate"
    policy_ids?: string[]
    target_group_ids?: string[]
    canary_group_ids?: string[]
  }
): Promise<OnboardingPlanSummary> {
  const res = await apiFetch(
    `/api/v1/admin/onboarding/plans`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  ) as { plan: OnboardingPlanSummary }
  return res.plan
}

export async function updateOnboardingPlan(
  tenantId: string,
  planId: string,
  payload: {
    name?: string
    description?: string | null
    mode?: "audit" | "enforce"
    rollout_strategy?: "canary" | "staged" | "immediate"
    policy_ids?: string[]
    target_group_ids?: string[]
    canary_group_ids?: string[]
    paused?: boolean
  }
): Promise<OnboardingPlanSummary> {
  const res = await apiFetch(
    `/api/v1/admin/onboarding/plans/${encodeURIComponent(planId)}`,
    withTenant(
      {
        method: "PATCH",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  ) as { plan: OnboardingPlanSummary }
  return res.plan
}

export async function applyOnboardingPlanAssignments(
  tenantId: string,
  planId: string,
  payload: { mode?: "audit" | "enforce"; priority?: number; reason?: string }
): Promise<OnboardingPlanAssignmentResult> {
  return apiFetch(
    `/api/v1/admin/onboarding/plans/${encodeURIComponent(planId)}/assignments`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  )
}

export async function listPolicyAssignmentsSummary(
  tenantId: string,
  params: {
    limit?: number
    offset?: number
    q?: string
    policy_id?: string
    target_type?: "all" | "device" | "group"
    include_inactive?: boolean
  } = {}
): Promise<PolicyAssignmentsSummaryResponse> {
  if (!tenantId) throw new Error("tenantId is required");
  return apiFetch(
    `/api/v1/admin/tenants/${tenantId}/policy-assignments/summary${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationConnections(
  tenantId: string
): Promise<IntegrationConnectionSummary[]> {
  const res = (await apiFetch(
    `/api/v1/admin/integrations/connections`,
    withTenant(undefined, tenantId)
  )) as {
    items?: IntegrationConnectionSummary[];
  };
  return res.items ?? [];
}

export async function upsertIntegrationConnection(
  tenantId: string,
  provider: string,
  payload: {
    display_name?: string | null;
    enabled?: boolean;
    config?: Record<string, unknown>;
    secrets?: Record<string, string>;
  }
): Promise<IntegrationConnectionSummary> {
  const res = (await apiFetch(
    `/api/v1/admin/integrations/connections/${encodeURIComponent(provider)}`,
    withTenant(
      {
        method: "PUT",
        body: JSON.stringify(payload ?? {}),
      },
      tenantId
    )
  )) as { connection: IntegrationConnectionSummary };
  return res.connection;
}

export async function validateIntegrationConnection(
  tenantId: string,
  provider: string
): Promise<IntegrationValidationResult> {
  return apiFetch(
    `/api/v1/admin/integrations/connections/${encodeURIComponent(provider)}/validate`,
    withTenant(undefined, tenantId)
  );
}

export async function syncIntegrationConnection(
  tenantId: string,
  provider: string,
  reason?: string
): Promise<{ connection: IntegrationConnectionSummary; job_id?: string | null }> {
  const res = (await apiFetch(
    `/api/v1/admin/integrations/connections/${encodeURIComponent(provider)}/sync`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify({ reason: reason ?? null }),
      },
      tenantId
    )
  )) as { connection: IntegrationConnectionSummary; job_id?: string | null };
  return res;
}

export async function getIntegrationHealth(
  tenantId: string,
  provider: string
): Promise<IntegrationHealthResult> {
  return apiFetch(
    `/api/v1/admin/integrations/connections/${encodeURIComponent(provider)}/health`,
    withTenant(undefined, tenantId)
  );
}

export async function testIntegrationConnection(
  tenantId: string,
  provider: string
): Promise<IntegrationValidationResult> {
  return apiFetch(
    `/api/v1/admin/integrations/connections/${encodeURIComponent(provider)}/test`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function listIntegrationSyncRuns(
  tenantId: string,
  params: { provider?: string; limit?: number; offset?: number } = {}
): Promise<{ items: IntegrationSyncRunSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/integrations/sync-runs${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationAssets(
  tenantId: string,
  params: { provider?: string; asset_type?: string; limit?: number; offset?: number } = {}
): Promise<{ items: IntegrationAssetSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/integrations/assets${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationFindings(
  tenantId: string,
  params: { provider?: string; status?: string; limit?: number; offset?: number } = {}
): Promise<{ items: IntegrationFindingSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/integrations/findings${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationInsights(
  tenantId: string,
  params: {
    provider?: string;
    status?: string;
    category?: string;
    limit?: number;
    offset?: number;
  } = {}
): Promise<{ items: IntegrationInsightSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/integrations/insights${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationDirectoryGroups(
  tenantId: string,
  params: {
    provider?: string;
    include_inactive?: boolean;
    limit?: number;
    offset?: number;
  } = {}
): Promise<{ items: IntegrationDirectoryGroupSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/integrations/groups${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationDirectoryGroupMemberships(
  tenantId: string,
  groupId: string,
  params: {
    include_unmatched?: boolean;
    limit?: number;
    offset?: number;
  } = {}
): Promise<{ group_id: string; items: IntegrationDirectoryGroupMemberSummary[]; total: number; limit: number; offset: number }> {
  return apiFetch(
    `/api/v1/admin/integrations/groups/${encodeURIComponent(groupId)}/memberships${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationMappings(
  tenantId: string,
  params: { provider?: string } = {}
): Promise<{ items: IntegrationControlMappingSummary[] }> {
  return apiFetch(
    `/api/v1/admin/integrations/mappings${buildQueryString(params)}`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationFindingRecommendedPolicies(
  tenantId: string,
  findingId: string
): Promise<{ finding_id: string; items: IntegrationRemediationPolicySummary[] }> {
  return apiFetch(
    `/api/v1/admin/integrations/findings/${encodeURIComponent(findingId)}/recommended-policies`,
    withTenant(undefined, tenantId)
  );
}

export async function listIntegrationInsightRecommendedPolicies(
  tenantId: string,
  insightId: string
): Promise<{ insight_id: string; items: IntegrationRemediationPolicySummary[] }> {
  return apiFetch(
    `/api/v1/admin/integrations/insights/${encodeURIComponent(insightId)}/recommended-policies`,
    withTenant(undefined, tenantId)
  );
}

export async function remediateIntegrationFinding(
  tenantId: string,
  findingId: string,
  payload: RemediateIntegrationFindingRequest
): Promise<RemediateIntegrationFindingResponse> {
  return apiFetch(
    `/api/v1/admin/integrations/findings/${encodeURIComponent(findingId)}/remediate`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  );
}

export async function acceptIntegrationInsight(
  tenantId: string,
  insightId: string
): Promise<IntegrationInsightSummary> {
  return apiFetch(
    `/api/v1/admin/integrations/insights/${encodeURIComponent(insightId)}/accept`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function dismissIntegrationInsight(
  tenantId: string,
  insightId: string
): Promise<IntegrationInsightSummary> {
  return apiFetch(
    `/api/v1/admin/integrations/insights/${encodeURIComponent(insightId)}/dismiss`,
    withTenant({ method: "POST", body: JSON.stringify({}) }, tenantId)
  );
}

export async function remediateIntegrationInsight(
  tenantId: string,
  insightId: string,
  payload: RemediateIntegrationInsightRequest
): Promise<RemediateIntegrationInsightResponse> {
  return apiFetch(
    `/api/v1/admin/integrations/insights/${encodeURIComponent(insightId)}/remediate`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  );
}

export async function createIntegrationFindingTicket(
  tenantId: string,
  findingId: string,
  payload: CreateIntegrationFindingTicketRequest
): Promise<CreateIntegrationFindingTicketResponse> {
  return apiFetch(
    `/api/v1/admin/integrations/findings/${encodeURIComponent(findingId)}/ticket`,
    withTenant(
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      tenantId
    )
  );
}

export async function getIntegrationWorkerStatus(
  tenantId: string
): Promise<IntegrationWorkerStatusSummary> {
  return apiFetch(
    `/api/v1/admin/integrations/worker/status`,
    withTenant(undefined, tenantId)
  );
}

export { listAuditEvents, listDevices, listPolicies, deactivateDevice };
