import hashlib
import hmac
import io
import json
import secrets
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path as FilePath
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import Text, and_, asc, case, cast, desc, func, nullslast, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session, selectinload
from starlette.requests import Request

from baseliner_server.api.deps import (
    _OIDC_JWKS_CACHE,
    _SERVICE_API_KEY_PREFIX,
    _enforce_tenant_active,
    _get_tenant,
    generate_service_api_key_token,
    get_admin_key,
    get_admin_tenant_context,
    get_db,
    get_principal,
    get_scoped_session,
    hash_admin_key,
    hash_service_api_key,
    hash_token,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.config import settings
from baseliner_server.core.crypto import encrypt_secret
from baseliner_server.core.oidc_secrets import encrypt_secret as encrypt_oidc_secret
from baseliner_server.core.policy_validation import (
    PolicyDocValidationError,
    validate_and_normalize_document,
)
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.rbac import assert_tenant_admin_or_owner
from baseliner_server.core.scopes import SERVICE_API_KEY_SCOPES, require_scope
from baseliner_server.core.tenancy import (
    DEFAULT_TENANT_ID,
    TenantContext,
    TenantScopedSession,
    get_tenant_context,
)
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    AssignmentMode,
    AuditLog,
    Device,
    DeviceAuthToken,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroup,
    DeviceGroupFieldIndex,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
    DeviceStatus,
    EnrollToken,
    LogEvent,
    LogLevel,
    MembershipRole,
    Policy,
    PolicyAssignment,
    Run,
    RunItem,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibrarySupportTier,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    ServiceApiKey,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareLibrarySupportTier,
    SoftwareLibraryVersion,
    SoftwareSourceType,
    SoftwareVersionStatus,
    Tenant,
    TenantMembership,
    TenantOIDCSettings,
    User,
    WebhookDelivery,
    WebhookDeliveryStatus,
    WebhookEndpoint,
)
from baseliner_server.dynamic_groups.evaluator import EvaluationError
from baseliner_server.dynamic_groups.services import (
    evaluate_device_event,
    explain_membership,
    preview_group,
    recompute_group,
    refresh_group_field_index,
)
from baseliner_server.schemas.admin import (
    AssignPolicyRequest,
    AssignPolicyResponse,
    ClearAssignmentsResponse,
    CreateAgentInstallerRequest,
    CreateEnrollTokenRequest,
    CreateEnrollTokenResponse,
    DeactivateDeviceResponse,
    DeleteDeviceResponse,
    DeviceAssignmentsResponse,
    DeviceAuthTokenSummary,
    DeviceDebugResponse,
    DeviceGroupAddMembers,
    DeviceGroupCreateRequest,
    DeviceGroupDeviceEventRequest,
    DeviceGroupListResponse,
    DeviceGroupMembershipOut,
    DeviceGroupOut,
    DeviceGroupPreviewRequest,
    DeviceGroupPreviewResponse,
    DeviceGroupUpdateRequest,
    DeviceLifecycleRequest,
    DeviceTokensListResponse,
    EnrollTokensListResponse,
    EnrollTokenSummary,
    GroupPolicyAssignmentOut,
    PolicyAssignmentDebugOut,
    PolicyAssignmentOut,
    PolicyAssignTargetRequest,
    PolicyAssignTargetResponse,
    ReactivateDeviceResponse,
    RemoveAssignmentResponse,
    RestoreDeviceResponse,
    RevokeDeviceTokenResponse,
    RevokeEnrollTokenRequest,
    RevokeEnrollTokenResponse,
    RotateDeviceTokenResponse,
    RotateEnrollTokenSecretResponse,
    RunDebugSummary,
    UpsertGroupPolicyAssignmentRequest,
)
from baseliner_server.schemas.admin_list import (
    DevicesListResponse,
    DeviceSummary,
    RunsListResponse,
    RunSummary,
)
from baseliner_server.schemas.audit import AuditEvent, AuditListResponse
from baseliner_server.schemas.device_commands import (
    DeviceCommandListResponse,
    DeviceCommandRecord,
    EnqueueDeviceCommandRequest,
)
from baseliner_server.schemas.device_runs import DeviceRunsResponse, RunRollup
from baseliner_server.schemas.evidence import EvidencePayload
from baseliner_server.schemas.logs import LogEventOut, LogsListResponse
from baseliner_server.schemas.maintenance import PruneCounts, PruneRequest, PruneResponse
from baseliner_server.schemas.membership_admin import (
    RemoveTenantMemberResponse,
    TenantMember,
    TenantMembershipResponse,
    TenantMembersListResponse,
    UpdateTenantMemberRoleRequest,
    UpsertTenantMemberRequest,
)
from baseliner_server.schemas.oidc_admin import (
    GlobalOIDCSettings,
    OIDCDiscoveryResponse,
    TenantOIDCSettingsResponse,
    UpsertGlobalOIDCSettingsRequest,
    UpsertGlobalOIDCSettingsResponse,
    UpsertTenantOIDCSettingsRequest,
    UpsertTenantOIDCSettingsResponse,
)
from baseliner_server.schemas.policy import EffectivePolicyResponse
from baseliner_server.schemas.policy_admin import (
    PoliciesListResponse,
    PolicyDetailResponse,
    PolicySummary,
    UpsertPolicyRequest,
    UpsertPolicyResponse,
)
from baseliner_server.schemas.run_detail import LogEventDetail, RunDetailResponse, RunItemDetail
from baseliner_server.schemas.script_library import (
    ScriptLibraryCloneRequest,
    ScriptLibraryItemDetail,
    ScriptLibraryItemResponse,
    ScriptLibraryItemsListResponse,
    ScriptLibraryItemSummary,
    ScriptLibrarySetLatestRequest,
    ScriptLibraryVersionResponse,
    ScriptLibraryVersionsListResponse,
    ScriptLibraryVersionSummary,
    ScriptVersionCreateRequest,
    ScriptVersionPublishResponse,
    ScriptWhereUsedPolicyRef,
    ScriptWhereUsedResponse,
    UpsertScriptLibraryItemRequest,
)
from baseliner_server.schemas.service_keys import (
    CreateServiceApiKeyRequest,
    CreateServiceApiKeyResponse,
    RotateServiceApiKeyResponse,
    ServiceApiKeyListResponse,
    ServiceApiKeySummary,
)
from baseliner_server.schemas.software_library import (
    SoftwareLibraryCloneRequest,
    SoftwareLibraryItemDetail,
    SoftwareLibraryItemResponse,
    SoftwareLibraryItemsListResponse,
    SoftwareLibraryItemSummary,
    SoftwareLibrarySetLatestRequest,
    SoftwareLibraryValidateResponse,
    SoftwareLibraryValidationResult,
    SoftwareLibraryVersionResponse,
    SoftwareLibraryVersionsListResponse,
    SoftwareLibraryVersionSummary,
    SoftwareVersionCreateRequest,
    SoftwareVersionPublishResponse,
    SoftwareWhereUsedPolicyRef,
    SoftwareWhereUsedResponse,
    UpsertSoftwareLibraryItemRequest,
)
from baseliner_server.schemas.tenancy_admin import (
    AdminKeyResponse,
    AdminKeysListResponse,
    AdminKeySummary,
    CreateTenantRequest,
    CreateTenantResponse,
    IssueAdminKeyRequest,
    IssueAdminKeyResponse,
    TenantsListResponse,
    TenantSummary,
    UpdateTenantRequest,
    UpdateTenantResponse,
    WhoAmIResponse,
)
from baseliner_server.schemas.webhooks import (
    WebhookDeliveriesListResponse,
    WebhookDeliveryOut,
    WebhookEndpointCreate,
    WebhookEndpointCreateResponse,
    WebhookEndpointOut,
    WebhookEndpointsListResponse,
    WebhookEndpointUpdate,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.device_tokens import revoke_device_tokens, rotate_device_token
from baseliner_server.services.evidence import build_evidence_payload, render_evidence_text
from baseliner_server.services.identity import (
    MultipleUsersFound,
    find_user_by_email,
    find_user_by_identity,
)
from baseliner_server.services.oidc_discovery import OIDCDiscoveryError, discover_oidc
from baseliner_server.services.policy_compiler import compile_effective_policy
from baseliner_server.services.script_library import (
    latest_published_version_for_item,
    resolve_visible_script_library_item,
    resolved_script_content,
    script_sha256,
    validate_policy_script_library_refs,
)
from baseliner_server.services.software_library_resolution import (
    definition_sha256,
    item_to_definition,
    latest_published_version_for_software,
)
from baseliner_server.services.webhooks import (
    create_webhook_endpoint,
    update_webhook_endpoint,
)


class DeviceSummaryWithGroup(DeviceSummary):
    """DeviceSummary plus device group info for the Devices list page."""

    device_group_name: str | None = None
    device_group_names: list[str] = Field(default_factory=list)


class DevicesListResponseWithGroup(DevicesListResponse):
    items: list[DeviceSummaryWithGroup]


router = APIRouter(tags=["admin"])


def _compute_enroll_token_expires_at(
    payload: CreateEnrollTokenRequest | CreateAgentInstallerRequest,
) -> datetime | None:
    # expires_at wins if explicitly provided.
    if payload.expires_at is not None:
        return payload.expires_at
    ttl_val = (
        payload.expires_in_seconds
        if payload.expires_in_seconds is not None
        else payload.ttl_seconds
    )
    # Default TTL if nothing provided.
    if ttl_val is None:
        ttl_val = 86400
    try:
        ttl = int(ttl_val)
    except Exception:
        return None
    if ttl <= 0:
        return None
    return utcnow() + timedelta(seconds=ttl)


def _load_installer_script() -> str:
    repo_root = FilePath(__file__).resolve().parents[5]
    installer_path = repo_root / "agent" / "packaging" / "Install-BaselinerAgent.ps1"
    if installer_path.is_file():
        return installer_path.read_text(encoding="utf-8")
    return (
        "# Placeholder installer script. Original file not found.\n"
        'Write-Host "Install-BaselinerAgent.ps1 not bundled in this environment."\n'
    )


def _render_install_wrapper() -> str:
    return (
        '$ErrorActionPreference = "Stop"\n'
        "$PSScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path\n"
        '$Installer = Join-Path $PSScriptRoot "Install-BaselinerAgent.ps1"\n'
        '$Config = Join-Path $PSScriptRoot "agent.toml"\n'
        "$ServerUrl = (Get-Content $Config | Select-String -Pattern '^server_url').Line.Split('\"')[1]\n"
        "$EnrollToken = (Get-Content $Config | Select-String -Pattern '^enroll_token').Line.Split('\"')[1]\n"
        "& $Installer -ServerUrl $ServerUrl -EnrollToken $EnrollToken\n"
    )


def _render_agent_toml(
    payload: CreateAgentInstallerRequest,
    *,
    server_url: str,
    tenant_id: uuid.UUID,
    enroll_token: str,
) -> str:
    lines = [
        f'server_url = "{server_url}"',
        f'tenant_id = "{tenant_id}"',
        f'enroll_token = "{enroll_token}"',
    ]
    if payload.poll_interval_seconds is not None:
        lines.append(f"poll_interval_seconds = {int(payload.poll_interval_seconds)}")
    if payload.heartbeat_interval_seconds is not None:
        lines.append(f"heartbeat_interval_seconds = {int(payload.heartbeat_interval_seconds)}")
    if payload.jitter_seconds is not None:
        lines.append(f"jitter_seconds = {int(payload.jitter_seconds)}")
    if payload.device_key:
        lines.append(f'device_key = "{payload.device_key}"')
    if payload.tags:
        tag_list = ", ".join(f'"{t}"' for t in payload.tags)
        lines.append(f"tags = [{tag_list}]")
    return "\n".join(lines) + "\n"


def _status(v: Any) -> Optional[str]:
    if v is None:
        return None
    return v.value if hasattr(v, "value") else str(v)


def _ordered_device_assignments(
    db: TenantScopedSession, *, tenant_id: uuid.UUID, device_id: uuid.UUID
) -> list[tuple[PolicyAssignment, Policy]]:
    group_rows = db.execute(
        select(DeviceGroupMembership.group_id)
        .join(DeviceGroup, DeviceGroup.id == DeviceGroupMembership.group_id)
        .where(
            DeviceGroupMembership.device_id == device_id,
            DeviceGroupMembership.tenant_id == tenant_id,
            DeviceGroupMembership.matched.is_(True),
            DeviceGroup.tenant_id == tenant_id,
            DeviceGroup.is_active.is_(True),
        )
    ).all()

    group_ids = [r[0] for r in group_rows if r[0] is not None]

    assignment_target_clause = (
        or_(PolicyAssignment.device_id == device_id, PolicyAssignment.group_id.in_(group_ids))
        if group_ids
        else PolicyAssignment.device_id == device_id
    )

    stmt = (
        select(PolicyAssignment, Policy)
        .join(Policy, Policy.id == PolicyAssignment.policy_id)
        .where(
            assignment_target_clause,
            PolicyAssignment.tenant_id == tenant_id,
            PolicyAssignment.active.is_(True),
            Policy.tenant_id == tenant_id,
            Policy.is_active.is_(True),
        )
        .order_by(
            PolicyAssignment.priority.desc(),
            case((PolicyAssignment.device_id.isnot(None), 0), else_=1).asc(),
            func.coalesce(PolicyAssignment.updated_at, PolicyAssignment.created_at).desc(),
            PolicyAssignment.id.desc(),
        )
    )

    return db.execute(stmt).all()


def _summary_int(summary: dict[str, Any], *keys: str) -> int | None:
    """Pull an int from a run.summary dict using the first matching key."""
    if not isinstance(summary, dict):
        return None

    for k in keys:
        if k not in summary:
            continue
        v = summary.get(k)
        if v is None:
            continue
        try:
            # handles int/float/"123"
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                return int(v)
            if isinstance(v, str) and v.strip():
                return int(float(v.strip()))
        except Exception:
            continue

    return None


def _admin_key_summary(row: AdminKey) -> AdminKeySummary:
    scope_val = getattr(row.scope, "value", str(row.scope))
    return AdminKeySummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        scope=str(scope_val),
        created_at=row.created_at,
        revoked_at=row.revoked_at,
        note=row.note,
    )


def _service_key_summary(row: ServiceApiKey) -> ServiceApiKeySummary:
    return ServiceApiKeySummary(
        id=row.id,
        name=row.name,
        prefix=row.prefix,
        scopes=list(row.scopes or []),
        created_at=row.created_at,
        revoked_at=row.revoked_at,
        expires_at=row.expires_at,
        last_used_at=row.last_used_at,
    )


def _audit_actor(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal,
) -> tuple[str, str]:
    if isinstance(principal, AdminPrincipal):
        if principal.admin_key:
            actor_id = principal.admin_key.key_hash
        else:
            # OIDC superadmin
            actor_id = str(principal.user_id)
        return "admin", str(actor_id)
    if isinstance(principal, ServiceKeyPrincipal):
        return "service_key", str(principal.key.id)
    return "user", str(principal.user_id)


def _actor_type(principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal) -> str:
    if isinstance(principal, AdminPrincipal):
        return "admin"
    if isinstance(principal, ServiceKeyPrincipal):
        return "service_key"
    return "user"


def _actor_id(principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal) -> str:
    if isinstance(principal, AdminPrincipal):
        if principal.admin_key:
            return str(principal.admin_key.id)
        else:
            # OIDC superadmin
            return str(principal.user_id)
    if isinstance(principal, ServiceKeyPrincipal):
        return str(principal.key.id)
    return str(principal.user_id)


def _membership_owner_count(
    db: Session, tenant_id: uuid.UUID, *, exclude_user_id: uuid.UUID | None = None
) -> int:
    stmt = (
        select(func.count())
        .select_from(TenantMembership)
        .where(
            TenantMembership.tenant_id == tenant_id, TenantMembership.role == MembershipRole.owner
        )
    )
    if exclude_user_id:
        stmt = stmt.where(TenantMembership.user_id != exclude_user_id)
    return int(db.scalar(stmt) or 0)


def _membership_summary(membership: TenantMembership) -> TenantMember:
    user = getattr(membership, "user", None)
    identities = getattr(user, "oidc_identities", None) or []
    identity = identities[0] if identities else None
    return TenantMember(
        user_id=str(membership.user_id),
        email=getattr(user, "email", None),
        display_name=getattr(user, "display_name", None),
        role=membership.role,
        created_at=membership.created_at,
        issuer=getattr(identity, "issuer", None),
        subject=getattr(identity, "subject", None),
    )


def _admin_scope_for_principal(
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal,
) -> str:
    if isinstance(principal, AdminPrincipal):
        if principal.admin_key:
            scope_val = principal.admin_key.scope
        else:
            # OIDC superadmin always has superadmin scope
            scope_val = AdminScope.superadmin
        scope = scope_val if isinstance(scope_val, AdminScope) else AdminScope(str(scope_val))
        return scope.value
    if isinstance(principal, ServiceKeyPrincipal):
        return "service_key"
    return "user"


def _get_tenant_or_404(
    db: Session,
    tenant_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal,
) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    assert_tenant_admin_or_owner(principal, tenant.id)
    _enforce_tenant_active(tenant, admin_scope=_admin_scope_for_principal(principal))
    return tenant


def _resolve_user_for_membership(
    db: Session, payload: UpsertTenantMemberRequest
) -> tuple[User, str]:
    if payload.user_id:
        try:
            user_id = uuid.UUID(str(payload.user_id))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid user_id: {e}") from e
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        return user, "user_id"

    if payload.email:
        try:
            user = find_user_by_email(db, payload.email)
        except MultipleUsersFound as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        return user, "email"

    if payload.issuer and payload.subject:
        user = find_user_by_identity(db, issuer=payload.issuer, subject=payload.subject)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        return user, "oidc"

    raise HTTPException(status_code=400, detail="Invalid request")


def _normalize_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    return [v.strip() for v in values if v and v.strip()]


def _oidc_settings_response(
    tenant_id: uuid.UUID, row: TenantOIDCSettings | None
) -> TenantOIDCSettingsResponse:
    if row is None:
        return TenantOIDCSettingsResponse(
            tenant_id=str(tenant_id),
            enabled=False,
            issuer_url=None,
            client_id=None,
            scopes=None,
            email_claim=None,
            name_claim=None,
            groups_claim=None,
            allowed_domains=[],
            required_groups=[],
            role_mappings={},
            has_client_secret=False,
            created_at=None,
            updated_at=None,
            updated_by=None,
        )

    return TenantOIDCSettingsResponse(
        tenant_id=str(row.tenant_id),
        enabled=bool(row.enabled),
        issuer_url=row.issuer_url,
        client_id=row.client_id,
        scopes=row.scopes,
        email_claim=row.email_claim,
        name_claim=row.name_claim,
        groups_claim=row.groups_claim,
        allowed_domains=list(row.allowed_domains or []),
        required_groups=list(row.required_groups or []),
        role_mappings=dict(row.role_mappings or {}),
        has_client_secret=bool(row.client_secret_enc),
        created_at=row.created_at,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


_GLOBAL_OIDC_META: dict[str, datetime | str | None] = {
    "updated_at": None,
    "updated_by": None,
}


def _normalize_opt_str(val: str | None) -> str | None:
    if val is None:
        return None
    v = val.strip()
    return v or None


def _current_global_oidc_settings() -> GlobalOIDCSettings:
    return GlobalOIDCSettings(
        enabled=bool(settings.oidc_enabled),
        required_for_admin=bool(settings.oidc_required_for_admin),
        allow_admin_keys_with_oidc=bool(settings.allow_admin_keys_with_oidc),
        allow_oidc_admin_key_fallback=bool(settings.allow_oidc_admin_key_fallback),
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
        jwks_url=settings.oidc_jwks_url,
        discovery_url=settings.oidc_discovery_url,
        jwks_cache_seconds=settings.oidc_jwks_cache_seconds,
        clock_skew_seconds=settings.oidc_clock_skew_seconds,
        superadmin_groups=settings.oidc_superadmin_groups,
        superadmin_claim=settings.oidc_superadmin_claim,
        updated_at=_GLOBAL_OIDC_META.get("updated_at"),  # type: ignore[arg-type]
        updated_by=_GLOBAL_OIDC_META.get("updated_by"),  # type: ignore[arg-type]
    )


def _merge_global_oidc_settings(
    payload: UpsertGlobalOIDCSettingsRequest,
) -> GlobalOIDCSettings:
    enabled = payload.enabled if payload.enabled is not None else settings.oidc_enabled
    required_for_admin = (
        payload.required_for_admin
        if payload.required_for_admin is not None
        else settings.oidc_required_for_admin
    )
    allow_admin_keys_with_oidc = (
        payload.allow_admin_keys_with_oidc
        if payload.allow_admin_keys_with_oidc is not None
        else settings.allow_admin_keys_with_oidc
    )
    allow_oidc_admin_key_fallback = (
        payload.allow_oidc_admin_key_fallback
        if payload.allow_oidc_admin_key_fallback is not None
        else settings.allow_oidc_admin_key_fallback
    )

    issuer = (
        _normalize_opt_str(payload.issuer) if payload.issuer is not None else settings.oidc_issuer
    )
    audience = (
        _normalize_opt_str(payload.audience)
        if payload.audience is not None
        else settings.oidc_audience
    )
    jwks_url = (
        _normalize_opt_str(payload.jwks_url)
        if payload.jwks_url is not None
        else settings.oidc_jwks_url
    )
    discovery_url = (
        _normalize_opt_str(payload.discovery_url)
        if payload.discovery_url is not None
        else settings.oidc_discovery_url
    )
    superadmin_groups = (
        _normalize_opt_str(payload.superadmin_groups)
        if payload.superadmin_groups is not None
        else settings.oidc_superadmin_groups
    )
    superadmin_claim = (
        _normalize_opt_str(payload.superadmin_claim)
        if payload.superadmin_claim is not None
        else settings.oidc_superadmin_claim
    )

    jwks_cache_seconds = (
        payload.jwks_cache_seconds
        if payload.jwks_cache_seconds is not None
        else settings.oidc_jwks_cache_seconds
    )
    clock_skew_seconds = (
        payload.clock_skew_seconds
        if payload.clock_skew_seconds is not None
        else settings.oidc_clock_skew_seconds
    )

    if required_for_admin and not enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OIDC must be enabled when required_for_admin is true",
        )

    if enabled:
        if not audience:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="audience is required when OIDC is enabled",
            )
        if not issuer and not discovery_url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="issuer or discovery_url is required when OIDC is enabled",
            )

    if jwks_cache_seconds is not None and jwks_cache_seconds < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="jwks_cache_seconds must be non-negative",
        )
    if clock_skew_seconds is not None and clock_skew_seconds < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="clock_skew_seconds must be non-negative",
        )

    return GlobalOIDCSettings(
        enabled=bool(enabled),
        required_for_admin=bool(required_for_admin),
        allow_admin_keys_with_oidc=bool(allow_admin_keys_with_oidc),
        allow_oidc_admin_key_fallback=bool(allow_oidc_admin_key_fallback),
        issuer=issuer,
        audience=audience,
        jwks_url=jwks_url,
        discovery_url=discovery_url,
        jwks_cache_seconds=jwks_cache_seconds,
        clock_skew_seconds=clock_skew_seconds,
        superadmin_groups=superadmin_groups,
        superadmin_claim=superadmin_claim,
        updated_at=_GLOBAL_OIDC_META.get("updated_at"),  # type: ignore[arg-type]
        updated_by=_GLOBAL_OIDC_META.get("updated_by"),  # type: ignore[arg-type]
    )


def _apply_global_oidc_settings(
    payload: UpsertGlobalOIDCSettingsRequest, *, updated_by: str | None
) -> GlobalOIDCSettings:
    cfg = _merge_global_oidc_settings(payload)

    settings.oidc_enabled = cfg.enabled
    settings.oidc_required_for_admin = cfg.required_for_admin
    settings.allow_admin_keys_with_oidc = cfg.allow_admin_keys_with_oidc
    settings.allow_oidc_admin_key_fallback = cfg.allow_oidc_admin_key_fallback
    settings.oidc_issuer = cfg.issuer
    settings.oidc_audience = cfg.audience
    settings.oidc_jwks_url = cfg.jwks_url
    settings.oidc_discovery_url = cfg.discovery_url
    if cfg.jwks_cache_seconds is not None:
        settings.oidc_jwks_cache_seconds = cfg.jwks_cache_seconds
        try:
            _OIDC_JWKS_CACHE.ttl_seconds = cfg.jwks_cache_seconds
            _OIDC_JWKS_CACHE.clear()
        except Exception:
            pass
    if cfg.clock_skew_seconds is not None:
        settings.oidc_clock_skew_seconds = cfg.clock_skew_seconds
    settings.oidc_superadmin_groups = cfg.superadmin_groups
    settings.oidc_superadmin_claim = cfg.superadmin_claim

    _GLOBAL_OIDC_META["updated_at"] = utcnow()
    _GLOBAL_OIDC_META["updated_by"] = updated_by

    return _current_global_oidc_settings()


# ---------------------------------------------------------------------------
# Global OIDC settings (superadmin-only)
# ---------------------------------------------------------------------------


@router.get(
    "/admin/oidc",
    response_model=GlobalOIDCSettings,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def get_global_oidc_settings_admin() -> GlobalOIDCSettings:
    return _current_global_oidc_settings()


@router.put(
    "/admin/oidc",
    response_model=UpsertGlobalOIDCSettingsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def upsert_global_oidc_settings_admin(
    payload: UpsertGlobalOIDCSettingsRequest,
    request: Request,
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> UpsertGlobalOIDCSettingsResponse:
    settings_out = _apply_global_oidc_settings(payload, updated_by=admin_actor)

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=None,
        actor_id=str(admin_actor),
        action="global_oidc.update",
        target_type="global_oidc",
        target_id="global",
        data={
            "enabled": settings_out.enabled,
            "issuer": settings_out.issuer,
            "audience": settings_out.audience,
            "required_for_admin": settings_out.required_for_admin,
        },
    )
    db.commit()

    return UpsertGlobalOIDCSettingsResponse(settings=settings_out)


@router.post(
    "/admin/oidc/test",
    response_model=OIDCDiscoveryResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def test_global_oidc_settings_admin(
    payload: UpsertGlobalOIDCSettingsRequest,
) -> OIDCDiscoveryResponse:
    issuer_url = (
        _normalize_opt_str(payload.issuer) or settings.oidc_issuer or settings.oidc_discovery_url
    )
    if not issuer_url:
        raise HTTPException(status_code=400, detail="issuer is required for discovery")

    try:
        metadata = discover_oidc(issuer_url)
    except OIDCDiscoveryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return OIDCDiscoveryResponse(
        authorization_endpoint=metadata.authorization_endpoint,
        token_endpoint=metadata.token_endpoint,
        jwks_uri=metadata.jwks_uri,
        issuer=metadata.issuer,
        supported_scopes=metadata.supported_scopes,
    )


# ---------------------------------------------------------------------------
# Tenant lifecycle (superadmin-only)
# ---------------------------------------------------------------------------


@router.post(
    "/admin/tenants",
    response_model=CreateTenantResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def create_tenant(
    request: Request,
    payload: CreateTenantRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db=Depends(get_db),
) -> CreateTenantResponse:
    """Create a tenant.

    MVP: name + active flag. Future: slugs, metadata, rotations, etc.
    """

    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Tenant name required")

    tenant = Tenant(
        id=uuid.uuid4(),
        name=name,
        created_at=utcnow(),
        is_active=bool(payload.is_active),
    )
    db.add(tenant)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="tenant.create",
        target_type="tenant",
        target_id=str(tenant.id),
        data={"name": tenant.name, "is_active": tenant.is_active},
    )
    db.commit()

    return CreateTenantResponse(
        tenant=TenantSummary(
            id=str(tenant.id),
            name=tenant.name,
            created_at=tenant.created_at,
            is_active=tenant.is_active,
        )
    )


@router.get(
    "/admin/tenants",
    response_model=TenantsListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def list_tenants(
    db=Depends(get_db),
) -> TenantsListResponse:
    rows = db.scalars(select(Tenant).order_by(Tenant.created_at.asc())).all()
    return TenantsListResponse(
        items=[
            TenantSummary(
                id=str(t.id),
                name=t.name,
                created_at=t.created_at,
                is_active=t.is_active,
            )
            for t in rows
        ]
    )


@router.patch(
    "/admin/tenants/{tenant_id}",
    response_model=UpdateTenantResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def update_tenant(
    tenant_id: uuid.UUID,
    payload: UpdateTenantRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_actor: uuid.UUID = Depends(require_admin_actor),
) -> UpdateTenantResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

    updates: dict[str, object] = {}
    if payload.name is not None and payload.name != tenant.name:
        updates["name"] = {"from": tenant.name, "to": payload.name}
        tenant.name = payload.name
    if payload.is_active is not None and payload.is_active != tenant.is_active:
        updates["is_active"] = {"from": tenant.is_active, "to": payload.is_active}
        tenant.is_active = payload.is_active

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=str(admin_actor),
        action="tenant.update",
        target_type="tenant",
        target_id=str(tenant.id),
        data={"updates": updates} if updates else {},
    )

    db.commit()

    return UpdateTenantResponse(
        tenant=TenantSummary(
            id=str(tenant.id),
            name=tenant.name,
            created_at=tenant.created_at,
            is_active=tenant.is_active,
        )
    )


@router.get(
    "/admin/tenants/{tenant_id}/oidc",
    response_model=TenantOIDCSettingsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def get_tenant_oidc_settings(
    tenant_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> TenantOIDCSettingsResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    row = db.get(TenantOIDCSettings, tenant_id)
    return _oidc_settings_response(tenant_id, row)


@router.put(
    "/admin/tenants/{tenant_id}/oidc",
    response_model=UpsertTenantOIDCSettingsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def upsert_tenant_oidc_settings(
    tenant_id: uuid.UUID,
    payload: UpsertTenantOIDCSettingsRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_actor: str = Depends(require_admin_actor),
) -> UpsertTenantOIDCSettingsResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    row = db.get(TenantOIDCSettings, tenant_id)
    creating = row is None
    if row is None:
        row = TenantOIDCSettings(tenant_id=tenant_id)

    if payload.enabled is not None:
        row.enabled = bool(payload.enabled)
    if payload.issuer_url is not None:
        row.issuer_url = payload.issuer_url.strip() or None
    if payload.client_id is not None:
        row.client_id = payload.client_id.strip() or None
    if payload.scopes is not None:
        row.scopes = payload.scopes.strip() or None
    if payload.email_claim is not None:
        row.email_claim = payload.email_claim.strip() or None
    if payload.name_claim is not None:
        row.name_claim = payload.name_claim.strip() or None
    if payload.groups_claim is not None:
        row.groups_claim = payload.groups_claim.strip() or None
    if payload.allowed_domains is not None:
        row.allowed_domains = _normalize_str_list(payload.allowed_domains)
    if payload.required_groups is not None:
        row.required_groups = _normalize_str_list(payload.required_groups)
    if payload.role_mappings is not None:
        row.role_mappings = {
            str(k).strip(): str(v).strip()
            for k, v in payload.role_mappings.items()
            if str(k).strip() and str(v).strip()
        }
    if payload.client_secret is not None and payload.client_secret.strip():
        row.client_secret_enc = encrypt_oidc_secret(payload.client_secret.strip())

    row.updated_by = str(admin_actor)
    db.add(row)
    if creating:
        db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_id,
        actor_id=str(admin_actor),
        action="tenant.oidc.update",
        target_type="tenant",
        target_id=str(tenant_id),
        data={"enabled": row.enabled, "issuer_url": row.issuer_url, "client_id": row.client_id},
    )

    db.commit()
    db.refresh(row)
    return UpsertTenantOIDCSettingsResponse(settings=_oidc_settings_response(tenant_id, row))


@router.post(
    "/admin/tenants/{tenant_id}/oidc/test",
    response_model=OIDCDiscoveryResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def test_tenant_oidc_settings(
    tenant_id: uuid.UUID,
    payload: UpsertTenantOIDCSettingsRequest,
    db: Session = Depends(get_db),
) -> OIDCDiscoveryResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    issuer_url = payload.issuer_url or ""
    if not issuer_url.strip():
        row = db.get(TenantOIDCSettings, tenant_id)
        issuer_url = row.issuer_url if row else ""
    if not issuer_url or not issuer_url.strip():
        raise HTTPException(status_code=400, detail="issuer_url is required for discovery")

    try:
        metadata = discover_oidc(issuer_url)
    except OIDCDiscoveryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return OIDCDiscoveryResponse(
        authorization_endpoint=metadata.authorization_endpoint,
        token_endpoint=metadata.token_endpoint,
        jwks_uri=metadata.jwks_uri,
        issuer=metadata.issuer,
        supported_scopes=metadata.supported_scopes,
    )


@router.post(
    "/admin/tenants/{tenant_id}/admin-keys",
    response_model=IssueAdminKeyResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def issue_admin_key(
    request: Request,
    payload: IssueAdminKeyRequest,
    tenant_id: uuid.UUID = Path(..., description="Tenant UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db=Depends(get_db),
) -> IssueAdminKeyResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    # Validate scope string -> enum
    raw_scope = (payload.scope or "tenant_admin").strip().lower()
    try:
        scope = AdminScope(raw_scope)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid scope")

    raw = secrets.token_urlsafe(32)
    key_row = AdminKey(
        tenant_id=tenant_id,
        key_hash=hash_admin_key(raw),
        scope=scope,
        created_at=utcnow(),
        note=(payload.note or None),
    )
    db.add(key_row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_id,
        actor_id=admin_actor,
        action="admin_key.issue",
        target_type="admin_key",
        target_id=str(key_row.id),
        data={"scope": scope.value, "note": payload.note},
    )
    db.commit()

    return IssueAdminKeyResponse(
        key_id=str(key_row.id),
        tenant_id=str(tenant_id),
        scope=scope.value,
        created_at=key_row.created_at,
        note=key_row.note,
        admin_key=raw,
        token=raw,
    )


@router.get(
    "/admin/tenants/{tenant_id}/admin-keys",
    response_model=AdminKeysListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def list_admin_keys(
    tenant_id: uuid.UUID = Path(..., description="Tenant UUID"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
) -> AdminKeysListResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    rows_stmt = (
        select(AdminKey)
        .where(AdminKey.tenant_id == tenant_id)
        .order_by(AdminKey.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = db.scalars(rows_stmt).all()
    total = int(
        db.scalar(select(func.count()).select_from(AdminKey).where(AdminKey.tenant_id == tenant_id))
        or 0
    )

    items: list[AdminKeySummary] = []
    for r in rows:
        scope_val = getattr(r.scope, "value", str(r.scope))
        items.append(
            AdminKeySummary(
                id=str(r.id),
                tenant_id=str(r.tenant_id),
                scope=str(scope_val),
                created_at=r.created_at,
                revoked_at=r.revoked_at,
                note=r.note,
            )
        )
    return AdminKeysListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/admin/admin-keys",
    response_model=AdminKeysListResponse,
    dependencies=[Depends(require_admin)],
)
def list_admin_keys_scoped(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AdminKeysListResponse:
    rows = db.scalars(
        select(AdminKey)
        .where(AdminKey.tenant_id == db.tenant.id)
        .order_by(desc(AdminKey.created_at))
        .limit(limit)
        .offset(offset)
    ).all()
    total = int(
        db.scalar(
            select(func.count()).select_from(AdminKey).where(AdminKey.tenant_id == db.tenant.id)
        )
        or 0
    )

    return AdminKeysListResponse(
        items=[_admin_key_summary(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.delete(
    "/admin/tenants/{tenant_id}/admin-keys/{key_id}",
    status_code=204,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def revoke_admin_key(
    request: Request,
    tenant_id: uuid.UUID = Path(..., description="Tenant UUID"),
    key_id: uuid.UUID = Path(..., description="Admin key UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db=Depends(get_db),
) -> None:
    row = db.scalar(select(AdminKey).where(AdminKey.id == key_id, AdminKey.tenant_id == tenant_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Admin key not found")

    if row.revoked_at is None:
        row.revoked_at = utcnow()
        db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_id,
        actor_id=admin_actor,
        action="admin_key.revoke",
        target_type="admin_key",
        target_id=str(key_id),
        data={},
    )
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Service API keys (local scoped)
# ---------------------------------------------------------------------------


@router.post(
    "/admin/tenants/{tenant_id}/service-keys",
    response_model=CreateServiceApiKeyResponse,
)
def create_service_api_key(
    request: Request,
    tenant_id: uuid.UUID,
    payload: CreateServiceApiKeyRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> CreateServiceApiKeyResponse:
    if isinstance(principal, ServiceKeyPrincipal):
        raise HTTPException(status_code=403, detail="Service keys cannot manage service keys")

    tenant = _get_tenant_or_404(db, tenant_id, principal)
    actor_type, actor_id = _audit_actor(principal)

    scopes = sorted(set(payload.scopes or []))
    if not scopes:
        raise HTTPException(status_code=400, detail="At least one scope required")
    invalid = [s for s in scopes if s not in SERVICE_API_KEY_SCOPES]
    if invalid:
        raise HTTPException(
            status_code=400,
            detail={"message": "Invalid scopes", "invalid_scopes": invalid},
        )

    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")

    attempts = 0
    token = ""
    prefix = ""
    row: ServiceApiKey | None = None
    while attempts < 3:
        token = f"sk_{secrets.token_urlsafe(32)}"
        prefix = token[len("sk_") : len("sk_") + 8]
        row = ServiceApiKey(
            tenant_id=tenant.id,
            name=name,
            prefix=prefix,
            token_hash=hash_service_api_key(token),
            scopes=scopes,
            expires_at=payload.expires_at,
            created_at=utcnow(),
            created_by_actor_type=actor_type,
            created_by_actor_id=actor_id,
        )
        db.add(row)
        try:
            db.flush()
            break
        except Exception:
            db.rollback()
            attempts += 1
            row = None

    if row is None:
        raise HTTPException(status_code=500, detail="Failed to allocate service key")

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="service_api_key.created",
        target_type="service_api_key",
        target_id=str(row.id),
        data={"name": name, "scopes": scopes, "prefix": prefix},
    )
    db.commit()

    return CreateServiceApiKeyResponse(
        id=row.id,
        name=row.name,
        scopes=scopes,
        created_at=row.created_at,
        expires_at=row.expires_at,
        token=token,
    )


@router.get(
    "/admin/tenants/{tenant_id}/service-keys",
    response_model=ServiceApiKeyListResponse,
)
def list_service_api_keys(
    tenant_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> ServiceApiKeyListResponse:
    if isinstance(principal, ServiceKeyPrincipal):
        raise HTTPException(status_code=403, detail="Service keys cannot manage service keys")

    tenant = _get_tenant_or_404(db, tenant_id, principal)
    rows = (
        db.query(ServiceApiKey)
        .where(ServiceApiKey.tenant_id == tenant.id)
        .order_by(desc(ServiceApiKey.created_at))
        .limit(limit)
        .offset(offset)
        .all()
    )
    total = int(
        db.scalar(
            select(func.count())
            .select_from(ServiceApiKey)
            .where(ServiceApiKey.tenant_id == tenant.id)
        )
        or 0
    )
    return ServiceApiKeyListResponse(
        items=[_service_key_summary(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.post(
    "/admin/tenants/{tenant_id}/service-keys/{key_id}/revoke",
    response_model=ServiceApiKeySummary,
)
def revoke_service_api_key(
    request: Request,
    tenant_id: uuid.UUID,
    key_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> ServiceApiKeySummary:
    if isinstance(principal, ServiceKeyPrincipal):
        raise HTTPException(status_code=403, detail="Service keys cannot manage service keys")

    tenant = _get_tenant_or_404(db, tenant_id, principal)
    actor_type, actor_id = _audit_actor(principal)

    key = db.get(ServiceApiKey, key_id)
    if key is None or key.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Service key not found")

    if key.revoked_at is None:
        key.revoked_at = utcnow()
        db.add(key)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="service_api_key.revoked",
        target_type="service_api_key",
        target_id=str(key.id),
        data={"name": key.name, "prefix": key.prefix},
    )
    db.commit()

    return _service_key_summary(key)


@router.post(
    "/admin/tenants/{tenant_id}/service-keys/{key_id}/rotate",
    response_model=RotateServiceApiKeyResponse,
)
def rotate_service_api_key(
    request: Request,
    tenant_id: uuid.UUID,
    key_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> RotateServiceApiKeyResponse:
    """Rotate a service key by revoking the old key and issuing a new token.

    The new token is returned exactly once. The old key is revoked immediately.
    """
    tenant = _get_tenant_or_404(db, tenant_id, principal)

    key = db.scalar(
        select(ServiceApiKey).where(
            ServiceApiKey.id == key_id, ServiceApiKey.tenant_id == tenant.id
        )
    )
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service key not found")
    if key.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Service key already revoked"
        )

    now = utcnow()
    key.revoked_at = now
    db.add(key)

    token = generate_service_api_key_token()
    prefix = token[len(_SERVICE_API_KEY_PREFIX) : len(_SERVICE_API_KEY_PREFIX) + 8]
    new_key = ServiceApiKey(
        tenant_id=tenant.id,
        name=key.name,
        prefix=prefix,
        token_hash=hash_service_api_key(token),
        scopes=list(key.scopes or []),
        expires_at=key.expires_at,
        created_by_actor_type=_actor_type(principal),
        created_by_actor_id=_actor_id(principal),
    )
    db.add(new_key)
    db.flush()

    emit_admin_audit(
        request=request,
        db=db,
        action="service_api_key.rotated",
        actor_type=_actor_type(principal),
        actor_id=_actor_id(principal),
        tenant_id=str(tenant.id),
        target_type="service_api_key",
        target_id=str(new_key.id),
        data={
            "replaced_key_id": str(key.id),
            "name": new_key.name,
            "scopes": list(new_key.scopes or []),
        },
    )
    db.commit()

    return RotateServiceApiKeyResponse(
        id=new_key.id,
        name=new_key.name,
        scopes=list(new_key.scopes or []),
        created_at=new_key.created_at,
        expires_at=new_key.expires_at,
        token=token,
        replaced_key_id=key.id,
    )


# ---------------------------------------------------------------------------
# Device groups (static groups + memberships)
# ---------------------------------------------------------------------------


def _get_device_group_or_404(
    db: Session,
    tenant: Tenant,
    group_id: uuid.UUID,
) -> DeviceGroup:
    group = db.get(DeviceGroup, group_id)
    if group is None or group.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device group not found")
    return group


def _get_policy_or_404(db: Session, tenant: Tenant, policy_id: uuid.UUID) -> Policy:
    policy = db.get(Policy, policy_id)
    if policy is None or policy.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    return policy


def _invalidate_device_policies(db: Session, device_ids: list[uuid.UUID]) -> None:
    """Mark devices' effective policies as invalidated (stale), so they recalculate on next fetch."""
    if not device_ids:
        return
    now = datetime.now(timezone.utc)
    db.execute(update(Device).where(Device.id.in_(device_ids)).values(policy_invalidated_at=now))
    db.commit()


def _device_group_memberships(
    db: Session, tenant: Tenant, group: DeviceGroup, include_unmatched: bool = False
) -> list[DeviceGroupMembership]:
    conditions = [
        DeviceGroupMembership.tenant_id == tenant.id,
        DeviceGroupMembership.group_id == group.id,
    ]
    if not include_unmatched:
        conditions.append(DeviceGroupMembership.matched.is_(True))
    return db.execute(select(DeviceGroupMembership).where(*conditions)).scalars().all()


def _device_group_membership_device_keys(
    db: Session,
    memberships: list[DeviceGroupMembership],
) -> dict[uuid.UUID, str]:
    if not memberships:
        return {}
    device_ids = [m.device_id for m in memberships]
    return {
        row[0]: row[1]
        for row in db.execute(
            select(Device.id, Device.device_key).where(
                Device.id.in_(device_ids),
                Device.tenant_id == memberships[0].tenant_id,
            )
        )
    }


def _list_device_group_memberships(
    db: Session, tenant: Tenant, group: DeviceGroup, include_unmatched: bool = False
) -> list[DeviceGroupMembershipOut]:
    memberships = _device_group_memberships(db, tenant, group, include_unmatched=include_unmatched)
    device_key_map = _device_group_membership_device_keys(db, memberships)
    return [
        DeviceGroupMembershipOut(
            group_id=m.group_id,
            device_id=m.device_id,
            device_key=device_key_map.get(m.device_id, ""),
            created_at=m.created_at,
            matched=m.matched,
            matched_at=m.matched_at,
            reason=m.reason,
            group_expression_version=m.group_expression_version,
        )
        for m in memberships
    ]


def _add_device_group_memberships(
    db: Session,
    tenant: Tenant,
    group: DeviceGroup,
    device_ids: list[uuid.UUID],
) -> list[DeviceGroupMembership]:
    if group.membership_mode == DeviceGroupMembershipMode.dynamic:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dynamic device groups cannot be manually managed",
        )
    # De-dupe while preserving input order (if present)
    seen: set[uuid.UUID] = set()
    unique_device_ids: list[uuid.UUID] = []
    for device_id in device_ids:
        if device_id in seen:
            continue
        unique_device_ids.append(device_id)
        seen.add(device_id)

    if not unique_device_ids:
        return []

    devices = (
        db.execute(
            select(Device).where(
                Device.id.in_(unique_device_ids),
                Device.tenant_id == tenant.id,
            )
        )
        .scalars()
        .all()
    )

    found_ids = {d.id for d in devices}
    if len(found_ids) != len(unique_device_ids):
        raise HTTPException(status_code=404, detail="Device not found")

    device_map = {d.id: d for d in devices}
    existing_memberships = {
        row.device_id
        for row in db.execute(
            select(DeviceGroupMembership).where(
                DeviceGroupMembership.tenant_id == tenant.id,
                DeviceGroupMembership.group_id == group.id,
                DeviceGroupMembership.device_id.in_(unique_device_ids),
            )
        ).scalars()
    }

    created: list[DeviceGroupMembership] = []
    for device_id in unique_device_ids:
        if device_id in existing_memberships:
            continue
        membership = DeviceGroupMembership(
            tenant_id=tenant.id,
            group_id=group.id,
            device_id=device_map[device_id].id,
            matched=True,
            matched_at=utcnow(),
            group_expression_version=group.expression_version,
        )
        db.add(membership)
        created.append(membership)

    db.commit()
    for membership in created:
        db.refresh(membership)

    # Invalidate effective policies for the newly added devices so they recalculate
    # and pick up any assignments targeting this group
    if created:
        device_ids_to_invalidate = [m.device_id for m in created]
        _invalidate_device_policies(db, device_ids_to_invalidate)

    return created


def _remove_device_group_membership(
    db: Session, tenant: Tenant, group: DeviceGroup, device_id: uuid.UUID
) -> None:
    if group.membership_mode == DeviceGroupMembershipMode.dynamic:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dynamic device groups cannot be manually managed",
        )
    membership = (
        db.execute(
            select(DeviceGroupMembership)
            .where(
                DeviceGroupMembership.tenant_id == tenant.id,
                DeviceGroupMembership.group_id == group.id,
                DeviceGroupMembership.device_id == device_id,
            )
            .limit(1)
        )
        .scalars()
        .first()
    )
    if membership is None:
        return None

    db.delete(membership)
    db.commit()
    return None


@router.get(
    "/admin/tenants/{tenant_id}/device-groups",
    response_model=DeviceGroupListResponse,
)
def list_device_groups(
    tenant_id: uuid.UUID,
    membership_mode: str | None = Query(None),
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupListResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)

    stmt = select(DeviceGroup).where(DeviceGroup.tenant_id == tenant.id)
    if membership_mode in {"static", "dynamic"}:
        stmt = stmt.where(DeviceGroup.membership_mode == DeviceGroupMembershipMode(membership_mode))
    groups = db.execute(stmt.order_by(DeviceGroup.name.asc())).scalars().all()
    return DeviceGroupListResponse.model_validate(
        {
            "items": [
                DeviceGroupOut.model_validate(g, from_attributes=True).model_dump(mode="json")
                for g in groups
            ]
        }
    )


@router.post(
    "/admin/tenants/{tenant_id}/device-groups",
    response_model=DeviceGroupOut,
    status_code=status.HTTP_200_OK,
)
def create_device_group(
    tenant_id: uuid.UUID,
    payload: DeviceGroupCreateRequest,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)

    group = DeviceGroup(
        tenant_id=tenant.id,
        name=payload.name,
        description=payload.description,
        membership_mode=DeviceGroupMembershipMode(payload.membership_mode),
        expression_ast=(
            payload.expression_ast.model_dump(mode="json")
            if payload.expression_ast is not None
            else None
        ),
        owner=payload.owner,
        priority=payload.priority,
        active=bool(payload.active),
    )
    db.add(group)
    db.flush()
    if group.membership_mode == DeviceGroupMembershipMode.dynamic and payload.expression_ast:
        refresh_group_field_index(db, group, payload.expression_ast)
    db.commit()
    db.refresh(group)
    return DeviceGroupOut.model_validate(group, from_attributes=True)


@router.get(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}",
    response_model=DeviceGroupOut,
)
def get_device_group(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    return DeviceGroupOut.model_validate(group, from_attributes=True)


@router.patch(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}",
    response_model=DeviceGroupOut,
)
def update_device_group(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    payload: DeviceGroupUpdateRequest,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)

    if payload.name is not None:
        group.name = payload.name
    if payload.description is not None:
        group.description = payload.description
    if payload.owner is not None:
        group.owner = payload.owner
    if payload.priority is not None:
        group.priority = payload.priority
    if payload.membership_mode is not None:
        group.membership_mode = DeviceGroupMembershipMode(payload.membership_mode)
    if payload.active is not None:
        group.active = bool(payload.active)
    if payload.expression_ast is not None:
        group.expression_ast = payload.expression_ast.model_dump(mode="json")
        group.expression_version += 1
        if group.membership_mode == DeviceGroupMembershipMode.dynamic:
            refresh_group_field_index(db, group, payload.expression_ast)
    elif payload.membership_mode == "static":
        group.expression_ast = None
        db.query(DeviceGroupFieldIndex).filter(
            DeviceGroupFieldIndex.group_id == group.id,
            DeviceGroupFieldIndex.tenant_id == group.tenant_id,
        ).delete()

    db.add(group)
    db.commit()
    db.refresh(group)
    return DeviceGroupOut.model_validate(group, from_attributes=True)


@router.delete(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}",
    response_model=DeviceGroupOut,
    status_code=status.HTTP_200_OK,
)
def delete_device_group(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    group_out = DeviceGroupOut.model_validate(group, from_attributes=True)
    db.delete(group)
    db.commit()
    return group_out


@router.get(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships",
    response_model=list[DeviceGroupMembershipOut],
)
def list_device_group_memberships(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    include_unmatched: bool = Query(False),
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> list[DeviceGroupMembershipOut]:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    return _list_device_group_memberships(db, tenant, group, include_unmatched=include_unmatched)


@router.post(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships",
    response_model=list[DeviceGroupMembershipOut],
    status_code=status.HTTP_201_CREATED,
)
def add_device_group_memberships(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    payload: DeviceGroupAddMembers,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> list[DeviceGroupMembershipOut]:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    created = _add_device_group_memberships(db, tenant, group, payload.device_ids)

    if not created:
        return []

    device_key_map = _device_group_membership_device_keys(db, created)
    return [
        DeviceGroupMembershipOut(
            group_id=m.group_id,
            device_id=m.device_id,
            device_key=device_key_map.get(m.device_id, ""),
            created_at=m.created_at,
            matched=m.matched,
            matched_at=m.matched_at,
            reason=m.reason,
            group_expression_version=m.group_expression_version,
        )
        for m in created
    ]


@router.delete(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_device_group_membership(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    device_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> None:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    return _remove_device_group_membership(db, tenant, group, device_id)


@router.post(
    "/admin/tenants/{tenant_id}/device-groups/preview",
    response_model=DeviceGroupPreviewResponse,
)
def preview_device_group(
    tenant_id: uuid.UUID,
    payload: DeviceGroupPreviewRequest,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupPreviewResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    data = preview_group(db, str(tenant.id), payload.expression_ast, payload.limit)
    return DeviceGroupPreviewResponse(**data)


@router.post(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/recompute",
    response_model=dict[str, int],
)
def recompute_dynamic_group(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> dict[str, int]:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    if group.membership_mode != DeviceGroupMembershipMode.dynamic:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Group is not dynamic",
        )
    matched = recompute_group(db, group)
    return {"matched": matched}


@router.get(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships/{device_id}/why",
    response_model=DeviceGroupMembershipOut,
)
def device_group_membership_why(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    device_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupMembershipOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    membership = db.scalar(
        select(DeviceGroupMembership).where(
            DeviceGroupMembership.tenant_id == tenant.id,
            DeviceGroupMembership.group_id == group.id,
            DeviceGroupMembership.device_id == device_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")
    device = db.scalar(
        select(Device).where(Device.id == membership.device_id, Device.tenant_id == tenant.id)
    )
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    device_key = device.device_key

    if group.membership_mode == DeviceGroupMembershipMode.dynamic:
        try:
            membership = explain_membership(db, group, device)
        except EvaluationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        db.commit()
    return DeviceGroupMembershipOut(
        group_id=membership.group_id,
        device_id=membership.device_id,
        device_key=device_key,
        created_at=membership.created_at,
        matched=membership.matched,
        matched_at=membership.matched_at,
        reason=membership.reason,
        group_expression_version=membership.group_expression_version,
    )


@router.post(
    "/admin/tenants/{tenant_id}/device-groups/devices/{device_id}/events",
    response_model=list[DeviceGroupMembershipOut],
)
def device_group_device_event(
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    payload: DeviceGroupDeviceEventRequest,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> list[DeviceGroupMembershipOut]:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    updated = evaluate_device_event(db, str(tenant.id), str(device_id), payload.changed_fields)
    if not updated:
        return []
    device_key_map = _device_group_membership_device_keys(db, updated)
    return [
        DeviceGroupMembershipOut(
            group_id=m.group_id,
            device_id=m.device_id,
            device_key=device_key_map.get(m.device_id, ""),
            created_at=m.created_at,
            matched=m.matched,
            matched_at=m.matched_at,
            reason=m.reason,
            group_expression_version=m.group_expression_version,
        )
        for m in updated
    ]


# ---------------------------------------------------------------------------
# Device group policy assignments
# ---------------------------------------------------------------------------


@router.get(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/assignments",
    response_model=list[GroupPolicyAssignmentOut],
)
def list_device_group_policy_assignments(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    include_inactive: bool = Query(False, description="Include inactive assignments"),
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> list[GroupPolicyAssignmentOut]:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)

    stmt = (
        select(PolicyAssignment, Policy)
        .join(Policy, Policy.id == PolicyAssignment.policy_id)
        .where(
            PolicyAssignment.group_id == group.id,
            PolicyAssignment.tenant_id == tenant.id,
            Policy.tenant_id == tenant.id,
        )
    )
    if not include_inactive:
        stmt = stmt.where(PolicyAssignment.active.is_(True))

    rows = db.execute(
        stmt.order_by(
            PolicyAssignment.priority.desc(),
            func.coalesce(PolicyAssignment.updated_at, PolicyAssignment.created_at).desc(),
            PolicyAssignment.id.desc(),
        )
    ).all()

    return [
        GroupPolicyAssignmentOut(
            id=str(a.id),
            tenant_id=str(a.tenant_id),
            group_id=str(a.group_id),
            policy_id=str(a.policy_id),
            policy_name=policy.name,
            priority=int(a.priority),
            mode=_status(a.mode) or "enforce",
            active=bool(a.active),
            created_at=a.created_at,
            updated_at=a.updated_at,
        )
        for a, policy in rows
    ]


@router.put(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/assignments/{policy_id}",
    response_model=GroupPolicyAssignmentOut,
    status_code=status.HTTP_200_OK,
)
def upsert_device_group_policy_assignment(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    policy_id: uuid.UUID,
    payload: UpsertGroupPolicyAssignmentRequest,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> GroupPolicyAssignmentOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    if not group.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Group is inactive")
    policy = _get_policy_or_404(db, tenant, policy_id)

    try:
        priority = int(payload.priority)
    except Exception as exc:  # pragma: no cover - pydantic guards ints but be safe
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid priority"
        ) from exc
    if priority < 0 or priority > 10000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Priority must be between 0 and 10000"
        )

    try:
        mode = AssignmentMode(str(payload.mode))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid assignment mode"
        ) from exc

    assignment = db.scalar(
        select(PolicyAssignment).where(
            PolicyAssignment.tenant_id == tenant.id,
            PolicyAssignment.group_id == group.id,
            PolicyAssignment.policy_id == policy_id,
        )
    )

    now = utcnow()
    if assignment is None:
        assignment = PolicyAssignment(
            tenant_id=tenant.id,
            group_id=group.id,
            device_id=None,
            policy_id=policy_id,
            priority=priority,
            mode=mode,
            active=True if payload.active is None else bool(payload.active),
            created_at=now,
            updated_at=now,
        )
        db.add(assignment)
    else:
        assignment.priority = priority
        assignment.mode = mode
        if payload.active is not None:
            assignment.active = bool(payload.active)
        assignment.updated_at = now
        db.add(assignment)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assignment violates target constraints",
        )

    db.refresh(assignment)

    # Invalidate policies for all devices in this group so they recalculate
    # and pick up the new/updated assignment
    group_memberships = _device_group_memberships(db, tenant, group)
    if group_memberships:
        device_ids = [m.device_id for m in group_memberships]
        _invalidate_device_policies(db, device_ids)

    return GroupPolicyAssignmentOut(
        id=str(assignment.id),
        tenant_id=str(assignment.tenant_id),
        group_id=str(assignment.group_id),
        policy_id=str(assignment.policy_id),
        policy_name=policy.name,
        priority=int(assignment.priority),
        mode=_status(assignment.mode) or "enforce",
        active=bool(assignment.active),
        created_at=assignment.created_at,
        updated_at=assignment.updated_at,
    )


@router.delete(
    "/admin/tenants/{tenant_id}/device-groups/{group_id}/assignments/{policy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_device_group_policy_assignment(
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    policy_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> Response:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    group = _get_device_group_or_404(db, tenant, group_id)
    _get_policy_or_404(db, tenant, policy_id)

    assignment = db.scalar(
        select(PolicyAssignment).where(
            PolicyAssignment.tenant_id == tenant.id,
            PolicyAssignment.group_id == group.id,
            PolicyAssignment.policy_id == policy_id,
        )
    )
    if assignment:
        assignment.active = False
        assignment.updated_at = utcnow()
        db.add(assignment)
        db.commit()

        # Invalidate policies for all devices in this group so they recalculate
        # without the removed assignment
        group_memberships = _device_group_memberships(db, tenant, group)
        if group_memberships:
            device_ids = [m.device_id for m in group_memberships]
            _invalidate_device_policies(db, device_ids)
    else:
        db.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Software library (global catalog + tenant items)
# ---------------------------------------------------------------------------

_SOFTWARE_SCRIPT_MAX_BYTES = 64 * 1024


def _get_tenant_or_404_with_service_scope(
    db: Session,
    tenant_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal,
    *,
    required_scope: str,
) -> Tenant:
    """Resolve tenant and enforce access.

    - Admin/user callers: must be tenant owner/admin (or superadmin)
    - Service key callers: must be tenant-scoped and explicitly scoped
    """

    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    if isinstance(principal, ServiceKeyPrincipal):
        if principal.tenant_id != tenant.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant mismatch")
        require_scope(principal, required_scope)
        _enforce_tenant_active(tenant, admin_scope=_admin_scope_for_principal(principal))
        return tenant

    return _get_tenant_or_404(db, tenant_id, principal)


def _script_size_ok(script: str) -> bool:
    try:
        return len(script.encode("utf-8")) <= _SOFTWARE_SCRIPT_MAX_BYTES
    except Exception:
        return False


def _detect_secret_warnings(script: str) -> list[str]:
    # Heuristic warnings only (do NOT block; avoid false positives).
    s = script.lower()
    warnings: list[str] = []
    if "password" in s or "apikey" in s or "api_key" in s or "clientsecret" in s:
        warnings.append("Script may contain secrets; avoid embedding credentials.")
    if "bearer " in s or "authorization" in s:
        warnings.append("Script may contain tokens/Authorization headers; avoid embedding secrets.")
    if "invoke-expression" in s or "iex" in s:
        warnings.append("Script uses Invoke-Expression (IEX); prefer safer invocation patterns.")
    return warnings


def _normalize_script_library_payload(
    payload: UpsertScriptLibraryItemRequest,
    *,
    tenant: TenantContext,
    db: Session,
    existing: ScriptLibraryItem | None = None,
) -> tuple[dict, list[str]]:
    errors: list[str] = []

    name = (payload.name or "").strip()
    if not name:
        errors.append("name is required")

    language = (payload.language or "").strip().lower() or "powershell"
    if language != "powershell":
        errors.append("language must be 'powershell'")

    scope_val = (payload.scope or getattr(existing, "scope", None) or "local") or "local"
    if isinstance(scope_val, str):
        scope_val = scope_val.strip().lower()
    try:
        scope_enum = ScriptLibraryScope(scope_val)
    except Exception:
        errors.append("scope must be 'global' or 'local'")
        scope_enum = ScriptLibraryScope.local

    if not tenant.is_superadmin and scope_enum == ScriptLibraryScope.global_:
        errors.append("global scope requires superadmin")
        scope_enum = ScriptLibraryScope.local

    tenant_id_val: uuid.UUID | None = getattr(existing, "tenant_id", None)
    if scope_enum == ScriptLibraryScope.local:
        raw_tenant = payload.tenant_id or tenant_id_val or tenant.id
        try:
            tenant_id_val = uuid.UUID(str(raw_tenant))
        except Exception:
            errors.append("tenant_id must be a UUID for local scope")
            tenant_id_val = None

        if not tenant.is_superadmin and tenant_id_val != tenant.id:
            errors.append("tenant_id mismatch for local scope")
        if tenant.is_superadmin and tenant_id_val is not None:
            if db.get(Tenant, tenant_id_val) is None:
                errors.append("tenant not found")
        if tenant_id_val is None:
            errors.append("tenant_id is required for local scope")
    else:
        tenant_id_val = None
        scope_enum = ScriptLibraryScope.global_

    if existing is not None:
        scope_enum = existing.scope
        tenant_id_val = existing.tenant_id

    body = payload.body or ""
    sha256 = hashlib.sha256(body.encode("utf-8")).hexdigest()

    data = {
        "name": name,
        "description": payload.description,
        "language": language,
        "body": body,
        "sha256": sha256,
        "scope": scope_enum,
        "tenant_id": tenant_id_val,
        "active": bool(payload.active),
    }

    return data, errors


def _validate_and_normalize_payload(
    payload: UpsertSoftwareLibraryItemRequest,
    *,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    scope: SoftwareLibraryScope | None = None,
) -> tuple[dict, SoftwareLibraryValidationResult]:
    errors: list[str] = []
    warnings: list[str] = []

    name = (payload.name or "").strip()
    if not name:
        errors.append("name is required")

    if payload.install_timeout_seconds is not None and payload.install_timeout_seconds <= 0:
        errors.append("install_timeout_seconds must be positive")

    source_type = str(payload.source_type)

    data: dict = {
        "name": name,
        "publisher": (payload.publisher or "").strip() or None,
        "description": payload.description,
        "category": (payload.category or "").strip() or None,
        "source_type": source_type,
        "winget_id": (payload.winget_id or "").strip() or None,
        "winget_source": (payload.winget_source or "").strip() or None,
        "winget_version": (payload.winget_version or "").strip() or None,
        "ps_script": payload.ps_script,
        "ps_uninstall_script": payload.ps_uninstall_script,
        "detect_script": payload.detect_script,
        "install_timeout_seconds": payload.install_timeout_seconds,
        "active": bool(payload.active),
        "pre_install_script_id": payload.pre_install_script_id,
        "post_install_script_id": payload.post_install_script_id,
    }

    normalized_tenant_id = tenant_id
    if normalized_tenant_id is None:
        normalized_tenant_id = DEFAULT_TENANT_ID

    def _normalize_script_id(raw: str | None, field: str) -> uuid.UUID | None:
        if raw is None:
            return None
        try:
            return uuid.UUID(str(raw))
        except Exception:
            errors.append(f"{field} must be a UUID when provided")
            return None

    pre_script_id = _normalize_script_id(payload.pre_install_script_id, "pre_install_script_id")
    post_script_id = _normalize_script_id(payload.post_install_script_id, "post_install_script_id")
    data["pre_install_script_id"] = pre_script_id
    data["post_install_script_id"] = post_script_id

    if source_type == "winget":
        if not data["winget_id"]:
            errors.append("winget_id is required for source_type=winget")
        if data.get("ps_script"):
            errors.append("ps_script must be empty for source_type=winget")
        # Default winget source if unset.
        if not data.get("winget_source"):
            data["winget_source"] = "winget"
        if db is not None and normalized_tenant_id is not None:

            def _validate_script_ref(field: str, script_id: uuid.UUID | None) -> None:
                if script_id is None:
                    return
                script = resolve_visible_script_library_item(
                    db, tenant_id=normalized_tenant_id, item_id=script_id, include_inactive=False
                )
                if script is None:
                    errors.append(f"{field} not found (or not visible/active)")
                    return
                if (script.language or "").lower() != "powershell":
                    errors.append(f"{field} must reference a PowerShell script")
                if (
                    scope == SoftwareLibraryScope.global_
                    and script.scope != ScriptLibraryScope.global_
                ):
                    errors.append(f"{field} must reference a global script for global items")

            _validate_script_ref("pre_install_script_id", pre_script_id)
            _validate_script_ref("post_install_script_id", post_script_id)

    elif source_type == "powershell":
        if not data.get("ps_script"):
            errors.append("ps_script is required for source_type=powershell")
        if data.get("winget_id"):
            errors.append("winget_id must be empty for source_type=powershell")
        if data.get("winget_source") or data.get("winget_version"):
            errors.append("winget_* fields must be empty for source_type=powershell")
        if data.get("ps_script") and not _script_size_ok(str(data["ps_script"])):
            errors.append("ps_script exceeds maximum allowed size")
        if data.get("ps_uninstall_script") and not _script_size_ok(
            str(data["ps_uninstall_script"])
        ):
            errors.append("ps_uninstall_script exceeds maximum allowed size")
        if data.get("detect_script") and not _script_size_ok(str(data["detect_script"])):
            errors.append("detect_script exceeds maximum allowed size")

        if data.get("ps_script"):
            warnings.extend(_detect_secret_warnings(str(data["ps_script"])))
        if not data.get("detect_script"):
            warnings.append(
                "detect_script is recommended for powershell items (future enforcement)"
            )
        if pre_script_id or post_script_id:
            errors.append("pre/post install scripts are only supported for winget items")

    else:
        errors.append("Invalid source_type")

    return data, SoftwareLibraryValidationResult(ok=not errors, errors=errors, warnings=warnings)


def _parse_source_type_param(val: str) -> SoftwareSourceType:
    try:
        return SoftwareSourceType(val)
    except Exception as e:
        raise HTTPException(status_code=422, detail="Invalid source_type") from e


def _software_version_summary(row: SoftwareLibraryVersion) -> SoftwareLibraryVersionSummary:
    status_val = getattr(row.status, "value", row.status)
    return SoftwareLibraryVersionSummary(
        id=str(row.id),
        software_item_id=str(row.software_item_id),
        status=str(status_val),
        schema_version=int(row.schema_version),
        definition_sha256=row.definition_sha256,
        message=row.message,
        created_at=row.created_at,
        created_by=row.created_by,
    )


def _software_item_summary(row: SoftwareLibraryItem) -> SoftwareLibraryItemSummary:
    scope_val = getattr(row.scope, "value", row.scope)
    if scope_val == "tenant":
        scope_val = "local"
    source_val = getattr(row.source_type, "value", row.source_type)
    latest = row.latest_published_version

    upstream_latest_version_id: str | None = None
    upstream_has_updates = False
    diverged_from_origin = False
    sess = object_session(row)
    if row.origin_item_id and sess is not None:
        upstream = latest_published_version_for_software(sess, row.origin_item_id)
        if upstream is not None:
            upstream_latest_version_id = str(upstream.id)
            upstream_has_updates = (
                str(upstream.id) != str(row.origin_version_id) if row.origin_version_id else True
            )
        if row.origin_version is not None and latest is not None:
            diverged_from_origin = latest.definition_sha256 != row.origin_version.definition_sha256

    support_val = getattr(row.support_tier, "value", row.support_tier)

    return SoftwareLibraryItemSummary(
        id=str(row.id),
        scope=str(scope_val),
        tenant_id=str(row.tenant_id) if row.tenant_id else None,
        name=row.name,
        publisher=row.publisher,
        description=row.description,
        category=row.category,
        source_type=str(source_val),
        winget_id=row.winget_id,
        winget_source=row.winget_source,
        winget_version=row.winget_version,
        support_tier=str(support_val),
        origin_item_id=str(row.origin_item_id) if row.origin_item_id else None,
        origin_version_id=str(row.origin_version_id) if row.origin_version_id else None,
        latest_published_version_id=str(row.latest_published_version_id)
        if row.latest_published_version_id
        else None,
        latest_published_version=_software_version_summary(latest) if latest is not None else None,
        upstream_latest_version_id=upstream_latest_version_id,
        upstream_has_updates=upstream_has_updates,
        diverged_from_origin=diverged_from_origin,
        install_timeout_seconds=row.install_timeout_seconds,
        last_validated_at=row.last_validated_at,
        last_validation_error=row.last_validation_error,
        active=bool(row.active),
        deprecated=bool(getattr(row, "deprecated", False)),
        created_at=row.created_at,
        updated_at=row.updated_at,
        pre_install_script_id=str(row.pre_install_script_id) if row.pre_install_script_id else None,
        post_install_script_id=str(row.post_install_script_id)
        if row.post_install_script_id
        else None,
    )


def _software_item_detail(row: SoftwareLibraryItem) -> SoftwareLibraryItemDetail:
    base = _software_item_summary(row).model_dump()
    latest = row.latest_published_version
    base.update(
        {
            "description": row.description,
            "ps_script": row.ps_script,
            "ps_uninstall_script": row.ps_uninstall_script,
            "detect_script": row.detect_script,
            "definition_json": latest.definition_json
            if latest is not None
            else item_to_definition(row),
            "definition_sha256": latest.definition_sha256
            if latest is not None
            else definition_sha256(item_to_definition(row)),
            "created_by_actor_type": row.created_by_actor_type,
            "created_by_actor_id": row.created_by_actor_id,
        }
    )
    return SoftwareLibraryItemDetail(**base)


def _set_validation_fields(
    row: SoftwareLibraryItem, result: SoftwareLibraryValidationResult
) -> None:
    row.last_validated_at = utcnow()
    row.last_validation_error = None
    if result.errors:
        row.last_validation_error = "; ".join(result.errors)


def _script_version_summary(row: ScriptLibraryVersion) -> ScriptLibraryVersionSummary:
    status_val = getattr(row.status, "value", row.status)
    return ScriptLibraryVersionSummary(
        id=str(row.id),
        script_item_id=str(row.script_item_id),
        status=str(status_val),
        content_sha256=row.content_sha256,
        message=row.message,
        created_at=row.created_at,
        created_by=row.created_by,
    )


def _script_item_summary(row: ScriptLibraryItem) -> ScriptLibraryItemSummary:
    scope_val = getattr(row.scope, "value", row.scope)
    support_val = getattr(row.support_tier, "value", row.support_tier)
    latest = row.latest_published_version
    body, sha, _ = resolved_script_content(row)

    upstream_latest_version_id: str | None = None
    upstream_has_updates = False
    diverged_from_origin = False
    if row.origin_item_id:
        upstream = latest_published_version_for_item(
            _raw_session_for_model(row), row.origin_item_id
        )
        if upstream is not None:
            upstream_latest_version_id = str(upstream.id)
            upstream_has_updates = (
                str(upstream.id) != str(row.origin_version_id) if row.origin_version_id else True
            )
        if row.origin_version is not None and latest is not None:
            diverged_from_origin = latest.content_sha256 != row.origin_version.content_sha256

    return ScriptLibraryItemSummary(
        id=str(row.id),
        scope=str(scope_val),
        tenant_id=str(row.tenant_id) if row.tenant_id else None,
        name=row.name,
        description=row.description,
        language=row.language,
        sha256=sha,
        support_tier=str(support_val),
        active=bool(row.active),
        deprecated=bool(getattr(row, "deprecated", False)),
        origin_item_id=str(row.origin_item_id) if row.origin_item_id else None,
        origin_version_id=str(row.origin_version_id) if row.origin_version_id else None,
        latest_published_version_id=str(row.latest_published_version_id)
        if row.latest_published_version_id
        else None,
        latest_published_version=_script_version_summary(latest) if latest is not None else None,
        upstream_latest_version_id=upstream_latest_version_id,
        upstream_has_updates=upstream_has_updates,
        diverged_from_origin=diverged_from_origin,
        created_at=row.created_at,
        updated_at=row.updated_at,
        created_by_actor_type=row.created_by_actor_type,
        created_by_actor_id=row.created_by_actor_id,
    )


def _script_item_detail(row: ScriptLibraryItem) -> ScriptLibraryItemDetail:
    base = _script_item_summary(row).model_dump()
    body, _, _ = resolved_script_content(row)
    base.update({"body": body})
    return ScriptLibraryItemDetail(**base)


def _raw_session_for_model(row: ScriptLibraryItem) -> Session:
    sess = object_session(row)
    if sess is None:
        raise HTTPException(status_code=500, detail="Script item session not available")
    return sess


@router.get(
    "/admin/software-library/items",
    response_model=SoftwareLibraryItemsListResponse,
)
def superadmin_list_global_software_items(
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.scope == SoftwareLibraryScope.global_
    )
    if q:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{q}%"))
    if source_type:
        stmt = stmt.where(
            SoftwareLibraryItem.source_type == _parse_source_type_param(str(source_type))
        )
    if active is not None:
        stmt = stmt.where(SoftwareLibraryItem.active == bool(active))

    rows = db.scalars(stmt.order_by(SoftwareLibraryItem.name.asc())).all()
    return SoftwareLibraryItemsListResponse(items=[_software_item_summary(r) for r in rows])


@router.post(
    "/admin/software-library/items",
    response_model=SoftwareLibraryItemResponse,
)
def superadmin_create_global_software_item(
    request: Request,
    payload: UpsertSoftwareLibraryItemRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=DEFAULT_TENANT_ID, scope=SoftwareLibraryScope.global_
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=SoftwareLibraryScope.global_,
        tenant_id=None,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=DEFAULT_TENANT_ID,
        actor_id=admin_actor,
        actor_type="admin",
        action="software_library_item.created",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "global", "name": row.name, "source_type": data["source_type"]},
    )
    db.commit()
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.get(
    "/admin/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def superadmin_get_global_software_item(
    item_id: uuid.UUID,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Not found")
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.put(
    "/admin/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def superadmin_update_global_software_item(
    request: Request,
    item_id: uuid.UUID,
    payload: UpsertSoftwareLibraryItemRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Not found")

    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=DEFAULT_TENANT_ID, scope=SoftwareLibraryScope.global_
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    changed: list[str] = []
    for field, val in [
        ("name", data["name"]),
        ("publisher", data["publisher"]),
        ("description", data["description"]),
        ("category", data["category"]),
        ("source_type", SoftwareSourceType(data["source_type"])),
        ("winget_id", data["winget_id"]),
        ("winget_source", data["winget_source"]),
        ("winget_version", data["winget_version"]),
        ("ps_script", data["ps_script"]),
        ("ps_uninstall_script", data["ps_uninstall_script"]),
        ("detect_script", data["detect_script"]),
        ("install_timeout_seconds", data["install_timeout_seconds"]),
        ("pre_install_script_id", data.get("pre_install_script_id")),
        ("post_install_script_id", data.get("post_install_script_id")),
        ("active", data["active"]),
    ]:
        if getattr(row, field) != val:
            setattr(row, field, val)
            # Avoid script leakage in audit: only record field names.
            changed.append(field)

    row.updated_at = utcnow()
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=DEFAULT_TENANT_ID,
        actor_id=admin_actor,
        actor_type="admin",
        action="software_library_item.updated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "global", "changed_fields": changed},
    )
    db.commit()

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post(
    "/admin/software-library/items/{item_id}/validate",
    response_model=SoftwareLibraryValidateResponse,
)
def superadmin_validate_global_software_item(
    request: Request,
    item_id: uuid.UUID,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryValidateResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Not found")

    payload = UpsertSoftwareLibraryItemRequest(
        name=row.name,
        publisher=row.publisher,
        description=row.description,
        category=row.category,
        source_type=str(getattr(row.source_type, "value", row.source_type)),
        winget_id=row.winget_id,
        winget_source=row.winget_source,
        winget_version=row.winget_version,
        ps_script=row.ps_script,
        ps_uninstall_script=row.ps_uninstall_script,
        detect_script=row.detect_script,
        install_timeout_seconds=row.install_timeout_seconds,
        active=bool(row.active),
        pre_install_script_id=str(row.pre_install_script_id) if row.pre_install_script_id else None,
        post_install_script_id=str(row.post_install_script_id)
        if row.post_install_script_id
        else None,
    )
    _, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=DEFAULT_TENANT_ID, scope=SoftwareLibraryScope.global_
    )
    _set_validation_fields(row, result)
    row.updated_at = utcnow()
    db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=DEFAULT_TENANT_ID,
        actor_id=admin_actor,
        actor_type="admin",
        action="software_library_item.validated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "global", "ok": result.ok, "error_count": len(result.errors)},
    )

    db.commit()
    return SoftwareLibraryValidateResponse(result=result, item=_software_item_summary(row))


@router.get(
    "/admin/tenants/{tenant_id}/software-library/global",
    response_model=SoftwareLibraryItemsListResponse,
)
def list_global_software_library_for_tenant(
    tenant_id: uuid.UUID,
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    _get_tenant_or_404_with_service_scope(db, tenant_id, principal, required_scope="software:read")

    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.scope == SoftwareLibraryScope.global_
    )
    if q:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{q}%"))
    if source_type:
        stmt = stmt.where(
            SoftwareLibraryItem.source_type == _parse_source_type_param(str(source_type))
        )
    if active is not None:
        stmt = stmt.where(SoftwareLibraryItem.active == bool(active))

    rows = db.scalars(stmt.order_by(SoftwareLibraryItem.name.asc())).all()
    return SoftwareLibraryItemsListResponse(items=[_software_item_summary(r) for r in rows])


@router.get(
    "/admin/tenants/{tenant_id}/software-library/items",
    response_model=SoftwareLibraryItemsListResponse,
)
def list_tenant_software_library_items(
    tenant_id: uuid.UUID,
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:read"
    )

    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.scope == SoftwareLibraryScope.local,
        SoftwareLibraryItem.tenant_id == tenant.id,
    )
    if q:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{q}%"))
    if source_type:
        stmt = stmt.where(
            SoftwareLibraryItem.source_type == _parse_source_type_param(str(source_type))
        )
    if active is not None:
        stmt = stmt.where(SoftwareLibraryItem.active == bool(active))

    rows = db.scalars(stmt.order_by(SoftwareLibraryItem.name.asc())).all()
    return SoftwareLibraryItemsListResponse(items=[_software_item_summary(r) for r in rows])


@router.post(
    "/admin/tenants/{tenant_id}/software-library/items",
    response_model=SoftwareLibraryItemResponse,
)
def create_tenant_software_library_item(
    request: Request,
    tenant_id: uuid.UUID,
    payload: UpsertSoftwareLibraryItemRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:write"
    )
    actor_type, actor_id = _audit_actor(principal)

    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=tenant.id, scope=SoftwareLibraryScope.local
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=SoftwareLibraryScope.local,
        tenant_id=tenant.id,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type=actor_type,
        created_by_actor_id=actor_id,
    )
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="software_library_item.created",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "tenant", "name": row.name, "source_type": data["source_type"]},
    )
    db.commit()

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.get(
    "/admin/tenants/{tenant_id}/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def get_tenant_software_library_item(
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:read"
    )

    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.local or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.put(
    "/admin/tenants/{tenant_id}/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def update_tenant_software_library_item(
    request: Request,
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: UpsertSoftwareLibraryItemRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:write"
    )
    actor_type, actor_id = _audit_actor(principal)

    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.local or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")

    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=tenant.id, scope=SoftwareLibraryScope.local
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    changed: list[str] = []
    for field, val in [
        ("name", data["name"]),
        ("publisher", data["publisher"]),
        ("description", data["description"]),
        ("category", data["category"]),
        ("source_type", SoftwareSourceType(data["source_type"])),
        ("winget_id", data["winget_id"]),
        ("winget_source", data["winget_source"]),
        ("winget_version", data["winget_version"]),
        ("ps_script", data["ps_script"]),
        ("ps_uninstall_script", data["ps_uninstall_script"]),
        ("detect_script", data["detect_script"]),
        ("install_timeout_seconds", data["install_timeout_seconds"]),
        ("pre_install_script_id", data.get("pre_install_script_id")),
        ("post_install_script_id", data.get("post_install_script_id")),
        ("active", data["active"]),
    ]:
        if getattr(row, field) != val:
            setattr(row, field, val)
            changed.append(field)

    row.updated_at = utcnow()
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="software_library_item.updated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "tenant", "changed_fields": changed},
    )

    db.commit()

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post(
    "/admin/tenants/{tenant_id}/software-library/items/{item_id}/validate",
    response_model=SoftwareLibraryValidateResponse,
)
def validate_tenant_software_library_item(
    request: Request,
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryValidateResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:write"
    )
    actor_type, actor_id = _audit_actor(principal)

    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.local or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")

    payload = UpsertSoftwareLibraryItemRequest(
        name=row.name,
        publisher=row.publisher,
        description=row.description,
        category=row.category,
        source_type=str(getattr(row.source_type, "value", row.source_type)),
        winget_id=row.winget_id,
        winget_source=row.winget_source,
        winget_version=row.winget_version,
        ps_script=row.ps_script,
        ps_uninstall_script=row.ps_uninstall_script,
        detect_script=row.detect_script,
        install_timeout_seconds=row.install_timeout_seconds,
        active=bool(row.active),
        pre_install_script_id=str(row.pre_install_script_id) if row.pre_install_script_id else None,
        post_install_script_id=str(row.post_install_script_id)
        if row.post_install_script_id
        else None,
    )

    _, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=tenant.id, scope=SoftwareLibraryScope.local
    )
    _set_validation_fields(row, result)
    row.updated_at = utcnow()
    db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="software_library_item.validated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "tenant", "ok": result.ok, "error_count": len(result.errors)},
    )

    db.commit()

    return SoftwareLibraryValidateResponse(result=result, item=_software_item_summary(row))


# ---------------------------------------------------------------------------
# Software Library (versioned GLOBAL/LOCAL)
# ---------------------------------------------------------------------------

# NOTE: legacy /api/v1/script-library routes were removed in favor of /api/v1/admin/script-library.

def _assert_software_visibility(row: SoftwareLibraryItem, tenant: TenantContext) -> None:
    if row.scope == SoftwareLibraryScope.global_:
        return
    if row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")


def _software_where_used(
    db: Session, tenant_id: uuid.UUID, item_id: uuid.UUID
) -> list[SoftwareWhereUsedPolicyRef]:
    refs: list[SoftwareWhereUsedPolicyRef] = []
    policies = db.scalars(select(Policy).where(Policy.tenant_id == tenant_id)).all()
    for pol in policies:
        doc = pol.document or {}
        resources = doc.get("resources") if isinstance(doc, dict) else None
        if not isinstance(resources, list):
            continue
        for res in resources:
            if (
                not isinstance(res, dict)
                or str(res.get("type") or "").lower() != "software.library_item"
            ):
                continue
            rid = str(res.get("id") or "")
            if rid != str(item_id):
                continue
            vref = res.get("version_ref")
            pinned = isinstance(vref, str) and vref and vref != "latest"
            refs.append(
                SoftwareWhereUsedPolicyRef(
                    policy_id=str(pol.id),
                    policy_name=pol.name,
                    reference_type="pinned" if pinned else "latest",
                    referenced_version_id=vref if pinned else None,
                )
            )
    return refs


@router.get("/admin/software-library", response_model=SoftwareLibraryItemsListResponse)
def list_software_library_items_v2(
    scope: str = Query(default="all"),
    search: str | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    stmt = select(SoftwareLibraryItem).options(
        selectinload(SoftwareLibraryItem.latest_published_version),
        selectinload(SoftwareLibraryItem.origin_version),
    )
    if scope == "global":
        stmt = stmt.where(SoftwareLibraryItem.scope == SoftwareLibraryScope.global_)
    elif scope == "local":
        stmt = stmt.where(
            SoftwareLibraryItem.scope.in_([SoftwareLibraryScope.local, SoftwareLibraryScope.local]),
            SoftwareLibraryItem.tenant_id == tenant.id,
        )
    else:
        stmt = stmt.where(
            or_(
                SoftwareLibraryItem.scope == SoftwareLibraryScope.global_,
                and_(
                    SoftwareLibraryItem.scope.in_(
                        [SoftwareLibraryScope.local, SoftwareLibraryScope.local]
                    ),
                    SoftwareLibraryItem.tenant_id == tenant.id,
                ),
            )
        )
    if search:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{search}%"))
    if not include_inactive:
        stmt = stmt.where(SoftwareLibraryItem.active.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SoftwareLibraryItem.name.asc()).offset(offset).limit(limit)
    ).all()
    return SoftwareLibraryItemsListResponse(
        items=[_software_item_summary(r) for r in rows],
        total=int(total),
        limit=int(limit),
        offset=int(offset),
    )


@router.get("/admin/software-library/{item_id}", response_model=SoftwareLibraryItemResponse)
def get_software_library_item_v2(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(row, tenant)
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post("/admin/software-library", response_model=SoftwareLibraryItemResponse)
def create_software_library_item_v2(
    payload: UpsertSoftwareLibraryItemRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    data, result = _validate_and_normalize_payload(
        payload,
        db=db,
        tenant_id=tenant.id,
        scope=SoftwareLibraryScope.local,
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    scope = (payload.scope or "local").lower()
    scope_enum = SoftwareLibraryScope.global_ if scope == "global" else SoftwareLibraryScope.local
    if scope_enum == SoftwareLibraryScope.global_ and not tenant.is_superadmin:
        raise HTTPException(status_code=403, detail="global scope requires superadmin")

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=scope_enum,
        tenant_id=None if scope_enum == SoftwareLibraryScope.global_ else tenant.id,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        support_tier=SoftwareLibrarySupportTier.local
        if scope_enum != SoftwareLibraryScope.global_
        else SoftwareLibrarySupportTier.supported,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()

    definition = item_to_definition(row)
    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=row.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.published,
        schema_version=1,
        definition_json=definition,
        definition_sha256=definition_sha256(definition),
        message=payload.message or "Initial version",
    )
    db.add(v)
    db.flush()
    row.latest_published_version_id = v.id
    db.add(row)
    db.commit()
    db.refresh(row)
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


def _assert_software_visibility(row: SoftwareLibraryItem, tenant: TenantContext) -> None:
    if row.scope == SoftwareLibraryScope.global_:
        return
    if row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")


def _software_where_used(
    db: Session, tenant_id: uuid.UUID, item_id: uuid.UUID
) -> list[SoftwareWhereUsedPolicyRef]:
    refs: list[SoftwareWhereUsedPolicyRef] = []
    policies = db.scalars(select(Policy).where(Policy.tenant_id == tenant_id)).all()
    for pol in policies:
        doc = pol.document or {}
        resources = doc.get("resources") if isinstance(doc, dict) else None
        if not isinstance(resources, list):
            continue
        for res in resources:
            if (
                not isinstance(res, dict)
                or str(res.get("type") or "").lower() != "software.library_item"
            ):
                continue
            rid = str(res.get("id") or "")
            if rid != str(item_id):
                continue
            vref = res.get("version_ref")
            pinned = isinstance(vref, str) and vref and vref != "latest"
            refs.append(
                SoftwareWhereUsedPolicyRef(
                    policy_id=str(pol.id),
                    policy_name=pol.name,
                    reference_type="pinned" if pinned else "latest",
                    referenced_version_id=vref if pinned else None,
                )
            )
    return refs


@router.get("/admin/software-library", response_model=SoftwareLibraryItemsListResponse)
def list_software_library_items_v2(
    scope: str = Query(default="all"),
    search: str | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    stmt = select(SoftwareLibraryItem).options(
        selectinload(SoftwareLibraryItem.latest_published_version),
        selectinload(SoftwareLibraryItem.origin_version),
    )
    if scope == "global":
        stmt = stmt.where(SoftwareLibraryItem.scope == SoftwareLibraryScope.global_)
    elif scope == "local":
        stmt = stmt.where(
            SoftwareLibraryItem.scope.in_([SoftwareLibraryScope.local, SoftwareLibraryScope.local]),
            SoftwareLibraryItem.tenant_id == tenant.id,
        )
    else:
        stmt = stmt.where(
            or_(
                SoftwareLibraryItem.scope == SoftwareLibraryScope.global_,
                and_(
                    SoftwareLibraryItem.scope.in_(
                        [SoftwareLibraryScope.local, SoftwareLibraryScope.local]
                    ),
                    SoftwareLibraryItem.tenant_id == tenant.id,
                ),
            )
        )
    if search:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{search}%"))
    if not include_inactive:
        stmt = stmt.where(SoftwareLibraryItem.active.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SoftwareLibraryItem.name.asc()).offset(offset).limit(limit)
    ).all()
    return SoftwareLibraryItemsListResponse(
        items=[_software_item_summary(r) for r in rows],
        total=int(total),
        limit=int(limit),
        offset=int(offset),
    )


@router.get("/admin/software-library/{item_id}", response_model=SoftwareLibraryItemResponse)
def get_software_library_item_v2(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(row, tenant)
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post("/admin/software-library", response_model=SoftwareLibraryItemResponse)
def create_software_library_item_v2(
    payload: UpsertSoftwareLibraryItemRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    data, result = _validate_and_normalize_payload(
        payload,
        db=db,
        tenant_id=tenant.id,
        scope=SoftwareLibraryScope.local,
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    scope = (payload.scope or "local").lower()
    scope_enum = SoftwareLibraryScope.global_ if scope == "global" else SoftwareLibraryScope.local
    if scope_enum == SoftwareLibraryScope.global_ and not tenant.is_superadmin:
        raise HTTPException(status_code=403, detail="global scope requires superadmin")

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=scope_enum,
        tenant_id=None if scope_enum == SoftwareLibraryScope.global_ else tenant.id,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        support_tier=SoftwareLibrarySupportTier.local
        if scope_enum != SoftwareLibraryScope.global_
        else SoftwareLibrarySupportTier.supported,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()

    definition = item_to_definition(row)
    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=row.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.published,
        schema_version=1,
        definition_json=definition,
        definition_sha256=definition_sha256(definition),
        message=payload.message or "Initial version",
    )
    db.add(v)
    db.flush()
    row.latest_published_version_id = v.id
    db.add(row)
    db.commit()
    db.refresh(row)
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.get(
    "/admin/software-library/{item_id}/versions", response_model=SoftwareLibraryVersionsListResponse
)
def list_software_library_versions(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionsListResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    rows = db.scalars(
        select(SoftwareLibraryVersion)
        .where(SoftwareLibraryVersion.software_item_id == item_id)
        .order_by(SoftwareLibraryVersion.created_at.desc())
    ).all()
    return SoftwareLibraryVersionsListResponse(items=[_software_version_summary(v) for v in rows])


@router.get(
    "/admin/software-library/versions/{version_id}", response_model=SoftwareLibraryVersionResponse
)
def get_software_library_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionResponse:
    v = db.get(SoftwareLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(SoftwareLibraryItem, v.software_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    return SoftwareLibraryVersionResponse(
        version={**_software_version_summary(v).model_dump(), "definition_json": v.definition_json}
    )


@router.post(
    "/admin/software-library/{item_id}/versions", response_model=SoftwareLibraryVersionResponse
)
def create_software_library_version(
    item_id: uuid.UUID,
    payload: SoftwareVersionCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    if item.scope == SoftwareLibraryScope.global_:
        raise HTTPException(status_code=400, detail="GLOBAL software items are immutable")

    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.draft,
        schema_version=1,
        definition_json=payload.definition_json,
        definition_sha256=definition_sha256(payload.definition_json),
        message=payload.message,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return SoftwareLibraryVersionResponse(
        version={**_software_version_summary(v).model_dump(), "definition_json": v.definition_json}
    )


@router.post(
    "/admin/software-library/versions/{version_id}/publish",
    response_model=SoftwareVersionPublishResponse,
)
def publish_software_library_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareVersionPublishResponse:
    v = db.get(SoftwareLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(SoftwareLibraryItem, v.software_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    v.status = SoftwareVersionStatus.published
    item.latest_published_version_id = v.id
    db.add(v)
    db.add(item)
    db.commit()
    db.refresh(item)
    db.refresh(v)
    return SoftwareVersionPublishResponse(
        version=_software_version_summary(v), item=_software_item_detail(item)
    )


@router.post(
    "/admin/software-library/{item_id}/set-latest", response_model=SoftwareLibraryItemResponse
)
def set_latest_software_library_version(
    item_id: uuid.UUID,
    payload: SoftwareLibrarySetLatestRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    v = db.get(SoftwareLibraryVersion, uuid.UUID(payload.version_id))
    if v is None or v.software_item_id != item.id:
        raise HTTPException(status_code=422, detail="Invalid version")
    item.latest_published_version_id = v.id
    db.add(item)
    db.commit()
    db.refresh(item)
    return SoftwareLibraryItemResponse(item=_software_item_detail(item))


@router.post("/admin/software-library/{item_id}/clone", response_model=SoftwareLibraryItemResponse)
def clone_software_library_item(
    item_id: uuid.UUID,
    payload: SoftwareLibraryCloneRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    src = db.get(SoftwareLibraryItem, item_id)
    if src is None or src.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Global software item not found")
    if src.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Global software item has no published version")

    dst = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=SoftwareLibraryScope.local,
        tenant_id=tenant.id,
        name=(payload.new_name or f"{src.name} (local)").strip(),
        publisher=src.publisher,
        description=src.description,
        category=src.category,
        source_type=src.source_type,
        winget_id=src.winget_id,
        winget_source=src.winget_source,
        winget_version=src.winget_version,
        ps_script=src.ps_script,
        ps_uninstall_script=src.ps_uninstall_script,
        detect_script=src.detect_script,
        install_timeout_seconds=src.install_timeout_seconds,
        pre_install_script_id=src.pre_install_script_id,
        post_install_script_id=src.post_install_script_id,
        support_tier=SoftwareLibrarySupportTier.local,
        origin_item_id=src.id,
        origin_version_id=src.latest_published_version.id,
        active=True,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(dst)
    db.flush()

    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=dst.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.published,
        schema_version=1,
        definition_json=src.latest_published_version.definition_json,
        definition_sha256=src.latest_published_version.definition_sha256,
        message=payload.notes or "Cloned from global",
    )
    db.add(v)
    db.flush()
    dst.latest_published_version_id = v.id
    db.add(dst)
    db.commit()
    db.refresh(dst)
    return SoftwareLibraryItemResponse(item=_software_item_detail(dst))


@router.post(
    "/admin/software-library/{item_id}/rebase", response_model=SoftwareLibraryVersionResponse
)
def rebase_software_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    if not item.origin_item_id:
        raise HTTPException(status_code=422, detail="Software item has no origin")
    upstream = db.get(SoftwareLibraryItem, item.origin_item_id)
    if upstream is None or upstream.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Upstream unavailable")

    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.draft,
        schema_version=1,
        definition_json=upstream.latest_published_version.definition_json,
        definition_sha256=upstream.latest_published_version.definition_sha256,
        message="Rebased from upstream",
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return SoftwareLibraryVersionResponse(
        version={**_software_version_summary(v).model_dump(), "definition_json": v.definition_json}
    )


@router.get(
    "/admin/software-library/{item_id}/where-used", response_model=SoftwareWhereUsedResponse
)
def where_used_software_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareWhereUsedResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    return SoftwareWhereUsedResponse(items=_software_where_used(db, tenant.id, item.id))


@router.post(
    "/admin/software-library/{item_id}/deprecate", response_model=SoftwareLibraryItemResponse
)
def deprecate_software_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    item.deprecated = True
    item.deprecated_at = utcnow()
    db.add(item)
    db.commit()
    db.refresh(item)
    return SoftwareLibraryItemResponse(item=_software_item_detail(item))


@router.delete("/admin/software-library/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_software_library_item_v2(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    if item.scope == SoftwareLibraryScope.global_:
        raise HTTPException(status_code=400, detail="GLOBAL software items are immutable")
    if _software_where_used(db, tenant.id, item.id):
        raise HTTPException(
            status_code=409, detail="software item is referenced by policies and cannot be deleted"
        )
    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Script Library (versioned GLOBAL/LOCAL)
# ---------------------------------------------------------------------------

# NOTE: legacy /api/v1/script-library routes were removed in favor of /api/v1/admin/script-library.


def _assert_script_visibility(row: ScriptLibraryItem, tenant: TenantContext) -> None:
    if row.scope == ScriptLibraryScope.global_:
        return
    if row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")


def _script_where_used(
    db: Session, tenant_id: uuid.UUID, script_id: uuid.UUID
) -> list[ScriptWhereUsedPolicyRef]:
    refs: list[ScriptWhereUsedPolicyRef] = []
    policies = db.scalars(select(Policy).where(Policy.tenant_id == tenant_id)).all()
    sid = str(script_id)
    for pol in policies:
        resources = (pol.document or {}).get("resources") or []
        for res in resources:
            if not isinstance(res, dict):
                continue
            for key in (
                "pre_install_ref",
                "post_install_ref",
                "detect_ref",
                "remediate_ref",
                "uninstall_ref",
            ):
                ref = res.get(key)
                if isinstance(ref, dict) and str(ref.get("id") or "") == sid:
                    refs.append(
                        ScriptWhereUsedPolicyRef(
                            policy_id=str(pol.id),
                            policy_name=pol.name,
                            reference_type="pinned" if ref.get("script_version_id") else "latest",
                            referenced_version_id=str(ref.get("script_version_id"))
                            if ref.get("script_version_id")
                            else None,
                        )
                    )
    return refs


@router.get("/script-library", response_model=ScriptLibraryItemsListResponse, deprecated=True)
@router.get("/admin/script-library", response_model=ScriptLibraryItemsListResponse)
def list_script_library_items(
    scope: str = Query(default="all"),
    search: str | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemsListResponse:
    stmt = select(ScriptLibraryItem).options(
        selectinload(ScriptLibraryItem.latest_published_version),
        selectinload(ScriptLibraryItem.origin_version),
    )
    if scope == "global":
        stmt = stmt.where(ScriptLibraryItem.scope == ScriptLibraryScope.global_)
    elif scope == "local":
        stmt = stmt.where(
            ScriptLibraryItem.scope == ScriptLibraryScope.local,
            ScriptLibraryItem.tenant_id == tenant.id,
        )
    else:
        stmt = stmt.where(
            or_(
                ScriptLibraryItem.scope == ScriptLibraryScope.global_,
                and_(
                    ScriptLibraryItem.scope == ScriptLibraryScope.local,
                    ScriptLibraryItem.tenant_id == tenant.id,
                ),
            )
        )
    if search:
        stmt = stmt.where(ScriptLibraryItem.name.ilike(f"%{search}%"))
    if not include_inactive:
        stmt = stmt.where(ScriptLibraryItem.active.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ScriptLibraryItem.name.asc()).offset(offset).limit(limit)).all()
    return ScriptLibraryItemsListResponse(
        items=[_script_item_summary(r) for r in rows],
        total=int(total),
        limit=int(limit),
        offset=int(offset),
    )


@router.get("/script-library/{item_id}", response_model=ScriptLibraryItemResponse, deprecated=True)
@router.get("/admin/script-library/{item_id}", response_model=ScriptLibraryItemResponse)
def get_script_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    row = db.get(ScriptLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(row, tenant)
    return ScriptLibraryItemResponse(item=_script_item_detail(row))


@router.post("/script-library", response_model=ScriptLibraryItemResponse, deprecated=True)
@router.post("/admin/script-library", response_model=ScriptLibraryItemResponse)
def create_script_library_item(
    payload: UpsertScriptLibraryItemRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    body = payload.body or ""
    scope = (payload.scope or "local").lower()
    scope_enum = ScriptLibraryScope.global_ if scope == "global" else ScriptLibraryScope.local
    if scope_enum == ScriptLibraryScope.global_ and not tenant.is_superadmin:
        raise HTTPException(status_code=403, detail="global scope requires superadmin")
    row = ScriptLibraryItem(
        id=uuid.uuid4(),
        scope=scope_enum,
        tenant_id=None if scope_enum == ScriptLibraryScope.global_ else tenant.id,
        name=payload.name.strip(),
        description=payload.description,
        language="powershell",
        body=body,
        sha256=script_sha256(body),
        active=bool(payload.active),
        support_tier=ScriptLibrarySupportTier.local
        if scope_enum == ScriptLibraryScope.local
        else ScriptLibrarySupportTier.supported,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=row.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=body,
        content_sha256=script_sha256(body),
        status=ScriptVersionStatus.published,
        message=payload.message or "Initial version",
    )
    db.add(v)
    db.flush()
    row.latest_published_version_id = v.id
    db.add(row)
    db.commit()
    db.refresh(row)
    return ScriptLibraryItemResponse(item=_script_item_detail(row))


@router.post("/admin/script-library/{item_id}/clone", response_model=ScriptLibraryItemResponse)
def clone_global_script(
    item_id: uuid.UUID,
    payload: ScriptLibraryCloneRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    src = db.get(ScriptLibraryItem, item_id)
    if src is None or src.scope != ScriptLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Global script not found")
    if src.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Global script has no published version")
    new_name = (payload.new_name or f"{src.name} (local)").strip()
    dst = ScriptLibraryItem(
        id=uuid.uuid4(),
        scope=ScriptLibraryScope.local,
        tenant_id=tenant.id,
        name=new_name,
        description=src.description,
        language=src.language,
        body=src.latest_published_version.content,
        sha256=src.latest_published_version.content_sha256,
        active=True,
        support_tier=ScriptLibrarySupportTier.local,
        origin_item_id=src.id,
        origin_version_id=src.latest_published_version.id,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(dst)
    db.flush()
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=dst.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=dst.body,
        content_sha256=dst.sha256,
        status=ScriptVersionStatus.published,
        message=payload.notes or "Cloned from global",
    )
    db.add(v)
    db.flush()
    dst.latest_published_version_id = v.id
    db.add(dst)
    db.commit()
    db.refresh(dst)
    return ScriptLibraryItemResponse(item=_script_item_detail(dst))


@router.get(
    "/admin/script-library/{item_id}/versions", response_model=ScriptLibraryVersionsListResponse
)
def list_script_versions(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionsListResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    rows = db.scalars(
        select(ScriptLibraryVersion)
        .where(ScriptLibraryVersion.script_item_id == item_id)
        .order_by(ScriptLibraryVersion.created_at.desc())
    ).all()
    return ScriptLibraryVersionsListResponse(items=[_script_version_summary(v) for v in rows])


@router.get(
    "/admin/script-library/versions/{version_id}", response_model=ScriptLibraryVersionResponse
)
def get_script_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionResponse:
    v = db.get(ScriptLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(ScriptLibraryItem, v.script_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    return ScriptLibraryVersionResponse(
        version={**_script_version_summary(v).model_dump(), "content": v.content}
    )


@router.post(
    "/admin/script-library/{item_id}/versions", response_model=ScriptLibraryVersionResponse
)
def create_script_version(
    item_id: uuid.UUID,
    payload: ScriptVersionCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    if item.scope == ScriptLibraryScope.global_:
        raise HTTPException(status_code=400, detail="GLOBAL scripts are immutable")
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=payload.content,
        content_sha256=script_sha256(payload.content),
        status=ScriptVersionStatus.draft,
        message=payload.message,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return ScriptLibraryVersionResponse(
        version={**_script_version_summary(v).model_dump(), "content": v.content}
    )


@router.post(
    "/admin/script-library/versions/{version_id}/publish",
    response_model=ScriptVersionPublishResponse,
)
def publish_script_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptVersionPublishResponse:
    v = db.get(ScriptLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(ScriptLibraryItem, v.script_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    v.status = ScriptVersionStatus.published
    item.latest_published_version_id = v.id
    item.body = v.content
    item.sha256 = v.content_sha256
    db.add(v)
    db.add(item)
    db.commit()
    db.refresh(item)
    db.refresh(v)
    return ScriptVersionPublishResponse(
        version=_script_version_summary(v), item=_script_item_detail(item)
    )


@router.post("/admin/script-library/{item_id}/set-latest", response_model=ScriptLibraryItemResponse)
def set_latest_script(
    item_id: uuid.UUID,
    payload: ScriptLibrarySetLatestRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    v = db.get(ScriptLibraryVersion, uuid.UUID(payload.version_id))
    if v is None or v.script_item_id != item.id:
        raise HTTPException(status_code=422, detail="Invalid version")
    item.latest_published_version_id = v.id
    item.body = v.content
    item.sha256 = v.content_sha256
    db.add(item)
    db.commit()
    db.refresh(item)
    return ScriptLibraryItemResponse(item=_script_item_detail(item))


@router.post("/admin/script-library/{item_id}/rebase", response_model=ScriptLibraryVersionResponse)
def rebase_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    if not item.origin_item_id:
        raise HTTPException(status_code=422, detail="Script has no origin")
    upstream = db.get(ScriptLibraryItem, item.origin_item_id)
    if upstream is None or upstream.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Upstream unavailable")
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=upstream.latest_published_version.content,
        content_sha256=upstream.latest_published_version.content_sha256,
        status=ScriptVersionStatus.draft,
        message="Rebased from upstream",
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return ScriptLibraryVersionResponse(
        version={**_script_version_summary(v).model_dump(), "content": v.content}
    )


@router.get("/admin/script-library/{item_id}/where-used", response_model=ScriptWhereUsedResponse)
def where_used_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptWhereUsedResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    return ScriptWhereUsedResponse(items=_script_where_used(db, tenant.id, item.id))


@router.post("/admin/script-library/{item_id}/deprecate", response_model=ScriptLibraryItemResponse)
def deprecate_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    item.deprecated = True
    db.add(item)
    db.commit()
    db.refresh(item)
    return ScriptLibraryItemResponse(item=_script_item_detail(item))


@router.delete("/script-library/{item_id}", status_code=status.HTTP_204_NO_CONTENT, deprecated=True)
@router.delete("/admin/script-library/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    row = db.get(ScriptLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(row, tenant)
    if _script_where_used(db, tenant.id, row.id):
        raise HTTPException(
            status_code=409, detail="script is referenced by policies and cannot be deleted"
        )
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Tenant memberships (local scoped)
# ---------------------------------------------------------------------------


@router.get(
    "/admin/tenants/{tenant_id}/members",
    response_model=TenantMembersListResponse,
)
def list_tenant_members(
    tenant_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> TenantMembersListResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="tenants:members:write"
    )
    memberships = db.scalars(
        select(TenantMembership)
        .where(TenantMembership.tenant_id == tenant.id)
        .options(selectinload(TenantMembership.user).selectinload(User.oidc_identities))
        .order_by(TenantMembership.created_at.asc())
    ).all()

    return TenantMembersListResponse(items=[_membership_summary(m) for m in memberships])


@router.post(
    "/admin/tenants/{tenant_id}/members",
    response_model=TenantMembershipResponse,
)
def upsert_tenant_member(
    request: Request,
    tenant_id: uuid.UUID,
    payload: UpsertTenantMemberRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> TenantMembershipResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "tenants:members:write")
    user, lookup_method = _resolve_user_for_membership(db, payload)

    role = (
        payload.role if isinstance(payload.role, MembershipRole) else MembershipRole(payload.role)
    )
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id, TenantMembership.user_id == user.id
        )
    )

    created = membership is None
    if membership is None:
        membership = TenantMembership(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            user_id=user.id,
            role=role,
            created_at=utcnow(),
        )
        db.add(membership)
    else:
        if membership.role == MembershipRole.owner and role != MembershipRole.owner:
            if _membership_owner_count(db, tenant.id, exclude_user_id=membership.user_id) == 0:
                raise HTTPException(status_code=409, detail="Cannot remove last owner")
        membership.role = role
        db.add(membership)

    db.flush()
    actor_type, actor_id = _audit_actor(principal)
    membership_row = db.scalar(
        select(TenantMembership)
        .where(TenantMembership.id == membership.id)
        .options(selectinload(TenantMembership.user).selectinload(User.oidc_identities))
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="tenant_membership.created" if created else "tenant_membership.updated",
        target_type="tenant_membership",
        target_id=str(membership.id),
        data={
            "target_user_id": str(user.id),
            "role": role.value,
            "lookup": lookup_method,
        },
    )
    db.commit()

    return TenantMembershipResponse(member=_membership_summary(membership_row or membership))


@router.post(
    "/admin/tenants/{tenant_id}/members/{user_id}/role",
    response_model=TenantMembershipResponse,
)
def update_tenant_member_role(
    request: Request,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UpdateTenantMemberRoleRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> TenantMembershipResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "tenants:members:write")
    membership = db.scalar(
        select(TenantMembership)
        .where(TenantMembership.tenant_id == tenant.id, TenantMembership.user_id == user_id)
        .options(selectinload(TenantMembership.user).selectinload(User.oidc_identities))
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")

    new_role = (
        payload.role if isinstance(payload.role, MembershipRole) else MembershipRole(payload.role)
    )
    if membership.role == MembershipRole.owner and new_role != MembershipRole.owner:
        if _membership_owner_count(db, tenant.id, exclude_user_id=membership.user_id) == 0:
            raise HTTPException(status_code=409, detail="Cannot remove last owner")

    membership.role = new_role
    db.add(membership)
    actor_type, actor_id = _audit_actor(principal)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="tenant_membership.updated",
        target_type="tenant_membership",
        target_id=str(membership.id),
        data={
            "target_user_id": str(membership.user_id),
            "role": new_role.value,
            "operation": "set_role",
        },
    )
    db.commit()

    membership_row = db.scalar(
        select(TenantMembership)
        .where(TenantMembership.id == membership.id)
        .options(selectinload(TenantMembership.user).selectinload(User.oidc_identities))
    )
    return TenantMembershipResponse(member=_membership_summary(membership_row or membership))


@router.delete(
    "/admin/tenants/{tenant_id}/members/{user_id}",
    response_model=RemoveTenantMemberResponse,
)
def remove_tenant_member(
    request: Request,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> RemoveTenantMemberResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "tenants:members:write")
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id, TenantMembership.user_id == user_id
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")

    if membership.role == MembershipRole.owner:
        if _membership_owner_count(db, tenant.id, exclude_user_id=membership.user_id) == 0:
            raise HTTPException(status_code=409, detail="Cannot remove last owner")

    db.delete(membership)
    actor_type, actor_id = _audit_actor(principal)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="tenant_membership.removed",
        target_type="tenant_membership",
        target_id=str(membership.id),
        data={"target_user_id": str(membership.user_id), "role": membership.role.value},
    )
    db.commit()

    return RemoveTenantMemberResponse(removed=True, user_id=user_id, tenant_id=tenant.id)


# ---------------------------------------------------------------------------
@router.post(
    "/admin/admin-keys/{key_id}/revoke",
    response_model=AdminKeyResponse,
)
def revoke_admin_key_scoped(
    request: Request,
    key_id: uuid.UUID = Path(..., description="Admin key UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AdminKeyResponse:
    row = db.scalar(
        select(AdminKey).where(AdminKey.id == key_id, AdminKey.tenant_id == db.tenant.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Admin key not found")

    if row.revoked_at is None:
        row.revoked_at = utcnow()
        db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=db.tenant.id,
        actor_id=admin_actor,
        action="admin_key.revoke",
        target_type="admin_key",
        target_id=str(key_id),
        data={},
    )

    db.commit()

    return AdminKeyResponse(admin_key=_admin_key_summary(row))


@router.post(
    "/admin/admin-keys",
    response_model=IssueAdminKeyResponse,
)
def create_admin_key(
    request: Request,
    payload: IssueAdminKeyRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    admin_key: AdminKey = Depends(get_admin_key),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db=Depends(get_db),
) -> IssueAdminKeyResponse:
    raw_scope = (payload.scope or "tenant_admin").strip().lower()
    try:
        scope = AdminScope(raw_scope)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid scope")

    admin_scope_val = getattr(admin_key, "scope", AdminScope.tenant_admin)
    admin_scope = (
        admin_scope_val
        if isinstance(admin_scope_val, AdminScope)
        else AdminScope(str(admin_scope_val))
    )

    requested_tenant_id = None
    if payload.tenant_id:
        try:
            requested_tenant_id = uuid.UUID(str(payload.tenant_id))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid tenant_id: {e}") from e

    if admin_scope == AdminScope.tenant_admin:
        if scope == AdminScope.superadmin:
            raise HTTPException(status_code=403, detail="Insufficient admin scope")
        if requested_tenant_id and requested_tenant_id != getattr(admin_key, "tenant_id", None):
            raise HTTPException(status_code=403, detail="Tenant mismatch")
        target_tenant_id = getattr(admin_key, "tenant_id", None)
    else:
        target_tenant_id = (
            requested_tenant_id or getattr(tenant_ctx, "id", None) or admin_key.tenant_id
        )

    tenant = db.get(Tenant, target_tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    _enforce_tenant_active(tenant, admin_scope=admin_scope.value)

    raw = secrets.token_urlsafe(32)
    key_row = AdminKey(
        tenant_id=tenant.id,
        key_hash=hash_admin_key(raw),
        scope=scope,
        created_at=utcnow(),
        note=(payload.note or None),
    )
    db.add(key_row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="admin_key.issue",
        target_type="admin_key",
        target_id=str(key_row.id),
        data={"scope": scope.value, "note": payload.note},
    )
    db.commit()

    return IssueAdminKeyResponse(
        key_id=str(key_row.id),
        tenant_id=str(tenant.id),
        scope=scope.value,
        created_at=key_row.created_at,
        note=key_row.note,
        admin_key=raw,
        token=raw,
    )


@router.post(
    "/admin/tenants/{tenant_id}/agent-installer",
)
def create_agent_installer(
    request: Request,
    payload: CreateAgentInstallerRequest,
    tenant_id: uuid.UUID = Path(..., description="Tenant UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    admin_key: AdminKey = Depends(get_admin_key),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    scope_val = getattr(admin_key, "scope", AdminScope.tenant_admin)
    scope = scope_val if isinstance(scope_val, AdminScope) else AdminScope(str(scope_val))
    if scope != AdminScope.superadmin and tenant_id != admin_key.tenant_id:
        raise HTTPException(status_code=403, detail="Insufficient admin scope")

    tenant = _get_tenant(db.db, tenant_id)
    _enforce_tenant_active(tenant, admin_scope=scope.value)

    token_kind = (payload.enroll_token_kind or "single").lower()
    bulk_secret: str | None = None
    bulk_secret_encrypted: str | None = None
    if token_kind == "bulk":
        if not payload.device_key:
            raise HTTPException(
                status_code=400, detail="device_key is required for bulk installer bundles"
            )
        if payload.max_uses is None or payload.max_uses < 1:
            raise HTTPException(status_code=400, detail="max_uses must be set for bulk tokens")
        bulk_secret = secrets.token_urlsafe(32)
        try:
            bulk_secret_encrypted = encrypt_secret(bulk_secret)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=500,
                detail="Server misconfigured: BASELINER_BULK_SECRET_KEY is not configured",
            ) from exc

    if payload.device_group_id is not None:
        group = db.scalar(
            select(DeviceGroup).where(
                DeviceGroup.id == payload.device_group_id, DeviceGroup.tenant_id == tenant_id
            )
        )
        if group is None:
            raise HTTPException(status_code=404, detail="Device group not found")

    raw = secrets.token_urlsafe(24)
    tok = EnrollToken(
        tenant_id=tenant_id,
        token_hash=hash_token(raw),
        created_at=utcnow(),
        expires_at=_compute_enroll_token_expires_at(payload),
        used_at=None,
        revoked_at=None,
        issued_by_admin_key_id=getattr(admin_key, "id", None),
        kind=token_kind,
        max_uses=payload.max_uses,
        uses_count=0,
        allowed_prefix=payload.allowed_prefix,
        allowed_tags=payload.allowed_tags,
        device_group_id=payload.device_group_id,
        bulk_secret_encrypted=bulk_secret_encrypted,
    )
    db.add(tok)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="agent_installer.create",
        target_type="enroll_token",
        target_id=str(tok.id),
        data={
            "expires_at": tok.expires_at.isoformat() if tok.expires_at else None,
            "tenant_id": str(tenant.id),
            "kind": token_kind,
            "bulk_secret_generated": bool(bulk_secret),
        },
    )
    db.commit()

    server_url = (settings.public_base_url or str(request.base_url)).rstrip("/")
    enroll_token_value = raw
    if token_kind == "bulk" and bulk_secret:
        signature = hmac.new(
            bulk_secret.encode("utf-8"),
            payload.device_key.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        enroll_token_value = f"{tok.id}.{signature}"
    agent_toml = _render_agent_toml(
        payload, server_url=server_url, tenant_id=tenant_id, enroll_token=enroll_token_value
    )
    installer_script = _load_installer_script()
    wrapper_script = _render_install_wrapper()

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("agent.toml", agent_toml)
        zf.writestr("Install-BaselinerAgent.ps1", installer_script)
        zf.writestr("install-tenant.ps1", wrapper_script)

    headers = {"Content-Disposition": f'attachment; filename="baseliner-agent-{tenant_id}.zip"'}
    return Response(content=bundle.getvalue(), media_type="application/zip", headers=headers)


@router.post(
    "/admin/enroll-tokens",
    response_model=CreateEnrollTokenResponse,
)
def create_enroll_token(
    request: Request,
    payload: CreateEnrollTokenRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    admin_key: AdminKey = Depends(get_admin_key),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> CreateEnrollTokenResponse:
    raw = secrets.token_urlsafe(24)
    bulk_secret: str | None = None
    bulk_instructions: str | None = None
    bulk_secret_encrypted: str | None = None
    if payload.kind == "bulk":
        bulk_secret = secrets.token_urlsafe(32)
        bulk_instructions = (
            "Derived enroll token format: <token_id>.<HMAC_SHA256(bulk_secret, device_key)>"
        )
        try:
            bulk_secret_encrypted = encrypt_secret(bulk_secret)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=500,
                detail="Server misconfigured: BASELINER_BULK_SECRET_KEY is not configured",
            ) from exc
    if payload.device_group_id is not None:
        group = db.scalar(
            select(DeviceGroup).where(
                DeviceGroup.id == payload.device_group_id, DeviceGroup.tenant_id == db.tenant.id
            )
        )
        if group is None:
            raise HTTPException(status_code=404, detail="Device group not found")

    tok = EnrollToken(
        tenant_id=db.tenant.id,
        token_hash=hash_token(raw),
        created_at=utcnow(),
        expires_at=_compute_enroll_token_expires_at(payload),
        used_at=None,
        kind=payload.kind,
        max_uses=payload.max_uses,
        uses_count=0,
        allowed_prefix=payload.allowed_prefix,
        allowed_tags=payload.allowed_tags,
        device_group_id=payload.device_group_id,
        bulk_secret_encrypted=bulk_secret_encrypted,
        note=payload.note,
        revoked_at=None,
        issued_by_admin_key_id=getattr(admin_key, "id", None),
    )
    db.add(tok)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=db.tenant.id,
        actor_id=admin_actor,
        action="enroll_token.issue",
        target_type="enroll_token",
        target_id=str(tok.id),
        data={
            "expires_at": tok.expires_at.isoformat() if tok.expires_at else None,
            "ttl_seconds": payload.ttl_seconds,
            "expires_in_seconds": payload.expires_in_seconds,
            "note": payload.note,
            "kind": tok.kind,
            "bulk_secret_generated": bool(bulk_secret),
        },
    )

    db.commit()
    return CreateEnrollTokenResponse(
        token_id=str(tok.id),
        token=raw,
        enroll_token=raw,
        tenant_id=str(tok.tenant_id),
        created_at=tok.created_at,
        expires_at=tok.expires_at,
        kind=tok.kind,
        max_uses=tok.max_uses,
        uses_count=tok.uses_count,
        allowed_prefix=tok.allowed_prefix,
        allowed_tags=tok.allowed_tags,
        device_group_id=str(tok.device_group_id) if tok.device_group_id else None,
        bulk_secret=bulk_secret,
        bulk_token_instructions=bulk_instructions,
    )


@router.get(
    "/admin/enroll-tokens",
    response_model=EnrollTokensListResponse,
    dependencies=[Depends(require_admin)],
)
def list_enroll_tokens(
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: str | None = Query(
        None,
        description="Filter by token status: active, used, revoked, expired, all (default: active)",
    ),
    include_used: bool = Query(False),
    include_expired: bool = Query(True),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> EnrollTokensListResponse:
    """List enroll tokens (metadata only; never returns raw token)."""

    now = utcnow()
    clauses = [EnrollToken.tenant_id == db.tenant.id]

    def _used_clause() -> Any:
        return or_(
            EnrollToken.used_at.is_not(None),
            and_(
                EnrollToken.kind == "bulk",
                EnrollToken.max_uses.is_not(None),
                EnrollToken.uses_count >= EnrollToken.max_uses,
            ),
        )

    def _status_clauses(value: str) -> list[Any]:
        normalized_status = (value or "").lower()
        if normalized_status == "active":
            return [
                EnrollToken.revoked_at.is_(None),
                ~_used_clause(),
                or_(EnrollToken.expires_at.is_(None), EnrollToken.expires_at > now),
            ]
        if normalized_status == "used":
            return [_used_clause()]
        if normalized_status == "revoked":
            return [EnrollToken.revoked_at.is_not(None)]
        if normalized_status == "expired":
            return [
                EnrollToken.revoked_at.is_(None),
                ~_used_clause(),
                EnrollToken.expires_at.is_not(None),
                EnrollToken.expires_at <= now,
            ]
        if normalized_status == "all":
            return []
        raise HTTPException(status_code=400, detail="Invalid status filter")

    normalized_status = (status or "active").lower()
    include_used_specified = "include_used" in request.query_params
    include_expired_specified = "include_expired" in request.query_params

    if status is None:
        if include_used_specified or include_expired_specified:
            disjuncts = [and_(*_status_clauses("active"))]
            if include_used and include_used_specified:
                disjuncts.append(_used_clause())
            if include_expired and include_expired_specified:
                disjuncts.append(and_(*_status_clauses("expired")))
            clauses.append(or_(*disjuncts))
        else:
            clauses.extend(_status_clauses("active"))
    else:
        clauses.extend(_status_clauses(normalized_status))

    where = and_(*clauses) if clauses else None

    total_stmt = select(func.count()).select_from(EnrollToken).where(where)
    total = int(db.scalar(total_stmt) or 0)

    stmt = (
        select(EnrollToken)
        .where(where)
        .order_by(desc(EnrollToken.created_at))
        .limit(limit)
        .offset(offset)
    )

    rows = db.scalars(stmt).all()

    def _as_utc_naive(dt: datetime) -> datetime:
        """Coerce a datetime to timezone-naive UTC for safe comparisons."""

        if dt.tzinfo is None:
            return dt
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    def _status_for(t: EnrollToken) -> str:
        if t.revoked_at is not None:
            return "revoked"
        if t.used_at is not None:
            return "used"
        if t.kind == "bulk" and t.max_uses is not None and t.uses_count >= t.max_uses:
            return "used"
        expires_at = _as_utc_naive(t.expires_at) if t.expires_at is not None else None
        if expires_at is not None and expires_at <= now:
            return "expired"
        return "active"

    items: list[EnrollTokenSummary] = []
    for t in rows:
        items.append(
            EnrollTokenSummary(
                id=str(t.id),
                tenant_id=str(t.tenant_id),
                created_at=t.created_at,
                expires_at=t.expires_at,
                used_at=t.used_at,
                revoked_at=t.revoked_at,
                used_by_device_id=str(t.used_by_device_id) if t.used_by_device_id else None,
                note=t.note,
                status=_status_for(t),
                kind=t.kind,
                max_uses=t.max_uses,
                uses_count=t.uses_count,
                allowed_prefix=t.allowed_prefix,
                allowed_tags=t.allowed_tags,
                device_group_id=str(t.device_group_id) if t.device_group_id else None,
            )
        )

    return EnrollTokensListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/admin/enroll-tokens/{token_ref}/revoke",
    response_model=RevokeEnrollTokenResponse,
)
def revoke_enroll_token(
    request: Request,
    payload: RevokeEnrollTokenRequest,
    token_ref: str = Path(..., description="Enroll token UUID or token hash"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RevokeEnrollTokenResponse:
    """Revoke an enroll token (implemented by marking revoked_at)."""

    try:
        token_uuid = uuid.UUID(str(token_ref))
    except Exception:
        token_uuid = None

    clauses = [EnrollToken.tenant_id == db.tenant.id]
    if token_uuid:
        clauses.append(EnrollToken.id == token_uuid)
    else:
        clauses.append(EnrollToken.token_hash == str(token_ref))

    tok = db.scalar(select(EnrollToken).where(and_(*clauses)))
    if not tok:
        raise HTTPException(status_code=404, detail="Enroll token not found")

    if tok.used_at is not None:
        raise HTTPException(status_code=409, detail="Enroll token already used")

    now = utcnow()
    if tok.revoked_at is None:
        tok.revoked_at = now

    reason = (payload.reason or "").strip()
    if reason:
        tok.note = ((tok.note or "").rstrip() + f"\nrevoked: {reason}").strip()
    elif tok.revoked_at == now:
        tok.note = ((tok.note or "").rstrip() + "\nrevoked").strip()

    emit_admin_audit(
        db,
        request,
        tenant_id=db.tenant.id,
        actor_id=admin_actor,
        action="enroll_token.revoke",
        target_type="enroll_token",
        target_id=str(tok.id),
        data={"reason": reason or None},
    )

    db.add(tok)
    db.commit()

    return RevokeEnrollTokenResponse(
        token_id=str(tok.id),
        revoked_at=tok.revoked_at or now,
        expires_at=tok.expires_at,
        note=tok.note,
    )


@router.post(
    "/admin/enroll-tokens/{token_id}/rotate-secret",
    response_model=RotateEnrollTokenSecretResponse,
)
def rotate_enroll_token_secret(
    request: Request,
    token_id: uuid.UUID,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RotateEnrollTokenSecretResponse:
    tok = db.scalar(
        select(EnrollToken).where(EnrollToken.tenant_id == db.tenant.id, EnrollToken.id == token_id)
    )
    if not tok:
        raise HTTPException(status_code=404, detail="Enroll token not found")
    if (tok.kind or "single") != "bulk":
        raise HTTPException(status_code=409, detail="Enroll token is not bulk")

    bulk_secret = secrets.token_urlsafe(32)
    try:
        tok.bulk_secret_encrypted = encrypt_secret(bulk_secret)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail="Server misconfigured: BASELINER_BULK_SECRET_KEY is not configured",
        ) from exc

    rotated_at = utcnow()
    emit_admin_audit(
        db,
        request,
        tenant_id=db.tenant.id,
        actor_id=admin_actor,
        action="enroll.token.rotate_bulk_secret",
        target_type="enroll_token",
        target_id=str(tok.id),
        data={"kind": tok.kind},
    )
    db.add(tok)
    db.commit()

    return RotateEnrollTokenSecretResponse(
        token_id=str(tok.id),
        rotated_at=rotated_at,
        bulk_secret=bulk_secret,
        bulk_token_instructions=(
            "Derived enroll token format: <token_id>.<HMAC_SHA256(bulk_secret, device_key)>"
        ),
    )


# ---------------------------------------------------------------------------
# Device commands (local scoped)
# ---------------------------------------------------------------------------


# Do not truncate command outputs at the API layer. The agent already enforces
# its own size limits and emits valid JSON; additional truncation here can break
# JSON formatting (e.g., preflight summaries). Leave this unset to return full
# output to the UI/CLI.
_API_OUTPUT_MAX_BYTES = None


def _truncate_text(value: str | None, *, limit_bytes: int | None = None) -> str | None:
    if value is None or not limit_bytes:
        return value
    raw = value.encode("utf-8", errors="replace")
    if len(raw) <= limit_bytes:
        return value
    return raw[:limit_bytes].decode("utf-8", errors="ignore")


def _command_to_record(
    row: DeviceCommand,
    *,
    include_output: bool = True,
    truncate_bytes: int | None = None,
) -> DeviceCommandRecord:
    output = row.output if include_output else None
    error = row.error if include_output else None
    output = _truncate_text(output, limit_bytes=truncate_bytes)
    error = _truncate_text(error, limit_bytes=truncate_bytes)

    return DeviceCommandRecord(
        id=row.id,
        tenant_id=row.tenant_id,
        device_id=row.device_id,
        type=row.type.value,
        payload=row.payload or {},
        status=row.status.value,
        created_at=row.created_at,
        expires_at=row.expires_at,
        leased_at=row.leased_at,
        lease_expires_at=row.lease_expires_at,
        leased_by_device_id=row.leased_by_device_id,
        completed_at=row.completed_at,
        output=output,
        error=error,
    )


def _validate_command_payload(cmd_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    payload = payload or {}
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be an object")

    if cmd_type == DeviceCommandType.run_library_script.value:
        script_id = payload.get("script_id")
        if not isinstance(script_id, str) or not script_id.strip():
            raise HTTPException(
                status_code=400, detail="script_id is required for run_library_script"
            )
        params = payload.get("params")
        if params is not None and not isinstance(params, dict):
            raise HTTPException(status_code=400, detail="params must be an object when provided")

    return payload


@router.post(
    "/admin/tenants/{tenant_id}/devices/{device_id}/commands",
    response_model=DeviceCommandRecord,
)
def enqueue_device_command(
    request: Request,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    payload: EnqueueDeviceCommandRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandRecord:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    actor_type, actor_id = _audit_actor(principal)
    require_scope(principal, "devices:write")

    device = db.get(Device, device_id)
    if not device or device.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Device not found")

    cmd_type = (payload.type or "").strip().lower()
    if cmd_type not in {t.value for t in DeviceCommandType}:
        raise HTTPException(status_code=400, detail="Invalid command type")

    payload_dict = _validate_command_payload(cmd_type, payload.payload or {})

    expires_at: datetime | None = None
    if payload.ttl_seconds:
        expires_at = utcnow() + timedelta(seconds=int(payload.ttl_seconds))

    row = DeviceCommand(
        tenant_id=tenant.id,
        device_id=device.id,
        type=DeviceCommandType(cmd_type),
        payload=payload_dict,
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="device_command.created",
        target_type="device_command",
        target_id=str(row.id),
        data={
            "device_id": str(device.id),
            "type": cmd_type,
            "expires_at": expires_at.isoformat() if expires_at else None,
            "script_id": payload_dict.get("script_id")
            if cmd_type == "run_library_script"
            else None,
        },
    )

    db.commit()

    return _command_to_record(row, include_output=True, truncate_bytes=_API_OUTPUT_MAX_BYTES)


@router.get(
    "/admin/tenants/{tenant_id}/devices/{device_id}/commands",
    response_model=DeviceCommandListResponse,
)
def list_device_commands(
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandListResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "devices:read")

    device = db.get(Device, device_id)
    if not device or device.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Device not found")

    status_norm = (status or "").strip().lower() or None
    if status_norm and status_norm not in {s.value for s in DeviceCommandStatus}:
        raise HTTPException(status_code=400, detail="Invalid status filter")

    base = select(DeviceCommand).where(
        DeviceCommand.tenant_id == tenant.id, DeviceCommand.device_id == device.id
    )
    if status_norm:
        base = base.where(DeviceCommand.status == DeviceCommandStatus(status_norm))

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    rows = list(
        db.scalars(base.order_by(desc(DeviceCommand.created_at)).offset(offset).limit(limit)).all()
    )

    items = [_command_to_record(r, include_output=False) for r in rows]
    return DeviceCommandListResponse(items=items, limit=limit, offset=offset, total=int(total))


@router.get(
    "/admin/tenants/{tenant_id}/device-commands/{command_id}",
    response_model=DeviceCommandRecord,
)
def get_device_command_detail(
    tenant_id: uuid.UUID,
    command_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandRecord:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "devices:read")

    row = db.get(DeviceCommand, command_id)
    if not row or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Command not found")

    return _command_to_record(row, include_output=True, truncate_bytes=_API_OUTPUT_MAX_BYTES)


@router.post(
    "/admin/tenants/{tenant_id}/device-commands/{command_id}/cancel",
    response_model=DeviceCommandRecord,
)
def cancel_device_command(
    request: Request,
    tenant_id: uuid.UUID,
    command_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandRecord:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    actor_type, actor_id = _audit_actor(principal)
    require_scope(principal, "devices:write")

    row = db.get(DeviceCommand, command_id)
    if not row or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Command not found")

    prev_status = row.status
    now = utcnow()
    changed = False
    if row.status in {DeviceCommandStatus.pending, DeviceCommandStatus.leased}:
        was_leased = row.status == DeviceCommandStatus.leased
        row.status = DeviceCommandStatus.canceled
        row.completed_at = row.completed_at or now
        if was_leased:
            row.lease_expires_at = now
        if not row.error:
            row.error = "Canceled by admin"
        changed = True

    db.add(row)

    if changed:
        emit_admin_audit(
            db,
            request,
            tenant_id=tenant.id,
            actor_id=actor_id,
            actor_type=actor_type,
            action="device_command.canceled",
            target_type="device_command",
            target_id=str(row.id),
            data={
                "device_id": str(row.device_id),
                "previous_status": prev_status.value,
            },
        )

    db.commit()

    return _command_to_record(row, include_output=True, truncate_bytes=_API_OUTPUT_MAX_BYTES)


@router.post(
    "/admin/tenants/{tenant_id}/device-commands/{command_id}/retry",
    response_model=DeviceCommandRecord,
)
def retry_device_command(
    request: Request,
    tenant_id: uuid.UUID,
    command_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandRecord:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    actor_type, actor_id = _audit_actor(principal)
    require_scope(principal, "devices:write")

    original = db.get(DeviceCommand, command_id)
    if not original or original.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Command not found")

    if original.status not in {DeviceCommandStatus.failed, DeviceCommandStatus.expired}:
        raise HTTPException(status_code=409, detail="Command not retryable")

    ttl_seconds: int | None = None
    if original.expires_at and original.created_at:
        delta = original.expires_at - original.created_at
        ttl_seconds = int(delta.total_seconds()) if delta.total_seconds() > 0 else None

    expires_at: datetime | None = None
    if ttl_seconds:
        expires_at = utcnow() + timedelta(seconds=ttl_seconds)

    new_row = DeviceCommand(
        tenant_id=original.tenant_id,
        device_id=original.device_id,
        type=original.type,
        payload=dict(original.payload or {}),
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
        expires_at=expires_at,
    )
    db.add(new_row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="device_command.retried",
        target_type="device_command",
        target_id=str(original.id),
        data={
            "device_id": str(original.device_id),
            "new_command_id": str(new_row.id),
            "type": original.type.value,
        },
    )

    db.commit()

    return _command_to_record(new_row, include_output=True, truncate_bytes=_API_OUTPUT_MAX_BYTES)


@router.post(
    "/admin/assign-policy",
    response_model=AssignPolicyResponse,
)
def assign_policy(
    request: Request,
    payload: AssignPolicyRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AssignPolicyResponse:
    device = db.scalar(
        select(Device).where(Device.id == payload.device_id, Device.tenant_id == tenant.id)
    )
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status != DeviceStatus.active:
        raise HTTPException(status_code=409, detail="Device is deactivated")

    policy = db.scalar(
        select(Policy).where(Policy.name == payload.policy_name, Policy.tenant_id == tenant.id)
    )
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    mode = (
        AssignmentMode.enforce
        if (payload.mode or "").lower() == "enforce"
        else AssignmentMode.audit
    )

    existing = db.scalar(
        select(PolicyAssignment).where(
            PolicyAssignment.device_id == device.id,
            PolicyAssignment.policy_id == policy.id,
            PolicyAssignment.tenant_id == tenant.id,
        )
    )

    created = False
    if existing:
        existing.mode = mode
        existing.priority = payload.priority
        db.add(existing)
    else:
        created = True
        db.add(
            PolicyAssignment(
                tenant_id=tenant.id,
                device_id=device.id,
                policy_id=policy.id,
                mode=mode,
                priority=payload.priority,
            )
        )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="assignment.set",
        target_type="device",
        target_id=str(device.id),
        data={
            "policy_id": str(policy.id),
            "policy_name": policy.name,
            "mode": _status(mode) or str(mode),
            "priority": int(payload.priority),
            "created": created,
        },
    )

    db.commit()
    return AssignPolicyResponse(ok=True)


@router.post(
    "/admin/assign-policy-target",
    response_model=PolicyAssignTargetResponse,
    tags=["admin"],
)
def assign_policy_target(
    request: Request,
    data: PolicyAssignTargetRequest,
    db: Session = Depends(get_db),
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal = Depends(get_principal),
) -> PolicyAssignTargetResponse:
    """
    Legacy admin endpoint to assign a policy to either a device (device_key) or a group (group_id).
    Uses a tenant-scoped session so all queries are tenant-limited.
    """

    # Determine tenant deterministically.
    # Older versions expected `principal.tenant_id`, but newer AdminPrincipal no longer has it.
    principal_key = getattr(principal, "admin_key", None)
    principal_scope = getattr(principal_key, "scope", None)
    # Be resilient to older/newer representations of scope (string vs enum).
    scope_str = str(principal_scope or "").lower()
    is_superadmin = (principal_scope == AdminScope.superadmin) or scope_str.endswith("superadmin")

    tenant_id = getattr(principal, "tenant_id", None)
    if tenant_id is None:
        tenant_id = getattr(principal_key, "tenant_id", None)
    # Superadmins can target any tenant; honor the request payload.
    if is_superadmin:
        tenant_id = data.tenant_id
    # Fall back to request payload (schema requires tenant_id)
    tenant_id = tenant_id or data.tenant_id

    tenant_row = _get_tenant(db, tenant_id)

    # Tenant-admin keys are pinned to their tenant; superadmin may manage other tenants.
    if not is_superadmin and data.tenant_id != tenant_row.id:
        raise HTTPException(status_code=400, detail="tenant_id must match your tenant")

    admin_scope = _admin_scope_for_principal(principal)
    _enforce_tenant_active(tenant_row, admin_scope=admin_scope)

    # Build tenant context and tenant-scoped session and attach to request.state
    tenant_ctx = TenantContext(id=tenant_row.id, admin_scope=admin_scope)
    scoped_db = TenantScopedSession(db=db, tenant=tenant_ctx)
    request.state.tenant_context = tenant_ctx
    request.state.scoped_session = scoped_db

    # RBAC: ensure caller may administer this tenant
    assert_tenant_admin_or_owner(principal, tenant_row.id)

    # Resolve policy by name within the tenant
    policy = scoped_db.scalar(select(Policy).where(Policy.name == data.policy_name))
    if not policy:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")

    created = False
    target_type = None
    target_id = None

    # If device_key provided -> device assignment path
    if data.device_key:
        device = scoped_db.scalar(
            select(Device).where(
                Device.device_key == data.device_key,
                Device.tenant_id == tenant_row.id,
                Device.status == DeviceStatus.active,
            )
        )
        if not device:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

        target_type = "device"
        target_id = device.id
        existing = scoped_db.scalar(
            select(PolicyAssignment).where(
                PolicyAssignment.policy_id == policy.id, PolicyAssignment.device_id == device.id
            )
        )
        if existing:
            assignment = existing
            created = False
        else:
            assignment = PolicyAssignment(
                tenant_id=tenant_row.id,
                policy_id=policy.id,
                device_id=device.id,
                group_id=None,
                priority=data.priority,
                mode=data.mode,
                active=bool(data.active),
            )
            scoped_db.add(assignment)
            scoped_db.flush()
            created = True

        target_type = "device"
        target_id = str(device.id)

    # Otherwise group assignment path (schema enforces one-of)
    else:
        group = _get_device_group_or_404(db, tenant_row, data.group_id)
        target_type = "device_group"
        target_id = group.id
        existing = scoped_db.scalar(
            select(PolicyAssignment).where(
                PolicyAssignment.policy_id == policy.id, PolicyAssignment.group_id == group.id
            )
        )
        if existing:
            assignment = existing
            created = False
        else:
            assignment = PolicyAssignment(
                tenant_id=tenant_row.id,
                policy_id=policy.id,
                device_id=None,
                group_id=group.id,
                priority=data.priority,
                mode=data.mode,
                active=bool(data.active),
            )
            scoped_db.add(assignment)
            scoped_db.flush()
            created = True

        target_type = "device_group"
        target_id = str(group.id)

    # Emit audit (best-effort)
    try:
        if isinstance(principal, AdminPrincipal):
            if principal.admin_key:
                actor_id = principal.admin_key.id
            else:
                # OIDC superadmin
                actor_id = principal.user_id
        elif isinstance(principal, UserPrincipal):
            actor_id = getattr(principal, "user_id", None)
        elif isinstance(principal, ServiceKeyPrincipal):
            actor_id = getattr(principal.key, "id", None)
        else:
            actor_id = None

        emit_admin_audit(
            db=scoped_db,
            request=request,
            tenant_id=tenant_row.id,
            actor_id=str(actor_id) if actor_id is not None else None,
            action="assignment.set",
            details={
                "policy_id": str(policy.id),
                "target_type": target_type,
                "target_id": target_id,
                "created": created,
            },
        )
    except Exception:
        # audit failure must not break the core flow
        pass

    scoped_db.commit()

    # Invalidate affected devices' policies so they recalculate on next fetch
    try:
        if target_type == "device" and target_id:
            # Device assignment: invalidate that single device
            device_id = target_id if isinstance(target_id, uuid.UUID) else uuid.UUID(str(target_id))
            _invalidate_device_policies(scoped_db.db, [device_id])
        elif target_type == "device_group" and target_id:
            # Group assignment: invalidate all devices in that group
            group_id = target_id if isinstance(target_id, uuid.UUID) else uuid.UUID(str(target_id))
            group = scoped_db.db.get(DeviceGroup, group_id)
            if group:
                memberships = _device_group_memberships(scoped_db.db, tenant_row, group)
                if memberships:
                    device_ids = [m.device_id for m in memberships]
                    _invalidate_device_policies(scoped_db.db, device_ids)
    except Exception:
        # policy invalidation failure should not break the response
        pass

    return PolicyAssignTargetResponse(ok=True)


@router.get(
    "/admin/devices/{device_id}/assignments",
    response_model=DeviceAssignmentsResponse,
    dependencies=[Depends(require_admin)],
)
def list_device_assignments(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceAssignmentsResponse:
    """Return the current policy assignments for a device (admin/debug helper)."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    rows = _ordered_device_assignments(db, tenant_id=tenant.id, device_id=device.id)

    out: list[PolicyAssignmentOut] = []
    for a, pol in rows:
        out.append(
            PolicyAssignmentOut(
                policy_id=str(a.policy_id),
                policy_name=pol.name,
                priority=int(a.priority),
                mode=_status(a.mode) or "enforce",
                is_active=bool(pol.is_active),
            )
        )

    return DeviceAssignmentsResponse(device_id=str(device_id), assignments=out)


@router.delete(
    "/admin/devices/{device_id}/assignments",
    response_model=ClearAssignmentsResponse,
)
def clear_device_assignments(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ClearAssignmentsResponse:
    """Remove all policy assignments for a device (admin/debug helper)."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    removed = (
        db.query(PolicyAssignment)
        .filter(PolicyAssignment.device_id == device.id, PolicyAssignment.tenant_id == tenant.id)
        .delete(synchronize_session=False)
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="assignment.clear",
        target_type="device",
        target_id=str(device.id),
        data={"removed": int(removed or 0)},
    )

    db.commit()
    return ClearAssignmentsResponse(device_id=str(device_id), removed=int(removed or 0))


@router.delete(
    "/admin/devices/{device_id}/assignments/{policy_id}",
    response_model=RemoveAssignmentResponse,
)
def remove_device_assignment(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    policy_id: uuid.UUID = Path(..., description="Policy UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemoveAssignmentResponse:
    """Remove a single policy assignment from a device (idempotent)."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    removed = (
        db.query(PolicyAssignment)
        .filter(
            PolicyAssignment.device_id == device.id,
            PolicyAssignment.policy_id == policy_id,
            PolicyAssignment.tenant_id == tenant.id,
        )
        .delete(synchronize_session=False)
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="assignment.remove",
        target_type="device",
        target_id=str(device.id),
        data={
            "policy_id": str(policy_id),
            "removed": int(removed or 0),
        },
    )

    db.commit()
    return RemoveAssignmentResponse(
        device_id=str(device.id), policy_id=str(policy_id), removed=int(removed or 0)
    )


@router.post(
    "/admin/devices/{device_id}/deactivate",
    response_model=DeactivateDeviceResponse,
)
def deactivate_device(
    request: Request,
    payload: DeviceLifecycleRequest | None = None,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeactivateDeviceResponse:
    """Deactivate a device and revoke its active auth token(s)."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status == DeviceStatus.deleted:
        raise HTTPException(status_code=409, detail="Device is deleted")

    now = utcnow()
    revoked_tokens = revoke_device_tokens(db=db, device=device, now=now)
    device.status = DeviceStatus.deactivated

    reason = getattr(payload, "reason", None)
    metadata = getattr(payload, "metadata", None)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.deactivate",
        target_type="device",
        target_id=str(device.id),
        data={"reason": reason, "metadata": metadata, "revoked_tokens": bool(revoked_tokens)},
    )

    db.add(device)
    db.commit()

    return DeactivateDeviceResponse(
        device_id=str(device.id),
        tenant_id=str(device.tenant_id),
        status=device.status.value if hasattr(device.status, "value") else str(device.status),
        deactivated_at=now,
        token_revoked_at=device.token_revoked_at,
        revoked_tokens=bool(revoked_tokens),
    )


@router.post(
    "/admin/devices/{device_id}/reactivate",
    response_model=ReactivateDeviceResponse,
)
def reactivate_device(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ReactivateDeviceResponse:
    """Reactivate a deactivated device without issuing a token."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status == DeviceStatus.deleted:
        raise HTTPException(status_code=409, detail="Device is deleted")

    now = utcnow()
    device.status = DeviceStatus.active

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.reactivate",
        target_type="device",
        target_id=str(device.id),
        data={},
    )

    db.add(device)
    db.commit()

    return ReactivateDeviceResponse(
        device_id=str(device.id),
        tenant_id=str(device.tenant_id),
        status=device.status.value if hasattr(device.status, "value") else str(device.status),
        reactivated_at=now,
    )


@router.delete(
    "/admin/devices/{device_id}",
    response_model=DeleteDeviceResponse,
)
def delete_device(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    reason: str | None = Query(
        None, description="Optional deletion reason (stored for audit/debug)"
    ),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeleteDeviceResponse:
    """Soft-delete (deactivate) a device and revoke its current device token.

    This is intentionally *not* a hard delete. Runs remain for history.

    Side effects:
      - device.status => deleted
      - device.deleted_at (+ optional deleted_reason)
      - device token revoked (revoked_auth_token_hash captures the old token hash;
        auth_token_hash is rotated so future tokens can be minted without ambiguity)
      - all active policy assignments removed
    """

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    # Idempotent: deleting an already-deleted device is OK.
    already_deleted = device.status == DeviceStatus.deleted

    removed = (
        db.query(PolicyAssignment)
        .filter(PolicyAssignment.device_id == device.id, PolicyAssignment.tenant_id == tenant.id)
        .delete(synchronize_session=False)
    )

    if already_deleted:
        # Do not rotate token hashes again; that would break the ability to map an
        # old (already revoked) token to this device for a clear 403.
        if reason and not device.deleted_reason:
            device.deleted_reason = reason
        device.status = DeviceStatus.deleted
        if device.deleted_at is None:
            device.deleted_at = utcnow()
    else:
        now = utcnow()
        rotate_device_token(db=db, device=device, now=now, reason=reason, actor=admin_actor)
        device.status = DeviceStatus.deleted
        device.deleted_at = now
        if reason:
            device.deleted_reason = reason

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.delete",
        target_type="device",
        target_id=str(device.id),
        data={
            "already_deleted": bool(already_deleted),
            "reason": reason,
            "assignments_removed": int(removed or 0),
        },
    )

    db.add(device)
    db.commit()

    return DeleteDeviceResponse(
        device_id=str(device.id),
        status=device.status.value if hasattr(device.status, "value") else str(device.status),
        deleted_at=device.deleted_at,
        deleted_reason=device.deleted_reason,
        token_revoked_at=device.token_revoked_at,
        assignments_removed=int(removed or 0),
    )


@router.post(
    "/admin/devices/{device_id}/restore",
    response_model=RestoreDeviceResponse,
)
def restore_device(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RestoreDeviceResponse:
    """Restore a soft-deleted device (reactivate) and mint a fresh device token."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status == DeviceStatus.active:
        raise HTTPException(status_code=409, detail="Device is already active")

    now = utcnow()
    new_token, _ = rotate_device_token(
        db=db, device=device, now=now, reason="restore", actor=admin_actor
    )
    device.status = DeviceStatus.active
    device.deleted_at = None
    device.deleted_reason = None

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.restore",
        target_type="device",
        target_id=str(device.id),
        data={},
    )

    db.add(device)
    db.commit()

    return RestoreDeviceResponse(
        device_id=str(device.id),
        status=device.status.value if hasattr(device.status, "value") else str(device.status),
        restored_at=now,
        device_token=new_token,
    )


@router.post(
    "/admin/devices/{device_id}/rotate-token",
    response_model=RotateDeviceTokenResponse,
)
def rotate_device_token_admin(
    request: Request,
    payload: DeviceLifecycleRequest | None = None,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RotateDeviceTokenResponse:
    """Rotate a device auth token (revoke old, mint new)."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status == DeviceStatus.deleted:
        raise HTTPException(status_code=409, detail="Device is deleted")

    now = utcnow()
    device_token, tok_row = rotate_device_token(
        db=db, device=device, now=now, reason=getattr(payload, "reason", None), actor=admin_actor
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.rotate_token",
        target_type="device",
        target_id=str(device.id),
        data={
            "reason": getattr(payload, "reason", None),
            "metadata": getattr(payload, "metadata", None),
        },
    )

    db.add(device)
    db.commit()

    return RotateDeviceTokenResponse(
        device_id=str(device.id),
        tenant_id=str(device.tenant_id),
        token=device_token,
        created_at=tok_row.created_at,
    )


@router.post(
    "/admin/devices/{device_id}/revoke-token",
    response_model=RevokeDeviceTokenResponse,
)
def revoke_device_token(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RevokeDeviceTokenResponse:
    """Revoke the current device token and mint a new one."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status != DeviceStatus.active:
        raise HTTPException(status_code=409, detail="Device is deactivated")

    now = utcnow()
    new_token, _ = rotate_device_token(
        db=db, device=device, now=now, reason="admin-revoke", actor=admin_actor
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.revoke_token",
        target_type="device",
        target_id=str(device.id),
        data={},
    )

    db.add(device)
    db.commit()

    return RevokeDeviceTokenResponse(
        device_id=str(device.id),
        status=device.status.value if hasattr(device.status, "value") else str(device.status),
        token_revoked_at=now,
        device_token=new_token,
    )


@router.get(
    "/admin/devices/{device_id}/tokens",
    response_model=DeviceTokensListResponse,
    dependencies=[Depends(require_admin)],
)
def list_device_tokens(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceTokensListResponse:
    """List device auth token history (hash prefixes + timestamps only)."""

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    stmt = (
        select(DeviceAuthToken)
        .where(DeviceAuthToken.device_id == device.id, DeviceAuthToken.tenant_id == tenant.id)
        .order_by(DeviceAuthToken.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    toks = db.scalars(stmt).all()
    total = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceAuthToken)
            .where(DeviceAuthToken.device_id == device.id, DeviceAuthToken.tenant_id == tenant.id)
        )
        or 0
    )

    items: list[DeviceAuthTokenSummary] = []
    for t in toks:
        items.append(
            DeviceAuthTokenSummary(
                id=str(t.id),
                token_hash_prefix=(t.token_hash or "")[:12]
                if getattr(t, "token_hash", None)
                else None,
                created_at=t.created_at,
                revoked_at=t.revoked_at,
                last_used_at=t.last_used_at,
                replaced_by_id=str(t.replaced_by_id) if t.replaced_by_id else None,
                is_active=(t.revoked_at is None),
            )
        )

    return DeviceTokensListResponse(
        device_id=str(device.id), items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "/admin/devices/{device_id}/tokens/{token_id}/revoke",
    response_model=DeviceAuthTokenSummary,
)
def revoke_device_token_entry(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    token_id: uuid.UUID = Path(..., description="Device auth token UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceAuthTokenSummary:
    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    tok = db.scalar(
        select(DeviceAuthToken).where(
            DeviceAuthToken.id == token_id,
            DeviceAuthToken.device_id == device.id,
            DeviceAuthToken.tenant_id == tenant.id,
        )
    )
    if tok is None:
        raise HTTPException(status_code=404, detail="Device token not found")

    if tok.revoked_at is None:
        tok.revoked_at = utcnow()
        db.add(tok)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device_token.revoke",
        target_type="device",
        target_id=str(device.id),
        data={"token_id": str(tok.id)},
    )
    db.commit()

    return DeviceAuthTokenSummary(
        id=str(tok.id),
        token_hash_prefix=(tok.token_hash or "")[:12] if getattr(tok, "token_hash", None) else None,
        created_at=tok.created_at,
        revoked_at=tok.revoked_at,
        last_used_at=tok.last_used_at,
        replaced_by_id=str(tok.replaced_by_id) if tok.replaced_by_id else None,
        is_active=(tok.revoked_at is None),
    )


@router.get(
    "/admin/devices/{device_id}/debug",
    response_model=DeviceDebugResponse,
    dependencies=[Depends(require_admin)],
)
def debug_device_bundle(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceDebugResponse:
    """First-class "debug this device" bundle for operator workflow.

    Returns:
      - device summary
      - ordered assignments
      - compiled effective policy (+ compile metadata)
      - last run summary + items
    """

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    # Assignments (ordered exactly like the compiler)
    rows = _ordered_device_assignments(db, tenant_id=tenant.id, device_id=device.id)

    assignments_out: list[PolicyAssignmentDebugOut] = []
    for a, pol in rows:
        assignments_out.append(
            PolicyAssignmentDebugOut(
                assignment_id=str(a.id),
                created_at=a.created_at,
                policy_id=str(a.policy_id),
                policy_name=pol.name,
                priority=int(a.priority),
                mode=_status(a.mode) or "enforce",
                is_active=bool(pol.is_active),
            )
        )

    # Effective policy (compiled)
    snap = compile_effective_policy(db, device)
    effective_policy = EffectivePolicyResponse(
        policy_id=None,
        policy_name=None,
        schema_version="1",
        mode=snap.mode,
        document=snap.policy,
        effective_policy_hash=str(snap.meta.get("effective_hash") or ""),
        sources=snap.meta.get("sources") or [],
        compile=snap.meta.get("compile") or {},
    )

    # Last run (summary + items)
    last_run = db.scalar(
        select(Run)
        .where(Run.device_id == device.id, Run.tenant_id == tenant.id)
        .order_by(desc(Run.started_at), desc(Run.id))
        .limit(1)
    )

    last_run_summary: RunDebugSummary | None = None
    last_items_out: list[RunItemDetail] = []
    if last_run:
        items = list(
            db.scalars(
                select(RunItem).where(RunItem.run_id == last_run.id).order_by(RunItem.ordinal.asc())
            ).all()
        )

        last_items_out = [
            RunItemDetail(
                id=str(i.id),
                ordinal=i.ordinal,
                resource_type=i.resource_type,
                resource_id=i.resource_id,
                name=i.name,
                compliant_before=i.compliant_before,
                compliant_after=i.compliant_after,
                changed=i.changed,
                reboot_required=i.reboot_required,
                status_detect=_status(i.status_detect) or "unknown",
                status_remediate=_status(i.status_remediate) or "unknown",
                status_validate=_status(i.status_validate) or "unknown",
                started_at=i.started_at,
                ended_at=i.ended_at,
                evidence=i.evidence or {},
                error=i.error or {},
            )
            for i in items
        ]

        # QoL: quick counts + duration (so operators don't have to open run detail)
        def _is_failed(it: RunItemDetail) -> bool:
            err = it.error or {}
            if isinstance(err, dict) and err.get("type"):
                return True
            for s in (it.status_detect, it.status_remediate, it.status_validate):
                if (s or "").lower() in ("fail", "failed"):
                    return True
            return False

        items_total = len(last_items_out)
        items_failed = sum(1 for it in last_items_out if _is_failed(it))
        items_changed = sum(1 for it in last_items_out if bool(it.changed))

        duration_ms: int | None = None
        if last_run.started_at and last_run.ended_at:
            duration_ms = int((last_run.ended_at - last_run.started_at).total_seconds() * 1000)

        last_run_summary = RunDebugSummary(
            id=str(last_run.id),
            correlation_id=last_run.correlation_id,
            started_at=last_run.started_at,
            ended_at=last_run.ended_at,
            status=_status(last_run.status),
            agent_version=last_run.agent_version,
            effective_policy_hash=last_run.effective_policy_hash,
            summary=last_run.summary or {},
            policy_snapshot=last_run.policy_snapshot or {},
            detail_path=f"/api/v1/admin/runs/{last_run.id}",
            items_total=items_total,
            items_failed=items_failed,
            items_changed=items_changed,
            duration_ms=duration_ms,
        )

    from baseliner_server.schemas.admin_list import DeviceHealth, RunSummaryLite

    # Health summary (align with /admin/devices list semantics).
    now = datetime.now(timezone.utc)

    def _age_seconds(then: datetime | None) -> int | None:
        if not then:
            return None
        t = then
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        else:
            t = t.astimezone(timezone.utc)
        return int((now - t).total_seconds())

    last_apply_run = db.scalar(
        select(Run)
        .where(
            Run.device_id == device.id,
            Run.tenant_id == tenant.id,
            Run.kind == "apply",
        )
        .order_by(desc(Run.started_at), desc(Run.id))
        .limit(1)
    )

    apply_run_at = None
    apply_run_status = None
    if last_apply_run:
        apply_run_at = last_apply_run.ended_at or last_apply_run.started_at
        apply_run_status = _status(last_apply_run.status)

    health_obj: DeviceHealth | None = None
    if apply_run_at is not None or device.last_seen_at is not None:
        seen_age_s = _age_seconds(device.last_seen_at)
        run_age_s = _age_seconds(apply_run_at)

        offline = (seen_age_s is None) or (seen_age_s > 3600)
        stale = (run_age_s is None) or (run_age_s > 1800)
        last_run_failed = bool(apply_run_status and apply_run_status.lower() != "succeeded")

        if offline:
            health_status = "offline"
            reason = "device has not checked in recently"
        elif last_run_failed:
            health_status = "warn"
            reason = "latest apply run failed"
        elif stale:
            health_status = "warn"
            reason = "stale apply"
        else:
            health_status = "ok"
            reason = None

        health_obj = DeviceHealth(
            status=health_status,
            now=now,
            last_seen_at=device.last_seen_at,
            last_run_at=apply_run_at,
            last_run_status=apply_run_status,
            last_run_kind="apply" if apply_run_at is not None else None,
            seen_age_seconds=seen_age_s,
            run_age_seconds=run_age_s,
            stale=bool(stale),
            offline=bool(offline),
            reason=reason,
        )

    last_run_lite: RunSummaryLite | None = None
    if last_run_summary is not None:
        last_run_lite = RunSummaryLite(
            id=last_run_summary.id,
            correlation_id=last_run_summary.correlation_id,
            kind=last_run_summary.summary.get("run_kind"),
            started_at=last_run_summary.started_at,
            ended_at=last_run_summary.ended_at,
            status=last_run_summary.status,
            agent_version=last_run_summary.agent_version,
            effective_policy_hash=last_run_summary.effective_policy_hash,
            summary=last_run_summary.summary or {},
        )

    device_summary = DeviceSummary(
        id=str(device.id),
        device_key=device.device_key,
        tenant_id=str(device.tenant_id) if device.tenant_id is not None else None,
        status=_status(device.status),
        deleted_at=device.deleted_at,
        deleted_reason=device.deleted_reason,
        token_revoked_at=device.token_revoked_at,
        hostname=device.hostname,
        os=device.os,
        os_version=device.os_version,
        arch=device.arch,
        agent_version=device.agent_version,
        enrolled_at=device.enrolled_at,
        last_seen_at=device.last_seen_at,
        tags=device.tags or {},
        last_run=last_run_lite,
        health=health_obj,
    )

    return DeviceDebugResponse(
        device=device_summary,
        assignments=assignments_out,
        effective_policy=effective_policy,
        last_run=last_run_summary,
        last_run_items=last_items_out,
    )


@router.get(
    "/admin/devices/{device_id}/runs",
    response_model=DeviceRunsResponse,
    dependencies=[Depends(require_admin)],
)
def list_device_runs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> DeviceRunsResponse:
    """Operator QoL: list recent runs for a device.

    This is a convenience wrapper for quickly viewing run history without
    fetching full run details.
    """

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    base = (
        select(Run)
        .where(Run.tenant_id == tenant.id)
        .where(Run.device_id == device.id, Run.tenant_id == tenant.id)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    stmt = base.order_by(desc(Run.started_at), desc(Run.id)).offset(offset).limit(limit)
    runs = list(db.scalars(stmt).all())

    items_out: list[RunRollup] = []
    for r in runs:
        summary = (r.summary or {}) if isinstance(r.summary, dict) else {}

        items_total = _summary_int(summary, "items_total", "itemsTotal")
        items_failed = _summary_int(summary, "items_failed", "itemsFailed", "failed")
        items_changed = _summary_int(summary, "items_changed", "itemsChanged")
        duration_ms = _summary_int(summary, "duration_ms", "durationMs")

        # Fallbacks for older runs that predate these summary fields.
        if duration_ms is None and r.started_at and r.ended_at:
            try:
                duration_ms = int((r.ended_at - r.started_at).total_seconds() * 1000)
            except Exception:
                duration_ms = None

        if items_total is None or items_failed is None or items_changed is None:
            # Best-effort compute from items (small limits; acceptable for admin).
            its = list(
                db.scalars(
                    select(RunItem).where(RunItem.run_id == r.id).order_by(RunItem.ordinal.asc())
                ).all()
            )
            if items_total is None:
                items_total = len(its)

            if items_changed is None:
                items_changed = sum(1 for it in its if bool(it.changed))

            if items_failed is None:

                def _it_failed(it: RunItem) -> bool:
                    try:
                        err = it.error or {}
                        if isinstance(err, dict) and err.get("type"):
                            return True

                        def _sf(v: Any) -> bool:
                            s = ("" if v is None else _status(v) or str(v)).strip().lower()
                            return s in ("fail", "failed")

                        return (
                            _sf(it.status_detect)
                            or _sf(it.status_remediate)
                            or _sf(it.status_validate)
                        )
                    except Exception:
                        return False

                items_failed = sum(1 for it in its if _it_failed(it))

        items_out.append(
            RunRollup(
                id=str(r.id),
                device_id=str(r.device_id),
                correlation_id=r.correlation_id,
                started_at=r.started_at,
                ended_at=r.ended_at,
                status=_status(r.status),
                agent_version=r.agent_version,
                effective_policy_hash=r.effective_policy_hash,
                items_total=items_total,
                items_failed=items_failed,
                items_changed=items_changed,
                duration_ms=duration_ms,
                summary=summary,
                detail_path=f"/api/v1/admin/runs/{r.id}",
            )
        )

    return DeviceRunsResponse(
        device_id=str(device.id),
        items=items_out,
        limit=limit,
        offset=offset,
        total=int(total),
    )


@router.get(
    "/admin/policies",
    response_model=PoliciesListResponse,
    dependencies=[Depends(require_admin)],
)
def list_policies(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    include_inactive: bool = Query(
        False,
        description="If true, include inactive policies in the list.",
    ),
    q: str | None = Query(
        None,
        description="Substring search on policy name/description (case-insensitive).",
    ),
) -> PoliciesListResponse:
    stmt = select(Policy).where(Policy.tenant_id == tenant.id)

    if not include_inactive:
        stmt = stmt.where(Policy.is_active.is_(True))

    qv = (q or "").strip()
    if qv:
        like = f"%{qv}%"
        stmt = stmt.where(or_(Policy.name.ilike(like), Policy.description.ilike(like)))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    rows = list(
        db.scalars(
            stmt.order_by(desc(Policy.updated_at), desc(Policy.created_at), desc(Policy.id))
            .offset(offset)
            .limit(limit)
        ).all()
    )

    return PoliciesListResponse(
        items=[
            PolicySummary(
                id=str(p.id),
                name=p.name,
                description=p.description,
                schema_version=p.schema_version,
                is_active=bool(p.is_active),
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
            for p in rows
        ],
        limit=int(limit),
        offset=int(offset),
        total=int(total),
    )


@router.get(
    "/admin/policies/{policy_id}",
    response_model=PolicyDetailResponse,
    dependencies=[Depends(require_admin)],
)
def get_policy(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    policy_id: uuid.UUID = Path(..., description="Policy UUID"),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PolicyDetailResponse:
    policy = db.scalar(select(Policy).where(Policy.id == policy_id, Policy.tenant_id == tenant.id))
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    return PolicyDetailResponse(
        id=str(policy.id),
        name=policy.name,
        description=policy.description,
        schema_version=policy.schema_version,
        is_active=bool(policy.is_active),
        created_at=policy.created_at,
        updated_at=policy.updated_at,
        document=policy.document or {},
    )


@router.post(
    "/admin/policies",
    response_model=UpsertPolicyResponse,
)
def upsert_policy(
    request: Request,
    payload: UpsertPolicyRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> UpsertPolicyResponse:
    existing = db.scalar(
        select(Policy).where(Policy.name == payload.name, Policy.tenant_id == tenant.id)
    )

    try:
        normalized_doc = validate_and_normalize_document(payload.document)
    except PolicyDocValidationError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "policy document invalid",
                "errors": [{"path": er.path, "message": er.message} for er in e.errors],
            },
        )

    # Semantic validation for software library references (offline/safe).
    from baseliner_server.services.software_library_resolution import (
        validate_policy_software_library_refs,
    )

    sw_errors, sw_warnings = validate_policy_software_library_refs(
        db, tenant_id=tenant.id, document=normalized_doc
    )
    if sw_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "policy references invalid software library items",
                "errors": sw_errors,
                "warnings": sw_warnings,
            },
        )
    script_errors, script_warnings = validate_policy_script_library_refs(
        db, tenant_id=tenant.id, document=normalized_doc
    )
    if script_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "policy references invalid script library items",
                "errors": script_errors,
                "warnings": script_warnings,
            },
        )

    created = False

    if existing:
        existing.description = payload.description
        existing.schema_version = payload.schema_version
        existing.document = normalized_doc
        existing.is_active = payload.is_active
        existing.updated_at = utcnow()
        db.add(existing)
        policy_id = str(existing.id)
    else:
        created = True
        policy = Policy(
            tenant_id=tenant.id,
            name=payload.name,
            description=payload.description,
            schema_version=payload.schema_version,
            document=normalized_doc,
            is_active=payload.is_active,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(policy)
        db.flush()
        policy_id = str(policy.id)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="policy.upsert",
        target_type="policy",
        target_id=policy_id,
        data={
            "name": payload.name,
            "is_active": bool(payload.is_active),
            "created": bool(created),
        },
    )

    db.commit()
    return UpsertPolicyResponse(policy_id=policy_id, name=payload.name, is_active=payload.is_active)


@router.get(
    "/admin/logs",
    response_model=LogsListResponse,
    dependencies=[Depends(require_admin)],
)
def list_logs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    run_id: uuid.UUID | None = Query(None),
    run_item_id: uuid.UUID | None = Query(None),
    device_id: uuid.UUID | None = Query(None),
    correlation_id: str | None = Query(None),
    level: list[str] | None = Query(None),
    q: str | None = Query(None),
    start_ts: datetime | None = Query(None),
    end_ts: datetime | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = Query(None, description="Pagination cursor from a previous response"),
) -> LogsListResponse:
    """List log events (newest first)."""

    def _parse_cursor(value: str) -> tuple[datetime, uuid.UUID]:
        try:
            ts_s, id_s = value.split("|", 1)
            ts = datetime.fromisoformat(ts_s.replace("Z", "+00:00"))
            if ts.tzinfo is not None:
                ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
            return ts, uuid.UUID(id_s)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid cursor")

    stmt = (
        select(LogEvent, Run.device_id, Run.correlation_id)
        .join(Run, Run.id == LogEvent.run_id)
        .where(LogEvent.tenant_id == tenant.id)
    )

    if run_id:
        stmt = stmt.where(LogEvent.run_id == run_id)
    if run_item_id:
        stmt = stmt.where(LogEvent.run_item_id == run_item_id)
    if device_id:
        stmt = stmt.where(Run.device_id == device_id)
    if correlation_id:
        stmt = stmt.where(Run.correlation_id == correlation_id)
    if level:
        try:
            levels = [LogLevel(level_value) for level_value in level]
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid level")
        stmt = stmt.where(LogEvent.level.in_(levels))
    if q:
        stmt = stmt.where(
            or_(
                LogEvent.message.ilike(f"%{q}%"),
                cast(LogEvent.data, Text).ilike(f"%{q}%"),
            )
        )
    if start_ts:
        stmt = stmt.where(LogEvent.ts >= start_ts)
    if end_ts:
        stmt = stmt.where(LogEvent.ts <= end_ts)

    if cursor:
        cur_ts, cur_id = _parse_cursor(cursor)
        stmt = stmt.where(
            or_(LogEvent.ts < cur_ts, and_(LogEvent.ts == cur_ts, LogEvent.id < cur_id))
        )

    stmt = stmt.order_by(desc(LogEvent.ts), desc(LogEvent.id)).limit(limit + 1)
    rows = list(db.execute(stmt).all())

    next_cursor: str | None = None
    if len(rows) > limit:
        last = rows[limit - 1][0]
        next_cursor = f"{last.ts.isoformat()}|{last.id}"
        rows = rows[:limit]

    items = [
        LogEventOut(
            id=str(log_event.id),
            ts=log_event.ts,
            level=_status(log_event.level) or "info",
            message=log_event.message,
            data=log_event.data or {},
            run_id=str(log_event.run_id),
            run_item_id=str(log_event.run_item_id) if log_event.run_item_id else None,
            device_id=str(dev_id) if dev_id else None,
            correlation_id=corr_id,
        )
        for log_event, dev_id, corr_id in rows
    ]

    return LogsListResponse(items=items, limit=limit, next_cursor=next_cursor)


@router.get(
    "/admin/logs/{log_id}",
    response_model=LogEventOut,
    dependencies=[Depends(require_admin)],
)
def get_log_event(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    log_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> LogEventOut:
    row = db.execute(
        select(LogEvent, Run.device_id, Run.correlation_id)
        .join(Run, Run.id == LogEvent.run_id)
        .where(LogEvent.id == log_id, LogEvent.tenant_id == tenant.id)
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Log event not found")

    log_event, device_id, correlation_id = row

    return LogEventOut(
        id=str(log_event.id),
        ts=log_event.ts,
        level=_status(log_event.level) or "info",
        message=log_event.message,
        data=log_event.data or {},
        run_id=str(log_event.run_id),
        run_item_id=str(log_event.run_item_id) if log_event.run_item_id else None,
        device_id=str(device_id) if device_id else None,
        correlation_id=correlation_id,
    )


@router.get(
    "/admin/logs/tail",
    dependencies=[Depends(require_admin)],
)
def tail_log_events(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    run_id: uuid.UUID | None = Query(None),
    run_item_id: uuid.UUID | None = Query(None),
    device_id: uuid.UUID | None = Query(None),
    correlation_id: str | None = Query(None),
    level: list[str] | None = Query(None),
    q: str | None = Query(None),
    start_ts: datetime | None = Query(None),
    interval_ms: int = Query(2000, ge=250, le=10000),
) -> StreamingResponse:
    """Stream log events over SSE (newest events only)."""

    cursor_ts = start_ts or utcnow()
    cursor_id = uuid.UUID(int=0)
    parsed_levels: list[LogLevel] | None = None
    if level:
        try:
            parsed_levels = [LogLevel(level_value) for level_value in level]
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid level")

    def _serialize(event: LogEventOut) -> str:
        return json.dumps(event.model_dump(), default=str)

    def _event_stream():
        nonlocal cursor_ts, cursor_id
        while True:
            stmt = (
                select(LogEvent, Run.device_id, Run.correlation_id)
                .join(Run, Run.id == LogEvent.run_id)
                .where(LogEvent.tenant_id == tenant.id)
            )

            if run_id:
                stmt = stmt.where(LogEvent.run_id == run_id)
            if run_item_id:
                stmt = stmt.where(LogEvent.run_item_id == run_item_id)
            if device_id:
                stmt = stmt.where(Run.device_id == device_id)
            if correlation_id:
                stmt = stmt.where(Run.correlation_id == correlation_id)
            if parsed_levels:
                stmt = stmt.where(LogEvent.level.in_(parsed_levels))
            if q:
                stmt = stmt.where(LogEvent.message.ilike(f"%{q}%"))

            stmt = stmt.where(
                or_(
                    LogEvent.ts > cursor_ts, and_(LogEvent.ts == cursor_ts, LogEvent.id > cursor_id)
                )
            )
            stmt = stmt.order_by(LogEvent.ts.asc(), LogEvent.id.asc()).limit(200)

            rows = list(db.execute(stmt).all())
            for log_event, dev_id, corr_id in rows:
                cursor_ts = log_event.ts
                cursor_id = log_event.id
                payload = LogEventOut(
                    id=str(log_event.id),
                    ts=log_event.ts,
                    level=_status(log_event.level) or "info",
                    message=log_event.message,
                    data=log_event.data or {},
                    run_id=str(log_event.run_id),
                    run_item_id=str(log_event.run_item_id) if log_event.run_item_id else None,
                    device_id=str(dev_id) if dev_id else None,
                    correlation_id=corr_id,
                )
                yield f"data: {_serialize(payload)}\n\n"

            time.sleep(interval_ms / 1000)

    return StreamingResponse(_event_stream(), media_type="text/event-stream")


@router.get(
    "/admin/audit",
    response_model=AuditListResponse,
    dependencies=[Depends(require_admin)],
)
def list_audit_events(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = Query(None, description="Pagination cursor from a previous response"),
    start_ts: datetime | None = Query(None),
    end_ts: datetime | None = Query(None),
    actor_type: str | None = Query(None, description="Filter by actor_type"),
    actor_id: str | None = Query(None, description="Filter by actor_id"),
    action: str | None = Query(None, description="Filter by action"),
    target_type: str | None = Query(None, description="Filter by target_type"),
    target_id: str | None = Query(None, description="Filter by target_id"),
    q: str | None = Query(
        None, description="Free-text search across action, target_id, request_path"
    ),
) -> AuditListResponse:
    """List audit events (admin actions), newest first."""

    def _parse_cursor(value: str) -> tuple[datetime, uuid.UUID]:
        try:
            ts_s, id_s = value.split("|", 1)
            # fromisoformat does not accept 'Z' directly
            ts = datetime.fromisoformat(ts_s.replace("Z", "+00:00"))
            if ts.tzinfo is not None:
                ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
            return ts, uuid.UUID(id_s)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid cursor")

    stmt = select(AuditLog).where(AuditLog.tenant_id == tenant.id)

    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_type:
        stmt = stmt.where(AuditLog.actor_type == actor_type)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)
    if target_id:
        stmt = stmt.where(AuditLog.target_id == target_id)
    if start_ts:
        stmt = stmt.where(AuditLog.ts >= start_ts)
    if end_ts:
        stmt = stmt.where(AuditLog.ts <= end_ts)
    if q:
        stmt = stmt.where(
            or_(
                AuditLog.action.ilike(f"%{q}%"),
                AuditLog.target_id.ilike(f"%{q}%"),
                AuditLog.request_path.ilike(f"%{q}%"),
                AuditLog.actor_id.ilike(f"%{q}%"),
            )
        )

    if cursor:
        cur_ts, cur_id = _parse_cursor(cursor)
        stmt = stmt.where(
            or_(AuditLog.ts < cur_ts, and_(AuditLog.ts == cur_ts, AuditLog.id < cur_id))
        )

    stmt = stmt.order_by(desc(AuditLog.ts), desc(AuditLog.id)).limit(limit + 1)

    rows = list(db.scalars(stmt).all())

    next_cursor: str | None = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = f"{last.ts.isoformat()}|{last.id}"
        rows = rows[:limit]

    items = [
        AuditEvent(
            id=str(r.id),
            ts=r.ts,
            actor_type=r.actor_type,
            actor_id=r.actor_id,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            request_method=r.request_method,
            request_path=r.request_path,
            correlation_id=r.correlation_id,
            remote_addr=r.remote_addr,
            data=r.data or {},
        )
        for r in rows
    ]

    return AuditListResponse(items=items, limit=limit, next_cursor=next_cursor)


@router.get(
    "/admin/webhooks",
    response_model=WebhookEndpointsListResponse,
    dependencies=[Depends(require_admin)],
)
def list_webhooks(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> WebhookEndpointsListResponse:
    total = (
        db.scalar(
            select(func.count())
            .select_from(WebhookEndpoint)
            .where(WebhookEndpoint.tenant_id == tenant.id)
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(WebhookEndpoint)
            .where(WebhookEndpoint.tenant_id == tenant.id)
            .order_by(WebhookEndpoint.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    items = [
        WebhookEndpointOut(
            id=str(r.id),
            name=r.name,
            url=r.url,
            is_enabled=bool(r.is_enabled),
            event_types=r.event_types or [],
            headers=r.headers or {},
            created_at=r.created_at,
            updated_at=r.updated_at,
            created_by_actor_id=r.created_by_actor_id,
        )
        for r in rows
    ]
    return WebhookEndpointsListResponse(items=items, limit=limit, offset=offset, total=int(total))


@router.post(
    "/admin/webhooks",
    response_model=WebhookEndpointCreateResponse,
    dependencies=[Depends(require_admin)],
)
def create_webhook(
    request: Request,
    payload: WebhookEndpointCreate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
) -> WebhookEndpointCreateResponse:
    endpoint, secret = create_webhook_endpoint(
        db,
        tenant_id=tenant.id,
        name=payload.name,
        url=payload.url,
        event_types=payload.event_types,
        headers=payload.headers,
        created_by_actor_id=admin_actor,
    )

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="webhook.create",
        target_type="webhook",
        target_id=str(endpoint.id),
        data={"name": endpoint.name},
    )

    db.commit()
    db.refresh(endpoint)

    return WebhookEndpointCreateResponse(
        id=str(endpoint.id),
        name=endpoint.name,
        url=endpoint.url,
        is_enabled=bool(endpoint.is_enabled),
        event_types=endpoint.event_types or [],
        headers=endpoint.headers or {},
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
        created_by_actor_id=endpoint.created_by_actor_id,
        secret=secret,
    )


@router.patch(
    "/admin/webhooks/{webhook_id}",
    response_model=WebhookEndpointOut,
    dependencies=[Depends(require_admin)],
)
def update_webhook(
    request: Request,
    payload: WebhookEndpointUpdate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    webhook_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
) -> WebhookEndpointOut:
    endpoint = db.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.tenant_id == tenant.id,
        )
    )
    if not endpoint:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")

    update_webhook_endpoint(
        endpoint,
        name=payload.name,
        url=payload.url,
        is_enabled=payload.is_enabled,
        event_types=payload.event_types,
        headers=payload.headers,
    )

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="webhook.update",
        target_type="webhook",
        target_id=str(endpoint.id),
        data={"name": endpoint.name},
    )

    db.commit()
    db.refresh(endpoint)

    return WebhookEndpointOut(
        id=str(endpoint.id),
        name=endpoint.name,
        url=endpoint.url,
        is_enabled=bool(endpoint.is_enabled),
        event_types=endpoint.event_types or [],
        headers=endpoint.headers or {},
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
        created_by_actor_id=endpoint.created_by_actor_id,
    )


@router.delete(
    "/admin/webhooks/{webhook_id}",
    dependencies=[Depends(require_admin)],
)
def delete_webhook(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    webhook_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
) -> dict[str, Any]:
    endpoint = db.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.tenant_id == tenant.id,
        )
    )
    if not endpoint:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")

    db.delete(endpoint)

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="webhook.delete",
        target_type="webhook",
        target_id=str(endpoint.id),
        data={"name": endpoint.name},
    )

    db.commit()
    return {"status": "deleted"}


@router.get(
    "/admin/webhooks/{webhook_id}/deliveries",
    response_model=WebhookDeliveriesListResponse,
    dependencies=[Depends(require_admin)],
)
def list_webhook_deliveries(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    webhook_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
) -> WebhookDeliveriesListResponse:
    endpoint = db.scalar(
        select(WebhookEndpoint.id).where(
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.tenant_id == tenant.id,
        )
    )
    if not endpoint:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")

    stmt = select(WebhookDelivery).where(WebhookDelivery.endpoint_id == webhook_id)
    if status:
        try:
            status_val = WebhookDeliveryStatus(status)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid status")
        stmt = stmt.where(WebhookDelivery.status == status_val)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(WebhookDelivery.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )

    items = [
        WebhookDeliveryOut(
            id=str(r.id),
            event_id=str(r.event_id),
            event_type=r.event_type,
            status=getattr(r.status, "value", str(r.status)),
            attempt_count=int(r.attempt_count),
            next_attempt_at=r.next_attempt_at,
            last_error=r.last_error,
            last_status_code=r.last_status_code,
            last_response_snippet=r.last_response_snippet,
            payload_hash=r.payload_hash,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return WebhookDeliveriesListResponse(items=items, limit=limit, offset=offset, total=int(total))


@router.get(
    "/admin/devices",
    response_model=DevicesListResponseWithGroup,
    dependencies=[Depends(require_admin)],
)
def list_devices(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    q: str | None = Query(None, description="Search hostname or device key."),
    device_group_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None, description="active | deleted | all"),
    sort: str | None = Query(None, description="last_seen_desc | last_seen_asc | hostname_asc"),
    include_health: bool = Query(
        False,
        description=(
            "If true, include last_run + computed health fields per device."
            " Basic last_run + health details are still included when false."
        ),
    ),
    stale_after_seconds: int = Query(
        1800,
        ge=60,
        le=60 * 60 * 24,
        description="Mark device as 'stale' if the latest apply run is older than this many seconds.",
    ),
    offline_after_seconds: int = Query(
        3600,
        ge=60,
        le=60 * 60 * 24 * 7,
        description="Mark device as 'offline' if last_seen_at is older than this many seconds.",
    ),
    include_deleted: bool = Query(
        False,
        description="If true, include soft-deleted devices in the list.",
    ),
) -> DevicesListResponse:
    from baseliner_server.schemas.admin_list import DeviceHealth, RunSummaryLite

    # We track both:
    #   - last_any_run: latest run of any kind (for general visibility)
    #   - last_apply_run: latest apply run (for health computation)
    runs_any_ranked = (
        select(
            Run.id.label("run_id"),
            Run.tenant_id.label("tenant_id"),
            Run.device_id.label("device_id"),
            Run.kind.label("kind"),
            Run.started_at.label("started_at"),
            Run.ended_at.label("ended_at"),
            Run.status.label("status"),
            Run.agent_version.label("agent_version"),
            Run.correlation_id.label("correlation_id"),
            Run.effective_policy_hash.label("effective_policy_hash"),
            Run.summary.label("summary"),
            func.row_number()
            .over(partition_by=Run.device_id, order_by=(Run.started_at.desc(), Run.id.desc()))
            .label("rn"),
        ).where(Run.tenant_id == tenant.id)
    ).subquery()

    runs_apply_ranked = (
        select(
            Run.id.label("apply_run_id"),
            Run.tenant_id.label("apply_tenant_id"),
            Run.device_id.label("apply_device_id"),
            Run.kind.label("apply_kind"),
            Run.started_at.label("apply_started_at"),
            Run.ended_at.label("apply_ended_at"),
            Run.status.label("apply_status"),
            func.row_number()
            .over(partition_by=Run.device_id, order_by=(Run.started_at.desc(), Run.id.desc()))
            .label("apply_rn"),
        ).where(and_(Run.tenant_id == tenant.id, Run.kind == "apply"))
    ).subquery()

    stmt = select(Device, runs_any_ranked, runs_apply_ranked).where(Device.tenant_id == tenant.id)
    if status:
        normalized_status = status.strip().lower()
        if normalized_status == "deleted":
            stmt = stmt.where(Device.status == DeviceStatus.deleted)
        elif normalized_status == "active":
            stmt = stmt.where(Device.status != DeviceStatus.deleted)
    elif not include_deleted:
        stmt = stmt.where(Device.status != DeviceStatus.deleted)

    if q:
        needle = f"%{q.strip()}%"
        if needle != "%%":
            stmt = stmt.where(or_(Device.hostname.ilike(needle), Device.device_key.ilike(needle)))

    if device_group_id:
        stmt = stmt.where(
            select(DeviceGroupMembership.device_id)
            .where(
                and_(
                    DeviceGroupMembership.tenant_id == tenant.id,
                    DeviceGroupMembership.group_id == device_group_id,
                    DeviceGroupMembership.device_id == Device.id,
                    DeviceGroupMembership.matched.is_(True),
                )
            )
            .exists()
        )

    sort_key = (sort or "last_seen_desc").strip().lower()
    if sort_key == "last_seen_asc":
        order_by = [nullslast(asc(Device.last_seen_at)), desc(Device.enrolled_at)]
    elif sort_key == "hostname_asc":
        order_by = [
            nullslast(asc(Device.hostname)),
            desc(Device.last_seen_at),
            desc(Device.enrolled_at),
        ]
    else:
        order_by = [nullslast(desc(Device.last_seen_at)), desc(Device.enrolled_at)]

    stmt = (
        stmt.outerjoin(
            runs_any_ranked,
            (runs_any_ranked.c.device_id == Device.id) & (runs_any_ranked.c.rn == 1),
        )
        .outerjoin(
            runs_apply_ranked,
            (runs_apply_ranked.c.apply_device_id == Device.id)
            & (runs_apply_ranked.c.apply_rn == 1),
        )
        .order_by(*order_by)
        .offset(offset)
        .limit(limit)
    )

    rows = db.execute(stmt).all()

    # Map device_id -> list of active device group names (oldest first)
    device_ids = [row[0].id for row in rows]
    device_groups_by_device_id: dict[uuid.UUID, list[str]] = {}
    if device_ids:
        grp_stmt = (
            select(DeviceGroupMembership.device_id, DeviceGroup.name)
            .join(DeviceGroup, DeviceGroup.id == DeviceGroupMembership.group_id)
            .where(
                and_(
                    DeviceGroupMembership.tenant_id == tenant.id,
                    DeviceGroupMembership.device_id.in_(device_ids),
                    DeviceGroupMembership.matched.is_(True),
                    DeviceGroup.is_active.is_(True),
                )
            )
            .order_by(DeviceGroupMembership.created_at.asc())
        )
        for device_id, group_name in db.execute(grp_stmt).all():
            device_groups_by_device_id.setdefault(device_id, []).append(group_name)

    # NOTE: sqlite/postgres datetime handling can yield a mix of naive + tz-aware
    # datetimes depending on driver + column configuration. Always normalize to
    # UTC-aware datetimes before subtracting, otherwise Python raises:
    #   TypeError: can't subtract offset-naive and offset-aware datetimes
    now = datetime.now(timezone.utc)

    def _age_seconds(then: datetime | None) -> int | None:
        if not then:
            return None
        t = then
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        else:
            t = t.astimezone(timezone.utc)
        return int((now - t).total_seconds())

    items_out: list[DeviceSummaryWithGroup] = []
    for row in rows:
        d: Device = row[0]
        group_names = device_groups_by_device_id.get(d.id, [])
        m = row._mapping  # labeled columns from runs_ranked live here

        any_run_id = m.get("run_id")
        last_run_obj: RunSummaryLite | None = None

        if any_run_id is not None:
            started_at = m.get("started_at")
            ended_at = m.get("ended_at")

            last_run_obj = RunSummaryLite(
                id=str(any_run_id),
                correlation_id=m.get("correlation_id"),
                kind=_status(m.get("kind")),
                started_at=started_at,
                ended_at=ended_at,
                status=_status(m.get("status")),
                agent_version=m.get("agent_version"),
                effective_policy_hash=m.get("effective_policy_hash"),
                summary=(m.get("summary") or {}),
            )

        health_obj: DeviceHealth | None = None

        # Provide basic health insight even when include_health=False so clients
        # consistently receive last_run + health metadata.
        # Health is computed from the latest *apply* run (not heartbeat), so
        # frequent heartbeats do not mask stale policy application.
        apply_started_at: datetime | None = m.get("apply_started_at")
        apply_ended_at: datetime | None = m.get("apply_ended_at")
        apply_run_at: datetime | None = apply_ended_at or apply_started_at
        apply_run_status: str | None = _status(m.get("apply_status"))

        if include_health or apply_run_at is not None or d.last_seen_at is not None:
            seen_age_s = _age_seconds(d.last_seen_at)
            run_age_s = _age_seconds(apply_run_at)

            offline = (seen_age_s is None) or (seen_age_s > int(offline_after_seconds))
            stale = (run_age_s is None) or (run_age_s > int(stale_after_seconds))
            last_run_failed = bool(apply_run_status and apply_run_status.lower() != "succeeded")

            if offline:
                health_status = "offline"
                reason = "device has not checked in recently"
            elif last_run_failed:
                health_status = "warn"
                reason = "latest apply run failed"
            elif stale:
                health_status = "warn"
                reason = "stale apply"
            else:
                health_status = "ok"
                reason = None

            health_obj = DeviceHealth(
                status=health_status,
                now=now,
                last_seen_at=d.last_seen_at,
                last_run_at=apply_run_at,
                last_run_status=apply_run_status,
                last_run_kind="apply" if apply_run_at is not None else None,
                seen_age_seconds=seen_age_s,
                run_age_seconds=run_age_s,
                stale=bool(stale),
                offline=bool(offline),
                reason=reason,
            )

        items_out.append(
            DeviceSummaryWithGroup(
                id=str(d.id),
                device_key=d.device_key,
                tenant_id=str(d.tenant_id) if d.tenant_id is not None else None,
                status=_status(d.status),
                deleted_at=d.deleted_at,
                deleted_reason=d.deleted_reason,
                token_revoked_at=d.token_revoked_at,
                hostname=d.hostname,
                os=d.os,
                os_version=d.os_version,
                arch=d.arch,
                agent_version=d.agent_version,
                enrolled_at=d.enrolled_at,
                last_seen_at=d.last_seen_at,
                tags=d.tags or {},
                device_group_name=(group_names[0] if group_names else None),
                device_group_names=group_names,
                last_run=last_run_obj,
                health=health_obj,
            )
        )

    return DevicesListResponseWithGroup(items=items_out, limit=limit, offset=offset)


@router.get("/admin/runs", response_model=RunsListResponse, dependencies=[Depends(require_admin)])
def list_runs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    device_id: uuid.UUID | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> RunsListResponse:
    base = select(Run).where(Run.tenant_id == tenant.id)
    if device_id:
        base = base.where(Run.device_id == device_id)

    log_counts = (
        select(LogEvent.run_id, func.count().label("logs_count"))
        .where(LogEvent.tenant_id == tenant.id)
        .group_by(LogEvent.run_id)
        .subquery()
    )

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    stmt = (
        select(Run, log_counts.c.logs_count)
        .select_from(Run)
        .outerjoin(log_counts, log_counts.c.run_id == Run.id)
        .where(Run.tenant_id == tenant.id)
    )
    if device_id:
        stmt = stmt.where(Run.device_id == device_id)
    stmt = stmt.order_by(desc(Run.started_at)).offset(offset).limit(limit)
    rows = list(db.execute(stmt).all())

    return RunsListResponse(
        items=[
            RunSummary(
                id=str(r.id),
                device_id=str(r.device_id),
                kind=_status(r.kind),
                correlation_id=r.correlation_id,
                started_at=r.started_at,
                ended_at=r.ended_at,
                status=_status(r.status),
                agent_version=r.agent_version,
                summary=r.summary or {},
                policy_snapshot=r.policy_snapshot or {},
                logs_count=int(logs_count) if logs_count is not None else None,
            )
            for r, logs_count in rows
        ],
        limit=limit,
        offset=offset,
        total=int(total),
    )


@router.get(
    "/admin/runs/{run_id}",
    response_model=RunDetailResponse,
    dependencies=[Depends(require_admin)],
)
def get_run_detail(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RunDetailResponse:
    run = db.scalar(select(Run).where(Run.id == run_id, Run.tenant_id == tenant.id))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    items = list(
        db.scalars(
            select(RunItem)
            .where(RunItem.run_id == run.id, RunItem.tenant_id == tenant.id)
            .order_by(RunItem.ordinal.asc())
        ).all()
    )
    logs = list(
        db.scalars(
            select(LogEvent)
            .where(LogEvent.run_id == run.id, LogEvent.tenant_id == tenant.id)
            .order_by(LogEvent.ts.asc())
        ).all()
    )

    return RunDetailResponse(
        id=str(run.id),
        device_id=str(run.device_id),
        kind=_status(run.kind),
        correlation_id=run.correlation_id,
        started_at=run.started_at,
        ended_at=run.ended_at,
        status=_status(run.status) or "unknown",
        agent_version=run.agent_version,
        summary=run.summary or {},
        policy_snapshot=run.policy_snapshot or {},
        items=[
            RunItemDetail(
                id=str(i.id),
                ordinal=i.ordinal,
                resource_type=i.resource_type,
                resource_id=i.resource_id,
                name=i.name,
                compliant_before=i.compliant_before,
                compliant_after=i.compliant_after,
                changed=i.changed,
                reboot_required=i.reboot_required,
                status_detect=_status(i.status_detect) or "unknown",
                status_remediate=_status(i.status_remediate) or "unknown",
                status_validate=_status(i.status_validate) or "unknown",
                started_at=i.started_at,
                ended_at=i.ended_at,
                evidence=i.evidence or {},
                error=i.error or {},
            )
            for i in items
        ],
        logs=[
            LogEventDetail(
                id=str(log_event.id),
                ts=log_event.ts,
                level=_status(log_event.level) or "info",
                message=log_event.message,
                data=log_event.data or {},
                run_item_id=str(log_event.run_item_id) if log_event.run_item_id else None,
            )
            for log_event in logs
        ],
    )


@router.get(
    "/admin/runs/{run_id}/evidence.json",
    response_model=EvidencePayload,
    dependencies=[Depends(require_admin)],
)
def get_run_evidence_json(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> EvidencePayload:
    run = db.scalar(select(Run.id).where(Run.id == run_id, Run.tenant_id == tenant.id))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    base_url = str(request.base_url).rstrip("/") if request is not None else None
    payload = build_evidence_payload(db, run_id=str(run_id), base_url=base_url)
    return EvidencePayload.model_validate(payload)


@router.get(
    "/admin/runs/{run_id}/evidence.txt",
    dependencies=[Depends(require_admin)],
)
def get_run_evidence_text(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    run = db.scalar(select(Run.id).where(Run.id == run_id, Run.tenant_id == tenant.id))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    base_url = str(request.base_url).rstrip("/") if request is not None else None
    payload = build_evidence_payload(db, run_id=str(run_id), base_url=base_url)
    text = render_evidence_text(payload)
    return Response(content=text, media_type="text/plain")


@router.post(
    "/admin/compile",
    dependencies=[Depends(require_admin)],
)
def compile_policy_for_device(
    device_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> dict[str, Any]:
    """
    Debug endpoint: compile effective policy snapshot for a device.

    Called like:
      POST /api/v1/admin/compile?device_id=<uuid>
    """
    dev = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not dev:
        raise HTTPException(status_code=404, detail="Device not found")

    snap = compile_effective_policy(db, dev)
    return {"device_id": str(dev.id), "mode": snap.mode, "policy": snap.policy, "meta": snap.meta}


def _chunked(seq: list[Any], size: int) -> list[list[Any]]:
    if size <= 0:
        return [seq]
    return [seq[i : i + size] for i in range(0, len(seq), size)]


@router.post(
    "/admin/maintenance/prune",
    response_model=PruneResponse,
)
def prune_runs(
    request: Request,
    payload: PruneRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PruneResponse:
    """Prune old run data to keep the database bounded.

    Rules:
      - keep runs newer than keep_days
      - keep at most keep_runs_per_device most-recent runs per device
      - delete in order: log_events -> run_items -> runs

    Use dry_run=true to see counts without deleting.
    """

    if payload.keep_days < 0:
        raise HTTPException(status_code=400, detail="keep_days must be >= 0")
    if payload.keep_runs_per_device < 0:
        raise HTTPException(status_code=400, detail="keep_runs_per_device must be >= 0")

    cutoff = utcnow() - timedelta(days=int(payload.keep_days))

    ranked = (
        select(
            Run.id.label("run_id"),
            Run.tenant_id.label("tenant_id"),
            Run.device_id.label("device_id"),
            Run.started_at.label("started_at"),
            func.row_number()
            .over(
                partition_by=Run.device_id,
                order_by=(Run.started_at.desc(), Run.id.desc()),
            )
            .label("rn"),
        ).where(Run.tenant_id == tenant.id)
    ).subquery()

    # rank condition: delete anything beyond the per-device keep limit.
    if int(payload.keep_runs_per_device) > 0:
        cond_rank = ranked.c.rn > int(payload.keep_runs_per_device)
    else:
        # keep_runs_per_device == 0 => delete all runs (subject to keep_days if keep_days>0)
        cond_rank = ranked.c.rn >= 1

    # age condition: delete anything older than cutoff (disabled if keep_days == 0)
    cond_age = ranked.c.started_at < cutoff if int(payload.keep_days) > 0 else False

    where_clause = cond_rank if cond_age is False else (cond_rank | cond_age)

    run_ids = [r[0] for r in db.execute(select(ranked.c.run_id).where(where_clause)).all()]

    runs_targeted = len(run_ids)

    counts_runs = runs_targeted
    counts_items = 0
    counts_logs = 0

    if run_ids:
        counts_items = int(
            db.scalar(
                select(func.count())
                .select_from(RunItem)
                .where(RunItem.run_id.in_(run_ids), RunItem.tenant_id == tenant.id)
            )
            or 0
        )
        counts_logs = int(
            db.scalar(
                select(func.count())
                .select_from(LogEvent)
                .where(LogEvent.run_id.in_(run_ids), LogEvent.tenant_id == tenant.id)
            )
            or 0
        )

    if payload.dry_run:
        emit_admin_audit(
            db,
            request,
            actor_id=admin_actor,
            action="maintenance.prune",
            data={
                "dry_run": True,
                "keep_days": int(payload.keep_days),
                "keep_runs_per_device": int(payload.keep_runs_per_device),
                "runs_targeted": int(runs_targeted),
                "counts": {
                    "runs": int(counts_runs),
                    "run_items": int(counts_items),
                    "log_events": int(counts_logs),
                },
            },
        )
        db.commit()
        return PruneResponse(
            dry_run=True,
            keep_days=int(payload.keep_days),
            keep_runs_per_device=int(payload.keep_runs_per_device),
            cutoff=cutoff,
            runs_targeted=runs_targeted,
            counts=PruneCounts(runs=counts_runs, run_items=counts_items, log_events=counts_logs),
            notes={"mode": "dry_run"},
        )

    deleted_logs = 0
    deleted_items = 0
    deleted_runs = 0

    for chunk in _chunked(run_ids, int(payload.batch_size)):
        if not chunk:
            continue

        deleted_logs += int(
            db.query(LogEvent)
            .filter(LogEvent.run_id.in_(chunk), LogEvent.tenant_id == tenant.id)
            .delete(synchronize_session=False)
            or 0
        )
        deleted_items += int(
            db.query(RunItem)
            .filter(RunItem.run_id.in_(chunk), RunItem.tenant_id == tenant.id)
            .delete(synchronize_session=False)
            or 0
        )
        deleted_runs += int(
            db.query(Run)
            .filter(Run.id.in_(chunk), Run.tenant_id == tenant.id)
            .delete(synchronize_session=False)
            or 0
        )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="maintenance.prune",
        data={
            "dry_run": False,
            "keep_days": int(payload.keep_days),
            "keep_runs_per_device": int(payload.keep_runs_per_device),
            "runs_targeted": int(runs_targeted),
            "counts": {
                "runs": int(deleted_runs),
                "run_items": int(deleted_items),
                "log_events": int(deleted_logs),
            },
        },
    )

    db.commit()

    return PruneResponse(
        dry_run=False,
        keep_days=int(payload.keep_days),
        keep_runs_per_device=int(payload.keep_runs_per_device),
        cutoff=cutoff,
        runs_targeted=runs_targeted,
        counts=PruneCounts(runs=deleted_runs, run_items=deleted_items, log_events=deleted_logs),
        notes={"mode": "deleted"},
    )


@router.get("/admin/whoami", response_model=WhoAmIResponse)
def whoami(
    request: Request,
    principal: AdminPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> WhoAmIResponse:
    ctx = get_tenant_context(request)
    requested = getattr(request.state, "requested_tenant_id", None)
    effective = str(getattr(request.state, "effective_tenant_id", ctx.id))
    mismatch = bool(getattr(request.state, "tenant_mismatch", False))

    # For older flows (e.g. unit tests) that don't set request.state fields, compute mismatch conservatively.
    if requested and not mismatch:
        mismatch = requested != effective

    tenant_name = None
    tenant_uuid = None
    try:
        tenant_uuid = uuid.UUID(effective)
    except ValueError:
        tenant_uuid = None
    if tenant_uuid is not None:
        tenant = db.get(Tenant, tenant_uuid)
        if tenant is not None:
            tenant_name = tenant.name

    # Fallback if tenant not found
    if tenant_name is None and principal.admin_key and principal.admin_key.tenant_id:
        fallback_tenant = db.get(Tenant, principal.admin_key.tenant_id)
        if fallback_tenant is not None:
            tenant_name = fallback_tenant.name

    admin_key_response = None
    oidc_admin_response = None

    if principal.admin_key:
        admin_key_response = {
            "id": str(principal.admin_key.id),
            "tenant_id": str(principal.admin_key.tenant_id),
            "scope": principal.admin_key.scope,
            "created_at": principal.admin_key.created_at,
            "revoked_at": principal.admin_key.revoked_at,
            "note": principal.admin_key.note,
        }
    elif principal.user_id:
        # OIDC superadmin
        oidc_admin_response = {
            "user_id": str(principal.user_id),
            "email": principal.user_email,
            "display_name": principal.user_display_name,
        }

    return WhoAmIResponse(
        tenant_id=effective,
        effective_tenant_id=effective,
        requested_tenant_id=requested,
        tenant_mismatch=mismatch,
        tenant={"id": effective, "name": tenant_name},
        admin_key=admin_key_response,
        oidc_admin=oidc_admin_response,
    )
