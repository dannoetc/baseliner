import { apiFetch } from "./api";

export type AdminScope = "tenant_admin" | "superadmin" | string;

export interface AdminWhoAmI {
  user_id: string;
  email: string;
  tenant_id: string;
  scope: AdminScope;
  created_at?: string | null;
  revoked_at?: string | null;
  note?: string | null;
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
  scopes: string[];
  created_at: string;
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
}

export interface PruneResponse {
  dry_run: boolean;
  keep_days: number;
  keep_runs_per_device: number;
  deleted_device_runs: number;
  deleted_policies: number;
  deleted_policy_runs: number;
}

export interface AuditEvent {
  id: string;
  created_at: string;
  actor: string;
  action: string;
  subject?: string | null;
  context?: Record<string, any> | null;
}

export interface AuditListResponse {
  items: AuditEvent[];
  next_cursor?: string | null;
}

function withTenant(init: RequestInit | undefined, tenantId?: string): RequestInit | undefined {
  if (!tenantId) return init;
  const headers = new Headers((init?.headers as HeadersInit) ?? {});
  headers.set("X-Tenant-ID", tenantId);
  return { ...(init ?? {}), headers };
}

export async function adminWhoami(): Promise<AdminWhoAmI> {
  return apiFetch(`/api/v1/admin/whoami`);
}

export async function listTenants(): Promise<TenantSummary[]> {
  const res = (await apiFetch(`/api/v1/admin/tenants`)) as TenantListResponse;
  return res.items ?? [];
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
  return res.items ?? [];
}

export async function issueAdminKey(
  tenantId: string,
  payload: { scope: "tenant_admin" | "superadmin"; note?: string }
): Promise<IssueAdminKeyResponse> {
  return apiFetch(`/api/v1/admin/tenants/${tenantId}/admin-keys`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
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
  payload: { ttl_seconds?: number; expires_in_seconds?: number; note?: string }
): Promise<CreateEnrollTokenResponse> {
  return apiFetch(`/api/v1/admin/enroll-tokens`, withTenant({
    method: "POST",
    body: JSON.stringify(payload),
  }, tenantId));
}

export async function revokeEnrollToken(tenantId: string, tokenId: string): Promise<void> {
  await apiFetch(`/api/v1/admin/enroll-tokens/${tokenId}/revoke`, withTenant({ method: "POST" }, tenantId));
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

export async function listAudit(tenantId: string, cursor?: string | null): Promise<AuditListResponse> {
  const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return apiFetch(`/api/v1/admin/audit${qs}`, withTenant(undefined, tenantId));
}
