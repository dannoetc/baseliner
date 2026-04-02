"""Admin-facing request/response schemas.

The server has a few schema modules (policy upserts, device/run list responses,
run details, etc.). Historically, route handlers and test harnesses imported
those models from ``baseliner_server.schemas.admin``.

To keep imports stable while we decide where each schema *should* live, this
module:
  - defines the core admin request/response models
  - re-exports list/run/policy models from their specialized modules

This lets callers do:

    from baseliner_server.schemas.admin import DevicesListResponse, RunOutFull

without having to know the internal module layout.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator

from baseliner_server.schemas.device_group_rules import Rule

# ---------------------------------------------------------------------------
# Core admin request/response models (defined here)
# ---------------------------------------------------------------------------


class CreateEnrollTokenRequest(BaseModel):
    kind: Literal["single", "bulk"] = "single"

    max_uses: int | None = None
    allowed_prefix: str | None = None
    allowed_tags: list[str] | None = None
    device_group_id: uuid.UUID | None = None

    # If provided, the token becomes invalid after this time.
    expires_at: datetime | None = None

    # Convenience: if expires_at is omitted, server can compute expires_at = now + ttl_seconds.
    ttl_seconds: int | None = None

    # Preferred TTL field; kept alongside ttl_seconds for backward compatibility.
    expires_in_seconds: int | None = Field(default=None, alias="expires_in_seconds")

    note: str | None = None

    @model_validator(mode="after")
    def _validate_usage_fields(self) -> "CreateEnrollTokenRequest":
        if self.kind == "bulk":
            if self.max_uses is None or self.max_uses < 1:
                raise ValueError("max_uses must be set for bulk enroll tokens")
        if self.max_uses is not None and self.max_uses < 1:
            raise ValueError("max_uses must be at least 1")
        return self


class CreateEnrollTokenResponse(BaseModel):
    token_id: str
    token: str
    enroll_token: str
    tenant_id: str
    created_at: datetime
    expires_at: datetime | None = None
    kind: str = "single"
    max_uses: int | None = None
    uses_count: int = 0
    allowed_prefix: str | None = None
    allowed_tags: list[str] | None = None
    device_group_id: str | None = None
    bulk_secret: str | None = Field(
        default=None, description="Returned only at creation/rotation; store securely."
    )
    bulk_token_instructions: str | None = None


class CreateAgentInstallerRequest(BaseModel):
    expires_at: datetime | None = None
    ttl_seconds: int | None = None
    expires_in_seconds: int | None = Field(default=None, alias="expires_in_seconds")

    poll_interval_seconds: int | None = None
    heartbeat_interval_seconds: int | None = None
    jitter_seconds: int | None = None

    device_key: str | None = None
    tags: list[str] | None = None
    enroll_token_kind: Literal["single", "bulk"] = "single"
    max_uses: int | None = None
    allowed_prefix: str | None = None
    allowed_tags: list[str] | None = None
    device_group_id: uuid.UUID | None = None


class CreateAgentInstallerResponse(BaseModel):
    token_id: str
    tenant_id: str
    created_at: datetime
    expires_at: datetime | None = None
    installer_name: str


class EnrollTokenSummary(BaseModel):
    id: str
    tenant_id: str
    created_at: datetime
    expires_at: datetime | None = None
    used_at: datetime | None = None
    revoked_at: datetime | None = None
    used_by_device_id: str | None = None
    note: str | None = None
    status: str
    kind: str = "single"
    max_uses: int | None = None
    uses_count: int = 0
    allowed_prefix: str | None = None
    allowed_tags: list[str] | None = None
    device_group_id: str | None = None


class EnrollTokensListResponse(BaseModel):
    items: list[EnrollTokenSummary]
    total: int
    limit: int
    offset: int


class RevokeEnrollTokenRequest(BaseModel):
    reason: str | None = None


class RevokeEnrollTokenResponse(BaseModel):
    token_id: str
    revoked_at: datetime
    expires_at: datetime | None = None
    note: str | None = None


class RotateEnrollTokenSecretResponse(BaseModel):
    token_id: str
    rotated_at: datetime
    bulk_secret: str = Field(description="Returned only at rotation; store securely.")
    bulk_token_instructions: str


class ScheduleTokenRotationResponse(BaseModel):
    device_id: str
    tenant_id: str
    token: str = Field(description="Returned only once; store securely.")
    command_id: str
    expires_at: datetime


class AssignPolicyRequest(BaseModel):
    device_id: str
    policy_name: str
    mode: str = "enforce"
    priority: int = 100


class AssignPolicyResponse(BaseModel):
    # Current API uses a simple ok flag; richer responses can be added later.
    ok: bool


class PolicyAssignmentOut(BaseModel):
    policy_id: str
    policy_name: str
    priority: int
    mode: str
    is_active: bool


class DeviceAssignmentsResponse(BaseModel):
    device_id: str
    assignments: list[PolicyAssignmentOut]


class ClearAssignmentsResponse(BaseModel):
    device_id: str
    removed: int


class RemoveAssignmentResponse(BaseModel):
    device_id: str
    policy_id: str
    removed: int


class GroupPolicyAssignmentOut(BaseModel):
    id: str
    tenant_id: str
    group_id: str
    policy_id: str
    policy_name: str
    priority: int
    mode: str
    active: bool
    created_at: datetime
    updated_at: datetime


class UpsertGroupPolicyAssignmentRequest(BaseModel):
    priority: int
    mode: str
    active: bool | None = None


class DeviceGroupCreateRequest(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    membership_mode: Literal["static", "dynamic"] = "static"
    expression_ast: Rule | None = None
    owner: Annotated[str | None, Field(max_length=2000)] = None
    priority: int = 100
    active: bool = True

    @model_validator(mode="after")
    def validate_expression(self) -> "DeviceGroupCreateRequest":
        if self.membership_mode == "dynamic" and self.expression_ast is None:
            raise ValueError("expression_ast is required for dynamic device groups")
        return self


class DeviceGroupUpdateRequest(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    membership_mode: Literal["static", "dynamic"] | None = None
    expression_ast: Rule | None = None
    owner: Annotated[str | None, Field(max_length=2000)] = None
    priority: int | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def validate_expression(self) -> "DeviceGroupUpdateRequest":
        if self.membership_mode == "dynamic" and self.expression_ast is None:
            raise ValueError("expression_ast is required for dynamic device groups")
        return self


class DeviceGroupOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str | None = None
    membership_mode: Literal["static", "dynamic"]
    expression_ast: dict[str, Any] | None = None
    expression_version: int
    last_evaluated_at: datetime | None = None
    owner: str | None = None
    priority: int
    integration_managed: bool = False
    integration_provider: str | None = None
    integration_external_id: str | None = None
    integration_last_synced_at: datetime | None = None
    integration_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class DeviceGroupListResponse(BaseModel):
    items: list[DeviceGroupOut]


class DeviceGroupAddMembers(BaseModel):
    device_ids: list[uuid.UUID]


class DeviceGroupMembershipOut(BaseModel):
    group_id: uuid.UUID
    device_id: uuid.UUID
    device_key: str | None = None
    created_at: datetime
    matched: bool = True
    matched_at: datetime | None = None
    reason: dict[str, Any] | None = None
    group_expression_version: int | None = None


class DeviceGroupPreviewRequest(BaseModel):
    expression_ast: Rule
    limit: int = 10


class DeviceGroupPreviewResponse(BaseModel):
    count: int
    device_ids: list[str]


class DeviceGroupRecomputeStatusOut(BaseModel):
    total_dynamic: int
    stale_dynamic: int
    oldest_last_evaluated_at: datetime | None = None
    recompute_interval_seconds: int


class DeviceGroupDeviceEventRequest(BaseModel):
    changed_fields: list[str] = Field(default_factory=list)


class PolicyTargetsResponse(BaseModel):
    policy_id: str
    device_ids: list[str]
    group_ids: list[str]


class PolicyGroupTargetsRequest(BaseModel):
    group_ids: list[uuid.UUID]


class PolicyAssignTargetRequest(BaseModel):
    tenant_id: uuid.UUID
    policy_name: Annotated[str, Field(min_length=1, max_length=200)]

    # Exactly one of these must be provided.
    device_key: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    group_id: uuid.UUID | None = None

    priority: int = 50
    active: bool = True
    mode: str = "enforce"

    @model_validator(mode="after")
    def _validate_oneof(self) -> "PolicyAssignTargetRequest":
        if bool(self.device_key) == bool(self.group_id):
            raise ValueError("Exactly one of device_key or group_id is required")
        return self


class PolicyAssignTargetResponse(BaseModel):
    ok: bool


class DeleteDeviceResponse(BaseModel):
    device_id: str
    status: str
    deleted_at: datetime | None = None
    deleted_reason: str | None = None
    token_revoked_at: datetime | None = None
    assignments_removed: int = 0


class RestoreDeviceResponse(BaseModel):
    device_id: str
    status: str
    restored_at: datetime
    device_token: str


class DeviceLifecycleRequest(BaseModel):
    reason: str | None = None
    metadata: dict[str, Any] | None = None


# Backwards-compatible alias used by older admin endpoints.
DeleteDeviceRequest = DeviceLifecycleRequest


class DeactivateDeviceResponse(BaseModel):
    device_id: str
    tenant_id: str
    status: str
    deactivated_at: datetime
    token_revoked_at: datetime | None = None
    revoked_tokens: bool = False


class ReactivateDeviceResponse(BaseModel):
    device_id: str
    tenant_id: str
    status: str
    reactivated_at: datetime


class DeviceAuthTokenSummary(BaseModel):
    id: str
    token_hash_prefix: str | None = None
    created_at: datetime | None = None
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None
    replaced_by_id: str | None = None
    is_active: bool


class DeviceTokensListResponse(BaseModel):
    device_id: str
    items: list[DeviceAuthTokenSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class RevokeDeviceTokenResponse(BaseModel):
    device_id: str
    status: str
    token_revoked_at: datetime
    device_token: str


class RotateDeviceTokenResponse(BaseModel):
    device_id: str
    tenant_id: str
    token: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Policy upsert models (re-exported for backwards compatibility)
# ---------------------------------------------------------------------------

# Canonical definitions live in schemas/policy_admin.py.
# ---------------------------------------------------------------------------
# Device debug bundle (re-exported)
# ---------------------------------------------------------------------------
from .admin_debug import (  # noqa: E402
    DeviceDebugResponse,
    PolicyAssignmentDebugOut,
    RunDebugSummary,
)

# ---------------------------------------------------------------------------
# Device/run list response models (re-exported)
# ---------------------------------------------------------------------------
# Canonical definitions live in schemas/admin_list.py.
from .admin_list import (  # noqa: E402
    DeviceAdminOut,
    DevicesListResponse,
    RunsListResponse,
    RunSummary,
)
from .policy_admin import (  # noqa: E402
    PolicyUpsertRequest,
    PolicyUpsertResponse,
    UpsertPolicyRequest,
    UpsertPolicyResponse,
)

# ---------------------------------------------------------------------------
# Run detail models (re-exported)
# ---------------------------------------------------------------------------
# Canonical definitions live in schemas/run_detail.py.
from .run_detail import (  # noqa: E402
    LogEventDetail,
    RunDetailResponse,
    RunItemDetail,
    RunOutFull,
)

__all__ = [
    # enroll
    "CreateEnrollTokenRequest",
    "CreateEnrollTokenResponse",
    "RotateEnrollTokenSecretResponse",
    "ScheduleTokenRotationResponse",
    # assignments
    "AssignPolicyRequest",
    "AssignPolicyResponse",
    "PolicyAssignmentOut",
    "DeviceAssignmentsResponse",
    "ClearAssignmentsResponse",
    "RemoveAssignmentResponse",
    "GroupPolicyAssignmentOut",
    "UpsertGroupPolicyAssignmentRequest",
    "DeviceGroupCreateRequest",
    "DeviceGroupUpdateRequest",
    "DeviceGroupOut",
    "DeviceGroupListResponse",
    "DeviceGroupAddMembers",
    "DeviceGroupMembershipOut",
    "DeviceGroupPreviewRequest",
    "DeviceGroupPreviewResponse",
    "DeviceGroupRecomputeStatusOut",
    "DeviceGroupDeviceEventRequest",
    "PolicyTargetsResponse",
    "PolicyGroupTargetsRequest",
    "PolicyAssignTargetRequest",
    "PolicyAssignTargetResponse",
    "DeleteDeviceResponse",
    "RestoreDeviceResponse",
    "DeviceLifecycleRequest",
    "DeactivateDeviceResponse",
    "ReactivateDeviceResponse",
    "DeviceAuthTokenSummary",
    "DeviceTokensListResponse",
    "RevokeDeviceTokenResponse",
    "RotateDeviceTokenResponse",
    # policy upsert
    "UpsertPolicyRequest",
    "UpsertPolicyResponse",
    "PolicyUpsertRequest",
    "PolicyUpsertResponse",
    # lists
    "DeviceAdminOut",
    "DevicesListResponse",
    "RunSummary",
    "RunsListResponse",
    # run details
    "RunItemDetail",
    "LogEventDetail",
    "RunDetailResponse",
    "RunOutFull",
    # debug bundle
    "DeviceDebugResponse",
    "DeleteDeviceRequest",
    "PolicyAssignmentDebugOut",
    "RunDebugSummary",
]
