from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

IntegrationProvider = Literal[
    "microsoft365",
    "syncro",
    "defender",
    "halopsa",
    "openvas",
    "nodeware",
    "compliancescorecard",
]
IntegrationStatus = Literal["disconnected", "connected", "error", "pending"]
IntegrationSyncStatus = Literal["ok", "error", "pending"]
IntegrationSecretHealth = Literal[
    "ok",
    "legacy_fallback",
    "missing_secret",
    "missing_key",
    "undecryptable_secret",
    "auth_failed",
    "not_configured",
]


class IntegrationProviderField(BaseModel):
    key: str
    label: str
    required: bool = False
    secret: bool = False
    placeholder: str | None = None
    help_text: str | None = None


class IntegrationProviderSummary(BaseModel):
    provider: IntegrationProvider
    name: str
    category: str
    description: str
    auth_type: str
    fields: list[IntegrationProviderField] = Field(default_factory=list)


class IntegrationProvidersResponse(BaseModel):
    items: list[IntegrationProviderSummary] = Field(default_factory=list)


class TenantIntegrationConnectionSummary(BaseModel):
    id: str
    tenant_id: str
    provider: IntegrationProvider
    display_name: str | None = None
    enabled: bool
    status: IntegrationStatus
    config: dict = Field(default_factory=dict)
    has_secrets: bool = False
    secret_health: IntegrationSecretHealth = "not_configured"
    secret_health_message: str | None = None
    secret_key_source: str | None = None
    secret_key_version: str | None = None
    last_secret_saved_at: datetime | None = None
    last_secret_saved_by: str | None = None
    last_sync_at: datetime | None = None
    last_sync_status: IntegrationSyncStatus | None = None
    last_sync_message: str | None = None
    created_at: datetime
    updated_at: datetime
    updated_by: str | None = None


class TenantIntegrationConnectionsResponse(BaseModel):
    items: list[TenantIntegrationConnectionSummary] = Field(default_factory=list)


class UpsertTenantIntegrationConnectionRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=128)
    enabled: bool | None = None
    config: dict | None = None
    secrets: dict[str, str] | None = None


class UpsertTenantIntegrationConnectionResponse(BaseModel):
    connection: TenantIntegrationConnectionSummary


class TriggerTenantIntegrationSyncRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=256)


class TriggerTenantIntegrationSyncResponse(BaseModel):
    connection: TenantIntegrationConnectionSummary
    job_id: str | None = None


class RotateTenantIntegrationSecretsRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=256)


class RotateTenantIntegrationSecretsResponse(BaseModel):
    connection: TenantIntegrationConnectionSummary
    rotated_secret_count: int = 0


class ValidateTenantIntegrationConnectionResponse(BaseModel):
    provider: IntegrationProvider
    ok: bool
    message: str
    missing_fields: list[str] = Field(default_factory=list)
    secret_health: IntegrationSecretHealth = "not_configured"
    secret_health_message: str | None = None


class TenantIntegrationConnectionHealthResponse(BaseModel):
    provider: IntegrationProvider
    status: IntegrationStatus
    healthy: bool
    message: str
    checked_at: datetime
    secret_health: IntegrationSecretHealth = "not_configured"
    secret_health_message: str | None = None
    secret_key_source: str | None = None
    secret_key_version: str | None = None
    last_secret_saved_at: datetime | None = None
    last_secret_saved_by: str | None = None


class IntegrationSyncRunSummary(BaseModel):
    id: str
    tenant_id: str
    connection_id: str
    provider: IntegrationProvider
    sync_type: str
    trigger: str
    status: str
    attempt: int = 1
    reason: str | None = None
    stats: dict = Field(default_factory=dict)
    error_summary: str | None = None
    requested_by: str | None = None
    available_at: datetime
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None


class IntegrationSyncRunListResponse(BaseModel):
    items: list[IntegrationSyncRunSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class IntegrationAssetSummary(BaseModel):
    id: str
    tenant_id: str
    connection_id: str
    provider: IntegrationProvider
    asset_type: str
    external_id: str
    display_name: str | None = None
    status: str | None = None
    discovered_at: datetime
    last_seen_at: datetime


class IntegrationAssetListResponse(BaseModel):
    items: list[IntegrationAssetSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class IntegrationDirectoryGroupSummary(BaseModel):
    group_id: str
    provider: IntegrationProvider
    external_id: str
    name: str
    active: bool
    synced_member_count: int
    unmatched_member_count: int
    assigned_policies: int
    last_synced_at: datetime | None = None
    integration_metadata: dict = Field(default_factory=dict)


class IntegrationDirectoryGroupListResponse(BaseModel):
    items: list[IntegrationDirectoryGroupSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class IntegrationDirectoryGroupMemberSummary(BaseModel):
    matched: bool
    match_strategy: str | None = None
    member_external_id: str | None = None
    member_display_name: str | None = None
    device_id: str | None = None
    device_key: str | None = None
    hostname: str | None = None
    reason: dict = Field(default_factory=dict)


class IntegrationDirectoryGroupMembersResponse(BaseModel):
    group_id: str
    items: list[IntegrationDirectoryGroupMemberSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class IntegrationFindingSummary(BaseModel):
    id: str
    tenant_id: str
    connection_id: str
    provider: IntegrationProvider
    finding_key: str
    control_id: str | None = None
    title: str
    severity: str
    status: str
    asset_external_id: str | None = None
    evidence: dict = Field(default_factory=dict)
    first_seen_at: datetime
    last_seen_at: datetime


class IntegrationFindingListResponse(BaseModel):
    items: list[IntegrationFindingSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class IntegrationInsightAffectedAsset(BaseModel):
    device_id: str | None = None
    asset_external_id: str | None = None
    display_name: str | None = None


class IntegrationInsightSummary(BaseModel):
    id: str
    tenant_id: str
    connection_id: str
    provider: IntegrationProvider
    insight_key: str
    category: str
    title: str
    summary: str | None = None
    severity: str
    priority_score: int
    status: str
    affected_asset_count: int
    affected_finding_count: int
    affected_assets: list[IntegrationInsightAffectedAsset] = Field(default_factory=list)
    software_vendor: str | None = None
    software_name: str | None = None
    software_version: str | None = None
    recommended_version: str | None = None
    recommended_action_type: str | None = None
    recommended_action_payload: dict = Field(default_factory=dict)
    evidence: dict = Field(default_factory=dict)
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None = None


class IntegrationInsightListResponse(BaseModel):
    items: list[IntegrationInsightSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class IntegrationControlMappingSummary(BaseModel):
    provider: IntegrationProvider
    control_id: str
    title: str
    finding_count: int
    open_count: int
    sample_assets: list[str] = Field(default_factory=list)


class IntegrationControlMappingListResponse(BaseModel):
    items: list[IntegrationControlMappingSummary] = Field(default_factory=list)


class IntegrationWorkerStatusResponse(BaseModel):
    pending: int
    running: int
    stale_running: int
    oldest_pending_at: datetime | None = None
    last_completed_at: datetime | None = None
    schedule_enabled: bool
    schedule_interval_seconds: int
    retry_schedule_seconds: list[int] = Field(default_factory=list)
    max_attempts: int


class RemediateIntegrationFindingRequest(BaseModel):
    policy_id: str
    mode: Literal["enforce", "audit"] = "enforce"
    priority: int = Field(default=100, ge=0, le=1000)
    target_device_ids: list[str] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=256)


class RemediateIntegrationFindingResponse(BaseModel):
    finding_id: str
    policy_id: str
    mode: Literal["enforce", "audit"]
    priority: int
    targeted_device_count: int
    assigned_count: int
    updated_count: int
    skipped_unsupported_count: int
    skipped_not_found_count: int
    affected_device_ids: list[str] = Field(default_factory=list)
    skipped_unsupported_device_ids: list[str] = Field(default_factory=list)
    skipped_not_found_device_ids: list[str] = Field(default_factory=list)


class IntegrationRemediationPolicySummary(BaseModel):
    policy_id: str
    policy_name: str
    score: int
    rationale: str
    action_kind: Literal["assign_policy"] = "assign_policy"
    executable: bool = True
    execution_detail: str | None = None


class IntegrationRemediationPolicyListResponse(BaseModel):
    finding_id: str
    items: list[IntegrationRemediationPolicySummary] = Field(default_factory=list)


class IntegrationInsightRemediationPolicyListResponse(BaseModel):
    insight_id: str
    items: list[IntegrationRemediationPolicySummary] = Field(default_factory=list)


class RemediateIntegrationInsightRequest(BaseModel):
    policy_id: str
    mode: Literal["enforce", "audit"] = "enforce"
    priority: int = Field(default=100, ge=0, le=1000)
    target_device_ids: list[str] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=256)


class RemediateIntegrationInsightResponse(BaseModel):
    insight_id: str
    policy_id: str
    mode: Literal["enforce", "audit"]
    priority: int
    targeted_device_count: int
    assigned_count: int
    updated_count: int
    skipped_unsupported_count: int
    skipped_not_found_count: int
    affected_device_ids: list[str] = Field(default_factory=list)
    skipped_unsupported_device_ids: list[str] = Field(default_factory=list)
    skipped_not_found_device_ids: list[str] = Field(default_factory=list)


class CreateIntegrationFindingTicketRequest(BaseModel):
    provider: IntegrationProvider = "halopsa"
    title: str | None = Field(default=None, max_length=256)
    description: str | None = Field(default=None, max_length=4096)
    severity: Literal["low", "medium", "high", "critical"] = "medium"


class CreateIntegrationFindingTicketResponse(BaseModel):
    finding_id: str
    provider: IntegrationProvider
    ticket_id: str
    ticket_url: str | None = None
    status: str = "created"
