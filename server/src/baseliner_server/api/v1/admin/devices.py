from __future__ import annotations

import asyncio
import io
import json
import secrets
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path as FilePath
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import Text, and_, asc, cast, desc, func, nullslast, or_, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from baseliner_server.api.deps import (
    _enforce_tenant_active,
    _get_tenant,
    get_admin_key,
    get_admin_tenant_context,
    get_db,
    get_principal,
    get_scoped_session,
    hash_token,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.config import settings
from baseliner_server.core.crypto import encrypt_secret
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.scopes import require_scope
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    Device,
    DeviceAuthToken,
    DeviceCommand,
    DeviceCommandEvent,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroup,
    DeviceGroupFieldIndex,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
    DeviceStatus,
    EnrollToken,
    IncidentAction,
    IncidentRecord,
    LogEvent,
    LogLevel,
    PolicyAssignment,
    Run,
    RunItem,
    Tenant,
)
from baseliner_server.dynamic_groups.evaluator import EvaluationError
from baseliner_server.dynamic_groups.services import (
    evaluate_device_event,
    explain_membership,
    preview_group,
    recompute_group,
    refresh_group_field_index,
)
from baseliner_server.observability.metrics import (
    record_admin_log_stream_event,
    record_admin_log_stream_session,
    set_device_command_oldest_pending_age_seconds,
    set_device_command_queue_depth,
)
from baseliner_server.schemas.admin import (
    CreateAgentInstallerRequest,
    CreateEnrollTokenRequest,
    CreateEnrollTokenResponse,
    DeactivateDeviceResponse,
    DeleteDeviceResponse,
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
    DeviceGroupRecomputeStatusOut,
    DeviceGroupUpdateRequest,
    DeviceLifecycleRequest,
    DeviceTokensListResponse,
    EnrollTokensListResponse,
    EnrollTokenSummary,
    PolicyAssignmentDebugOut,
    ReactivateDeviceResponse,
    RestoreDeviceResponse,
    RevokeDeviceTokenResponse,
    RevokeEnrollTokenRequest,
    RevokeEnrollTokenResponse,
    RotateDeviceTokenResponse,
    RotateEnrollTokenSecretResponse,
    RunDebugSummary,
    ScheduleTokenRotationResponse,
)
from baseliner_server.schemas.admin_list import DevicesListResponse, DeviceSummary
from baseliner_server.schemas.device_commands import (
    DeviceCommandEventListResponse,
    DeviceCommandEventRecord,
    DeviceCommandListResponse,
    DeviceCommandQueueTelemetry,
    DeviceCommandRecord,
    EnqueueDeviceCommandRequest,
)
from baseliner_server.schemas.device_runs import DeviceRunsResponse, RunRollup
from baseliner_server.schemas.logs import LogEventOut, LogsListResponse
from baseliner_server.schemas.policy import EffectivePolicyResponse
from baseliner_server.schemas.run_detail import RunItemDetail
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.device_capabilities import (
    device_supported_resource_types,
    extract_policy_resource_types,
)
from baseliner_server.services.device_command_side_effects import (
    sanitize_rotate_token_payload,
)
from baseliner_server.services.device_commands import append_command_event, command_progress_state
from baseliner_server.services.device_tokens import revoke_device_tokens, rotate_device_token
from baseliner_server.services.incidents import list_incidents
from baseliner_server.services.log_streams import LogTailStreamLimitExceeded, LogTailStreamRegistry
from baseliner_server.services.operator_assignments import (
    annotate_workflow_assignee,
    list_tenant_member_identities,
)
from baseliner_server.services.policy_compiler import compile_effective_policy
from baseliner_server.services.script_library import (
    resolve_visible_script_library_item,
    resolved_script_content,
)
from baseliner_server.services.updates import (
    clean_update_terminal_output,
    is_update_command,
    sanitize_update_command_data,
    sanitize_update_command_json_text,
)

from ._common import (
    _audit_actor,
    _device_group_memberships,
    _get_device_group_or_404,
    _get_tenant_or_404,
    _invalidate_device_policies,
    _ordered_device_assignments,
    _status,
    _summary_int,
)


class DeviceSummaryWithGroup(DeviceSummary):
    """DeviceSummary plus device group info for the Devices list page."""

    device_group_name: str | None = None
    device_group_names: list[str] = Field(default_factory=list)


class DevicesListResponseWithGroup(DevicesListResponse):
    items: list[DeviceSummaryWithGroup]


def _build_device_response_items(
    db: TenantScopedSession,
    *,
    tenant: TenantContext,
    admin_actor: str,
    device_id: uuid.UUID,
) -> list[dict[str, Any]]:
    payload = list_incidents(
        db,
        tenant_id=tenant.id,
        window="7d",
        status="all",
        severity="all",
        assignee="all",
        silenced="all",
        search="",
        sort="priority_desc",
        limit=50,
        offset=0,
        current_actor=admin_actor,
    )
    items = [
        item
        for item in list(payload.get("items") or [])
        if str((item.get("entity") or {}).get("device_id") or "") == str(device_id)
    ]
    assignee_ids = {
        str((item.get("workflow") or {}).get("assignee") or "").strip()
        for item in items
        if str((item.get("workflow") or {}).get("assignee") or "").strip()
    }
    identities = list_tenant_member_identities(
        db, tenant_id=tenant.id, user_ids=assignee_ids or None
    )
    out: list[dict[str, Any]] = []
    for item in items[:8]:
        workflow = annotate_workflow_assignee(
            dict(item.get("workflow") or {}), identities=identities
        )
        entity = dict(item.get("entity") or {})
        out.append(
            {
                "response_id": str(item.get("incident_id") or item.get("incident_key") or ""),
                "incident_id": str(item.get("incident_id") or item.get("incident_key") or ""),
                "title": str(item.get("title") or ""),
                "detail": str(item.get("detail") or ""),
                "severity": str(item.get("severity") or "Info"),
                "status": str(workflow.get("status") or "open"),
                "assignee": workflow.get("assignee"),
                "assignee_user_id": workflow.get("assignee_user_id"),
                "assignee_display_name": workflow.get("assignee_display_name"),
                "assignee_email": workflow.get("assignee_email"),
                "device_id": entity.get("device_id"),
                "hostname": entity.get("hostname"),
                "route": f"/incident-center?incidentId={item.get('incident_id') or item.get('incident_key')}",
                "updated_at": workflow.get("last_action_at")
                or (item.get("evidence") or {}).get("event_ts"),
            }
        )
    return out


router = APIRouter(tags=["admin"])


# ---------------------------------------------------------------------------
# Enroll token + installer helpers
# ---------------------------------------------------------------------------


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
    repo_root = FilePath(__file__).resolve().parents[6]
    candidate_paths = [
        repo_root / "agent" / "packaging" / "Install-BaselinerAgent.ps1",
        repo_root / "tmp" / "intune-src" / "Install-BaselinerAgent.ps1",
    ]
    for installer_path in candidate_paths:
        if installer_path.is_file():
            return installer_path.read_text(encoding="utf-8")

    raise HTTPException(
        status_code=500,
        detail=(
            "Installer script not found on server filesystem. "
            f"Checked: {', '.join(str(path) for path in candidate_paths)}"
        ),
    )


def _resolve_installer_payload_dir() -> FilePath:
    payload_dir_cfg = settings.agent_installer_payload_dir.strip()
    if not payload_dir_cfg:
        raise HTTPException(
            status_code=500,
            detail="Installer payload directory is not configured",
        )

    repo_root = FilePath(__file__).resolve().parents[6]
    payload_dir = FilePath(payload_dir_cfg).expanduser()
    if not payload_dir.is_absolute():
        payload_dir = (repo_root / payload_dir).resolve()
    else:
        payload_dir = payload_dir.resolve()

    if not payload_dir.exists() or not payload_dir.is_dir():
        raise HTTPException(
            status_code=500,
            detail=f"Installer payload directory is missing: {payload_dir}",
        )
    return payload_dir


def _add_installer_payload_files(bundle: zipfile.ZipFile) -> None:
    payload_dir = _resolve_installer_payload_dir()
    payload_root = payload_dir.resolve()

    max_payload_bytes = int(settings.agent_installer_payload_max_bytes)
    if max_payload_bytes < 1:
        raise HTTPException(
            status_code=500,
            detail="Invalid AGENT_INSTALLER_PAYLOAD_MAX_BYTES configuration",
        )

    excluded_file_names = {
        "install-baselineragent.ps1",
        "uninstall-baselineragent.ps1",
        "readme.md",
    }
    total_bytes = 0
    has_agent_exe = False

    payload_files = [
        path for path in payload_root.rglob("*") if path.is_file() and not path.is_symlink()
    ]
    for payload_file in sorted(payload_files):
        resolved_file = payload_file.resolve()
        try:
            relative_path = resolved_file.relative_to(payload_root).as_posix()
        except ValueError:
            continue

        if not relative_path or FilePath(relative_path).name.lower() in excluded_file_names:
            continue

        file_size = resolved_file.stat().st_size
        total_bytes += file_size
        if total_bytes > max_payload_bytes:
            raise HTTPException(
                status_code=500,
                detail=(
                    "Installer payload is too large for configured maximum "
                    f"({max_payload_bytes} bytes)"
                ),
            )

        if relative_path.lower().endswith("baseliner-agent.exe"):
            has_agent_exe = True

        bundle.write(resolved_file, arcname=f"agent/{relative_path}")

    if not has_agent_exe:
        raise HTTPException(
            status_code=500,
            detail=f"Installer payload directory does not contain baseliner-agent.exe: {payload_root}",
        )


def _render_install_wrapper() -> str:
    return (
        '$ErrorActionPreference = "Stop"\n'
        "$PSScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path\n"
        '$Installer = Join-Path $PSScriptRoot "agent\\Install-BaselinerAgent.ps1"\n'
        '$Config = Join-Path $PSScriptRoot "agent.toml"\n'
        "\n"
        "function Get-TomlValue([string]$Path, [string]$Key) {\n"
        "  foreach ($line in Get-Content -LiteralPath $Path) {\n"
        "    $pattern = '^\\s*' + [Regex]::Escape($Key) + '\\s*=\\s*\"([^\"]*)\"'\n"
        "    if ($line -match $pattern) { return $Matches[1] }\n"
        "  }\n"
        '  return ""\n'
        "}\n"
        "\n"
        '$ServerUrl = Get-TomlValue -Path $Config -Key "server_url"\n'
        '$TenantId = Get-TomlValue -Path $Config -Key "tenant_id"\n'
        '$EnrollToken = Get-TomlValue -Path $Config -Key "enroll_token"\n'
        '$BulkTokenId = Get-TomlValue -Path $Config -Key "bulk_token_id"\n'
        '$BulkSecret = Get-TomlValue -Path $Config -Key "bulk_secret"\n'
        '$DeviceKey = Get-TomlValue -Path $Config -Key "device_key"\n'
        '$InstallTags = Get-TomlValue -Path $Config -Key "install_tags"\n'
        '$Args = @("-ServerUrl", $ServerUrl)\n'
        'if ($TenantId) { $Args += @("-TenantId", $TenantId) }\n'
        'if ($DeviceKey) { $Args += @("-DeviceKey", $DeviceKey) }\n'
        'if ($InstallTags) { $Args += @("-Tags", $InstallTags) }\n'
        "if ($BulkTokenId -and $BulkSecret) {\n"
        '  $Args += @("-BulkTokenId", $BulkTokenId, "-BulkSecret", $BulkSecret)\n'
        "} elseif ($EnrollToken) {\n"
        '  $Args += @("-EnrollToken", $EnrollToken)\n'
        "} else {\n"
        '  throw "agent.toml must contain enroll_token or bulk_token_id + bulk_secret."\n'
        "}\n"
        "& $Installer @Args\n"
    )


def _render_agent_toml(
    payload: CreateAgentInstallerRequest,
    *,
    server_url: str,
    tenant_id: uuid.UUID,
    token_kind: str,
    token_id: uuid.UUID,
    enroll_token: str,
    bulk_secret: str | None,
) -> str:
    escaped_server_url = server_url.replace("\\", "\\\\").replace('"', '\\"')
    lines = [
        f'server_url = "{escaped_server_url}"',
        f'tenant_id = "{tenant_id}"',
    ]
    if token_kind == "bulk":
        if not bulk_secret:
            raise HTTPException(status_code=500, detail="Bulk installer payload missing secret")
        lines.append(f'bulk_token_id = "{token_id}"')
        lines.append(f'bulk_secret = "{bulk_secret}"')
    else:
        lines.append(f'enroll_token = "{enroll_token}"')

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
        lines.append(f'install_tags = "{",".join(payload.tags)}"')
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Device groups (static groups + memberships)
# ---------------------------------------------------------------------------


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
    if group.integration_managed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Integration-managed device groups cannot be manually managed",
        )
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
    if group.integration_managed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Integration-managed device groups cannot be manually managed",
        )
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
    integration_managed: bool | None = Query(None),
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupListResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)

    stmt = select(DeviceGroup).where(DeviceGroup.tenant_id == tenant.id)
    if membership_mode in {"static", "dynamic"}:
        stmt = stmt.where(DeviceGroup.membership_mode == DeviceGroupMembershipMode(membership_mode))
    if integration_managed is not None:
        stmt = stmt.where(DeviceGroup.integration_managed.is_(bool(integration_managed)))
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
    if group.integration_managed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Integration-managed device groups are read-only",
        )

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
    response_model=None,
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


@router.get(
    "/admin/tenants/{tenant_id}/device-groups/recompute-status",
    response_model=DeviceGroupRecomputeStatusOut,
)
def dynamic_group_recompute_status(
    tenant_id: uuid.UUID,
    db: Session = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> DeviceGroupRecomputeStatusOut:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    now = utcnow()
    interval_seconds = max(60, int(settings.dynamic_group_recompute_interval_seconds))
    cutoff = now - timedelta(seconds=interval_seconds)
    total_dynamic = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceGroup)
            .where(
                DeviceGroup.tenant_id == tenant.id,
                DeviceGroup.membership_mode == DeviceGroupMembershipMode.dynamic,
                DeviceGroup.active.is_(True),
            )
        )
        or 0
    )
    stale_dynamic = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceGroup)
            .where(
                DeviceGroup.tenant_id == tenant.id,
                DeviceGroup.membership_mode == DeviceGroupMembershipMode.dynamic,
                DeviceGroup.active.is_(True),
                or_(
                    DeviceGroup.last_evaluated_at.is_(None),
                    DeviceGroup.last_evaluated_at < cutoff,
                ),
            )
        )
        or 0
    )
    oldest_last_evaluated_at = db.scalar(
        select(func.min(DeviceGroup.last_evaluated_at)).where(
            DeviceGroup.tenant_id == tenant.id,
            DeviceGroup.membership_mode == DeviceGroupMembershipMode.dynamic,
            DeviceGroup.active.is_(True),
        )
    )
    return DeviceGroupRecomputeStatusOut(
        total_dynamic=total_dynamic,
        stale_dynamic=stale_dynamic,
        oldest_last_evaluated_at=oldest_last_evaluated_at,
        recompute_interval_seconds=interval_seconds,
    )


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
    if include_output and is_update_command(row):
        output = sanitize_update_command_json_text(output)
        error = clean_update_terminal_output(error) or None
    output = _truncate_text(output, limit_bytes=truncate_bytes)
    error = _truncate_text(error, limit_bytes=truncate_bytes)

    payload_obj = dict(row.payload) if isinstance(row.payload, dict) else {}
    if row.type == DeviceCommandType.rotate_token:
        payload_obj = sanitize_rotate_token_payload(payload_obj)

    return DeviceCommandRecord(
        id=row.id,
        tenant_id=row.tenant_id,
        device_id=row.device_id,
        type=row.type.value,
        payload=payload_obj,
        priority=int(row.priority or 100),
        status=row.status.value,
        created_at=row.created_at,
        expires_at=row.expires_at,
        leased_at=row.leased_at,
        lease_expires_at=row.lease_expires_at,
        leased_by_device_id=row.leased_by_device_id,
        completed_at=row.completed_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        last_progress_at=row.last_progress_at,
        last_progress_message=row.last_progress_message,
        progress_state=command_progress_state(row),
        output=output,
        error=error,
    )


def _queue_telemetry(db: Session, *, tenant_id: uuid.UUID) -> DeviceCommandQueueTelemetry:
    def _as_utc_naive(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    now = utcnow()
    pending_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceCommand)
            .where(
                DeviceCommand.tenant_id == tenant_id,
                DeviceCommand.status == DeviceCommandStatus.pending,
                or_(DeviceCommand.expires_at.is_(None), DeviceCommand.expires_at > now),
            )
        )
        or 0
    )
    leased_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceCommand)
            .where(
                DeviceCommand.tenant_id == tenant_id,
                DeviceCommand.status == DeviceCommandStatus.leased,
                or_(DeviceCommand.lease_expires_at.is_(None), DeviceCommand.lease_expires_at > now),
            )
        )
        or 0
    )
    oldest_pending_created = db.scalar(
        select(func.min(DeviceCommand.created_at)).where(
            DeviceCommand.tenant_id == tenant_id,
            DeviceCommand.status == DeviceCommandStatus.pending,
            or_(DeviceCommand.expires_at.is_(None), DeviceCommand.expires_at > now),
        )
    )
    oldest_pending_age_seconds = 0
    if oldest_pending_created:
        oldest_pending_age_seconds = max(
            0, int((now - _as_utc_naive(oldest_pending_created)).total_seconds())
        )

    lease_samples = list(
        db.scalars(
            select(DeviceCommand)
            .where(
                DeviceCommand.tenant_id == tenant_id,
                DeviceCommand.leased_at.is_not(None),
                DeviceCommand.created_at.is_not(None),
            )
            .order_by(desc(DeviceCommand.leased_at))
            .limit(500)
        )
    )
    lease_latencies = sorted(
        max(
            0.0,
            (_as_utc_naive(row.leased_at) - _as_utc_naive(row.created_at)).total_seconds(),
        )
        for row in lease_samples
        if row.leased_at and row.created_at
    )
    avg_lease = 0.0
    p95_lease = 0.0
    if lease_latencies:
        avg_lease = sum(lease_latencies) / len(lease_latencies)
        p95_index = max(0, int(round((len(lease_latencies) - 1) * 0.95)))
        p95_lease = lease_latencies[p95_index]

    set_device_command_queue_depth(pending=pending_count, leased=leased_count)
    set_device_command_oldest_pending_age_seconds(age_seconds=oldest_pending_age_seconds)

    return DeviceCommandQueueTelemetry(
        pending_count=pending_count,
        leased_count=leased_count,
        running_count=leased_count,
        oldest_pending_age_seconds=oldest_pending_age_seconds,
        average_lease_latency_seconds=avg_lease,
        p95_lease_latency_seconds=p95_lease,
    )


def _validate_command_payload(
    cmd_type: str,
    payload: dict[str, Any],
    *,
    tenant_id: uuid.UUID,
    db: Session,
) -> dict[str, Any]:
    payload = payload or {}
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be an object")

    if cmd_type == DeviceCommandType.run_library_script.value:
        script_id = payload.get("script_id")
        if not isinstance(script_id, str) or not script_id.strip():
            raise HTTPException(
                status_code=400, detail="script_id is required for run_library_script"
            )
        try:
            script_uuid = uuid.UUID(script_id.strip())
        except Exception:
            raise HTTPException(status_code=400, detail="script_id must be a UUID") from None

        item = resolve_visible_script_library_item(
            db, tenant_id=tenant_id, item_id=script_uuid, include_inactive=False
        )
        if item is None:
            raise HTTPException(status_code=400, detail="script_id not found or not visible")

        _body, script_sha256, script_version_id = resolved_script_content(item)

        params = payload.get("params")
        if params is not None and not isinstance(params, dict):
            raise HTTPException(status_code=400, detail="params must be an object when provided")
        timeout_seconds = payload.get("timeout_seconds")
        if timeout_seconds is not None:
            if isinstance(timeout_seconds, bool):
                raise HTTPException(status_code=400, detail="timeout_seconds must be an integer")
            if isinstance(timeout_seconds, str):
                if not timeout_seconds.strip().isdigit():
                    raise HTTPException(
                        status_code=400, detail="timeout_seconds must be an integer"
                    )
                timeout_seconds = int(timeout_seconds.strip())
            if not isinstance(timeout_seconds, int):
                raise HTTPException(status_code=400, detail="timeout_seconds must be an integer")
            if timeout_seconds <= 0:
                raise HTTPException(
                    status_code=400, detail="timeout_seconds must be greater than 0"
                )

        payload = dict(payload)
        payload["script_id"] = str(script_uuid)
        payload["script_sha256"] = script_sha256
        payload["script_version_id"] = script_version_id or str(item.id)
    elif cmd_type == DeviceCommandType.agent_update.value:
        raw_version = payload.get("version")
        version = str(raw_version or "").strip()
        if not version:
            raise HTTPException(status_code=400, detail="version is required for agent_update")

        raw_url = payload.get("download_url")
        download_url = str(raw_url or "").strip()
        if not download_url:
            raise HTTPException(status_code=400, detail="download_url is required for agent_update")
        if not (
            download_url.startswith("https://")
            or download_url.startswith("http://127.0.0.1")
            or download_url.startswith("http://localhost")
        ):
            raise HTTPException(
                status_code=400,
                detail="download_url must be https (localhost allowed for testing)",
            )

        raw_sha = payload.get("sha256")
        sha256 = str(raw_sha or "").strip().lower()
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise HTTPException(status_code=400, detail="sha256 must be a 64-character hex digest")

        installer_kind = str(payload.get("installer_kind") or "powershell_installer").strip()
        if installer_kind not in {"powershell_installer", "msi", "exe"}:
            raise HTTPException(
                status_code=400,
                detail="installer_kind must be one of powershell_installer|msi|exe",
            )

        install_args = payload.get("install_args")
        if install_args is None:
            install_args = []
        if not isinstance(install_args, list) or any(
            not isinstance(item, str) for item in install_args
        ):
            raise HTTPException(status_code=400, detail="install_args must be an array of strings")

        timeout_seconds = payload.get("timeout_seconds")
        if timeout_seconds is None:
            timeout_seconds = 900
        try:
            timeout_seconds_int = int(timeout_seconds)
        except Exception:
            raise HTTPException(
                status_code=400, detail="timeout_seconds must be an integer"
            ) from None
        if timeout_seconds_int < 30 or timeout_seconds_int > 7200:
            raise HTTPException(
                status_code=400, detail="timeout_seconds must be between 30 and 7200"
            )

        payload = {
            **payload,
            "version": version,
            "download_url": download_url,
            "sha256": sha256,
            "installer_kind": installer_kind,
            "install_args": install_args,
            "timeout_seconds": timeout_seconds_int,
        }
    elif cmd_type == DeviceCommandType.force_full_sweep.value:
        payload = dict(payload)
        source = str(payload.get("source") or "").strip()
        reason = str(payload.get("reason") or "").strip()
        if source:
            payload["source"] = source[:128]
        else:
            payload.pop("source", None)
        if reason:
            payload["reason"] = reason[:512]
        else:
            payload.pop("reason", None)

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

    payload_dict = _validate_command_payload(
        cmd_type, payload.payload or {}, tenant_id=tenant.id, db=db
    )

    expires_at: datetime | None = None
    if payload.ttl_seconds:
        expires_at = utcnow() + timedelta(seconds=int(payload.ttl_seconds))

    row = DeviceCommand(
        tenant_id=tenant.id,
        device_id=device.id,
        type=DeviceCommandType(cmd_type),
        payload=payload_dict,
        priority=int(payload.priority or 100),
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()
    append_command_event(
        db,
        tenant_id=row.tenant_id,
        command_id=row.id,
        device_id=row.device_id,
        phase="enqueue",
        level="info",
        message=f"Command created ({cmd_type}).",
        data={"source": payload_dict.get("source")},
    )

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
            "source": payload_dict.get("source")
            if isinstance(payload_dict.get("source"), str)
            else None,
            "control_framework": (
                payload_dict.get("control", {}).get("framework")
                if isinstance(payload_dict.get("control"), dict)
                else None
            ),
            "control_id": (
                payload_dict.get("control", {}).get("control_id")
                if isinstance(payload_dict.get("control"), dict)
                else None
            ),
            "expires_at": expires_at.isoformat() if expires_at else None,
            "script_id": payload_dict.get("script_id")
            if cmd_type == "run_library_script"
            else None,
        },
    )

    db.commit()
    _queue_telemetry(db, tenant_id=tenant.id)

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


@router.get(
    "/admin/tenants/{tenant_id}/device-commands/{command_id}/events",
    response_model=DeviceCommandEventListResponse,
)
def list_device_command_events(
    tenant_id: uuid.UUID,
    command_id: uuid.UUID,
    after_sequence: int | None = Query(None, ge=0),
    limit: int = Query(200, ge=1, le=1000),
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandEventListResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "devices:read")

    row = db.get(DeviceCommand, command_id)
    if not row or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Command not found")

    stmt = select(DeviceCommandEvent).where(
        DeviceCommandEvent.tenant_id == tenant.id,
        DeviceCommandEvent.command_id == row.id,
    )
    if after_sequence is not None:
        stmt = stmt.where(DeviceCommandEvent.sequence > int(after_sequence))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(
                asc(DeviceCommandEvent.sequence),
                asc(DeviceCommandEvent.created_at),
                asc(DeviceCommandEvent.id),
            ).limit(limit)
        ).all()
    )
    return DeviceCommandEventListResponse(
        items=[
            DeviceCommandEventRecord(
                id=event.id,
                tenant_id=event.tenant_id,
                command_id=event.command_id,
                device_id=event.device_id,
                sequence=int(event.sequence),
                phase=event.phase,
                level=event.level,
                message=event.message,
                data=(
                    sanitize_update_command_data(event.data)
                    if is_update_command(row) and isinstance(event.data, dict)
                    else event.data
                    if isinstance(event.data, dict)
                    else {}
                ),
                created_at=event.created_at,
            )
            for event in rows
        ],
        limit=limit,
        total=int(total),
    )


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
        append_command_event(
            db,
            tenant_id=row.tenant_id,
            command_id=row.id,
            device_id=row.device_id,
            phase="cancel",
            level="warning",
            message="Command canceled by admin.",
            data={"previous_status": prev_status.value},
        )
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
    _queue_telemetry(db, tenant_id=tenant.id)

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
        priority=int(original.priority or 100),
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
        expires_at=expires_at,
    )
    db.add(new_row)
    db.flush()
    append_command_event(
        db,
        tenant_id=new_row.tenant_id,
        command_id=new_row.id,
        device_id=new_row.device_id,
        phase="retry",
        level="info",
        message="Command requeued by admin retry.",
        data={"original_command_id": str(original.id)},
    )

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
    _queue_telemetry(db, tenant_id=tenant.id)

    return _command_to_record(new_row, include_output=True, truncate_bytes=_API_OUTPUT_MAX_BYTES)


@router.get(
    "/admin/tenants/{tenant_id}/queue/device-commands/telemetry",
    response_model=DeviceCommandQueueTelemetry,
)
def get_device_command_queue_telemetry(
    tenant_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> DeviceCommandQueueTelemetry:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    require_scope(principal, "devices:read")
    return _queue_telemetry(db, tenant_id=tenant.id)


# ---------------------------------------------------------------------------
# Enroll tokens + installer
# ---------------------------------------------------------------------------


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
    bulk_secret_plain: str | None = None
    bulk_secret_encrypted: str | None = None
    if token_kind == "bulk":
        if payload.max_uses is None or payload.max_uses < 1:
            raise HTTPException(status_code=400, detail="max_uses must be set for bulk tokens")
        bulk_secret = secrets.token_urlsafe(32)
        try:
            bulk_secret_encrypted = encrypt_secret(bulk_secret)
        except RuntimeError:
            # Dev/test fallback for instances without BASELINER_BULK_SECRET_KEY.
            bulk_secret_plain = bulk_secret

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
        bulk_secret=bulk_secret_plain,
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
    agent_toml = _render_agent_toml(
        payload,
        server_url=server_url,
        tenant_id=tenant_id,
        token_kind=token_kind,
        token_id=tok.id,
        enroll_token=raw,
        bulk_secret=bulk_secret,
    )
    installer_script = _load_installer_script()
    wrapper_script = _render_install_wrapper()

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("agent.toml", agent_toml)
        zf.writestr("agent/Install-BaselinerAgent.ps1", installer_script)
        _add_installer_payload_files(zf)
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
    bulk_secret_plain: str | None = None
    bulk_instructions: str | None = None
    bulk_secret_encrypted: str | None = None
    if payload.kind == "bulk":
        bulk_secret = secrets.token_urlsafe(32)
        bulk_instructions = (
            "Derived enroll token format: <token_id>.<HMAC_SHA256(bulk_secret, device_key)>"
        )
        try:
            bulk_secret_encrypted = encrypt_secret(bulk_secret)
        except RuntimeError:
            bulk_secret_plain = bulk_secret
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
        bulk_secret=bulk_secret_plain,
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
    payload: RevokeEnrollTokenRequest | None = None,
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

    reason = ((payload.reason if payload else None) or "").strip()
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
        tok.bulk_secret = None
    except RuntimeError:
        tok.bulk_secret = bulk_secret
        tok.bulk_secret_encrypted = None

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
# Device lifecycle + listings
# ---------------------------------------------------------------------------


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
    "/admin/devices/{device_id}/schedule-token-rotation",
    response_model=ScheduleTokenRotationResponse,
)
def schedule_device_token_rotation(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    device_id: uuid.UUID = Path(..., description="Device UUID"),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ScheduleTokenRotationResponse:
    """Mint a new token and queue a rotate_token command for the device.

    Unlike the immediate rotate-token endpoint, this keeps the old token active
    until the agent acknowledges the command. The agent writes the new token to
    DPAPI and acks with its old token; the server then revokes the old one.
    The new token is returned once — store it securely.
    """
    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant.id))
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    if device.status != DeviceStatus.active:
        raise HTTPException(status_code=409, detail="Device is not active")

    now = utcnow()

    # Mint the new token without revoking anything yet.
    new_token = secrets.token_urlsafe(32)
    new_token_hash = hash_token(new_token)
    new_tok = DeviceAuthToken(
        tenant_id=device.tenant_id,
        device_id=device.id,
        token_hash=new_token_hash,
        created_at=now,
    )
    db.add(new_tok)
    db.flush()

    # Find the current active token (to revoke after the agent acks).
    active_tok = db.scalar(
        select(DeviceAuthToken)
        .where(
            DeviceAuthToken.device_id == device.id,
            DeviceAuthToken.tenant_id == device.tenant_id,
            DeviceAuthToken.revoked_at.is_(None),
            DeviceAuthToken.id != new_tok.id,
        )
        .order_by(DeviceAuthToken.created_at.desc())
    )

    expires_at = now + timedelta(hours=24)
    cmd = DeviceCommand(
        tenant_id=device.tenant_id,
        device_id=device.id,
        type=DeviceCommandType.rotate_token,
        payload={
            "new_token": new_token,
            "new_token_id": str(new_tok.id),
            "old_token_id": str(active_tok.id) if active_tok else None,
        },
        priority=10,
        status=DeviceCommandStatus.pending,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(cmd)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="device.schedule_token_rotation",
        target_type="device",
        target_id=str(device.id),
        data={"command_id": str(cmd.id)},
    )

    db.commit()

    return ScheduleTokenRotationResponse(
        device_id=str(device.id),
        tenant_id=str(device.tenant_id),
        token=new_token,
        command_id=str(cmd.id),
        expires_at=expires_at,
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
    admin_actor: str = Depends(require_admin_actor),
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
    supported_types = sorted(device_supported_resource_types(device))
    policy_types = sorted(extract_policy_resource_types(snap.policy))
    unsupported_types = sorted(set(policy_types) - set(supported_types))

    # Last run (summary + items)
    last_run = db.scalar(
        select(Run)
        .where(Run.device_id == device.id, Run.tenant_id == tenant.id)
        .order_by(desc(Run.started_at), desc(Run.id))
        .limit(1)
    )

    def _serialize_run_detail(
        run: Run | None,
    ) -> tuple[RunDebugSummary | None, list[RunItemDetail]]:
        if run is None:
            return None, []

        items = list(
            db.scalars(
                select(RunItem).where(RunItem.run_id == run.id).order_by(RunItem.ordinal.asc())
            ).all()
        )
        items_out = [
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
                controls=i.controls_json or [],
                error=i.error or {},
            )
            for i in items
        ]

        def _is_failed(it: RunItemDetail) -> bool:
            err = it.error or {}
            if isinstance(err, dict) and err.get("type"):
                return True
            for step_status in (it.status_detect, it.status_remediate, it.status_validate):
                if (step_status or "").lower() in ("fail", "failed"):
                    return True
            return False

        items_total = len(items_out)
        items_failed = sum(1 for it in items_out if _is_failed(it))
        items_changed = sum(1 for it in items_out if bool(it.changed))

        duration_ms: int | None = None
        if run.started_at and run.ended_at:
            duration_ms = int((run.ended_at - run.started_at).total_seconds() * 1000)

        return (
            RunDebugSummary(
                id=str(run.id),
                correlation_id=run.correlation_id,
                started_at=run.started_at,
                ended_at=run.ended_at,
                status=_status(run.status),
                agent_version=run.agent_version,
                effective_policy_hash=run.effective_policy_hash,
                summary=run.summary or {},
                policy_snapshot=run.policy_snapshot or {},
                detail_path=f"/api/v1/admin/runs/{run.id}",
                items_total=items_total,
                items_failed=items_failed,
                items_changed=items_changed,
                duration_ms=duration_ms,
            ),
            items_out,
        )

    last_run_summary, last_items_out = _serialize_run_detail(last_run)

    last_policy_run = db.scalar(
        select(Run)
        .where(
            Run.device_id == device.id,
            Run.tenant_id == tenant.id,
            Run.kind == "apply",
        )
        .order_by(desc(Run.started_at), desc(Run.id))
        .limit(1)
    )
    if last_policy_run is not None and last_run is not None and last_policy_run.id == last_run.id:
        last_policy_run_summary = last_run_summary
        last_policy_items_out = last_items_out
    else:
        last_policy_run_summary, last_policy_items_out = _serialize_run_detail(last_policy_run)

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

    def _heartbeat_confirms_fresh_policy(
        *,
        run_at: datetime | None,
        run_status: str | None,
        run_kind: str | None,
        run_summary: dict[str, Any] | None,
        stale_after_seconds: int,
    ) -> bool:
        if not run_at:
            return False
        if (run_status or "").lower() != "succeeded":
            return False
        if (run_kind or "").lower() != "heartbeat":
            return False
        age_s = _age_seconds(run_at)
        if age_s is None or age_s > int(stale_after_seconds):
            return False
        summary = run_summary or {}
        marker = summary.get("policy_fresh")
        if isinstance(marker, bool):
            if marker:
                return True
        elif str(marker or "").strip().lower() in {"1", "true", "yes"}:
            return True
        reason = str(summary.get("reason") or "").strip().lower()
        cache = str(summary.get("policy_cache") or "").strip().lower()
        return reason == "policy_not_modified" or cache == "not_modified"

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
        if stale and last_run_summary is not None:
            last_any_run_at = last_run_summary.ended_at or last_run_summary.started_at
            last_any_run_status = last_run_summary.status
            last_any_run_kind = (
                str(last_run_summary.summary.get("run_kind") or "").strip().lower()
                if isinstance(last_run_summary.summary, dict)
                else None
            )
            if _heartbeat_confirms_fresh_policy(
                run_at=last_any_run_at,
                run_status=last_any_run_status,
                run_kind=last_any_run_kind,
                run_summary=last_run_summary.summary
                if isinstance(last_run_summary.summary, dict)
                else {},
                stale_after_seconds=1800,
            ):
                stale = False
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

    active_response_items = _build_device_response_items(
        db,
        tenant=tenant,
        admin_actor=admin_actor,
        device_id=device.id,
    )

    incident_rows = [
        row
        for row in db.scalars(
            select(IncidentRecord)
            .where(IncidentRecord.tenant_id == tenant.id)
            .order_by(desc(IncidentRecord.updated_at), desc(IncidentRecord.last_seen_at))
            .limit(50)
        )
        if str((row.entity_json or {}).get("device_id") or "") == str(device.id)
    ][:12]
    incident_row_ids = [row.id for row in incident_rows]
    recent_response_timeline = []
    if incident_row_ids:
        action_rows = list(
            db.scalars(
                select(IncidentAction)
                .where(
                    IncidentAction.tenant_id == tenant.id,
                    IncidentAction.incident_id.in_(incident_row_ids),
                )
                .order_by(desc(IncidentAction.created_at))
                .limit(20)
            )
        )
        incident_by_id = {row.id: row for row in incident_rows}
        for action in action_rows:
            incident = incident_by_id.get(action.incident_id)
            recent_response_timeline.append(
                {
                    "event_id": str(action.id),
                    "incident_id": str(action.incident_id),
                    "event_type": action.action_type,
                    "title": incident.title
                    if incident is not None
                    else action.action_type.replace("_", " "),
                    "detail": action.note or action.reason,
                    "route": (
                        f"/incident-center?incidentId={incident.incident_key}"
                        if incident is not None
                        else None
                    ),
                    "actor": action.actor_id,
                    "created_at": action.created_at,
                }
            )

    return DeviceDebugResponse(
        device=device_summary,
        assignments=assignments_out,
        effective_policy=effective_policy,
        device_capabilities={
            "supported_resource_types": supported_types,
            "effective_policy_resource_types": policy_types,
            "agent_version": device.agent_version,
        },
        unsupported_resource_types=unsupported_types,
        last_run=last_run_summary,
        last_run_items=last_items_out,
        last_policy_run=last_policy_run_summary,
        last_policy_run_items=last_policy_items_out,
        active_response_items=active_response_items,
        recent_response_timeline=recent_response_timeline,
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

    stmt = select(Device).where(Device.tenant_id == tenant.id)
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

    stmt = stmt.order_by(*order_by).offset(offset).limit(limit)

    devices = list(db.scalars(stmt).all())

    # Map device_id -> list of active device group names (oldest first)
    device_ids = [d.id for d in devices]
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

    # We track both:
    #   - last_any_run: latest run of any kind (for general visibility)
    #   - last_apply_run: latest apply run (for health computation)
    runs_any_by_device_id: dict[uuid.UUID, dict] = {}
    runs_apply_by_device_id: dict[uuid.UUID, dict] = {}
    if device_ids:
        runs_any_ranked = (
            select(
                Run.id.label("run_id"),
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
            )
            .where(Run.tenant_id == tenant.id, Run.device_id.in_(device_ids))
            .subquery()
        )

        runs_apply_ranked = (
            select(
                Run.id.label("apply_run_id"),
                Run.device_id.label("apply_device_id"),
                Run.started_at.label("apply_started_at"),
                Run.ended_at.label("apply_ended_at"),
                Run.status.label("apply_status"),
                func.row_number()
                .over(partition_by=Run.device_id, order_by=(Run.started_at.desc(), Run.id.desc()))
                .label("apply_rn"),
            )
            .where(
                and_(
                    Run.tenant_id == tenant.id,
                    Run.device_id.in_(device_ids),
                    Run.kind == "apply",
                )
            )
            .subquery()
        )

        for row in db.execute(select(runs_any_ranked).where(runs_any_ranked.c.rn == 1)).all():
            m = row._mapping
            runs_any_by_device_id[m.get("device_id")] = m

        for row in db.execute(
            select(runs_apply_ranked).where(runs_apply_ranked.c.apply_rn == 1)
        ).all():
            m = row._mapping
            runs_apply_by_device_id[m.get("apply_device_id")] = m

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

    def _heartbeat_confirms_fresh_policy(
        *,
        run_at: datetime | None,
        run_status: str | None,
        run_kind: str | None,
        run_summary: dict[str, Any] | None,
        stale_after_seconds: int,
    ) -> bool:
        if not run_at:
            return False
        if (run_status or "").lower() != "succeeded":
            return False
        if (run_kind or "").lower() != "heartbeat":
            return False
        age_s = _age_seconds(run_at)
        if age_s is None or age_s > int(stale_after_seconds):
            return False
        summary = run_summary or {}
        marker = summary.get("policy_fresh")
        if isinstance(marker, bool):
            if marker:
                return True
        elif str(marker or "").strip().lower() in {"1", "true", "yes"}:
            return True
        reason = str(summary.get("reason") or "").strip().lower()
        cache = str(summary.get("policy_cache") or "").strip().lower()
        return reason == "policy_not_modified" or cache == "not_modified"

    items_out: list[DeviceSummaryWithGroup] = []
    for d in devices:
        group_names = device_groups_by_device_id.get(d.id, [])
        any_run_row = runs_any_by_device_id.get(d.id)

        any_run_id = None if any_run_row is None else any_run_row.get("run_id")
        last_run_obj: RunSummaryLite | None = None

        if any_run_id is not None:
            started_at = any_run_row.get("started_at") if any_run_row else None
            ended_at = any_run_row.get("ended_at") if any_run_row else None

            last_run_obj = RunSummaryLite(
                id=str(any_run_id),
                correlation_id=any_run_row.get("correlation_id") if any_run_row else None,
                kind=_status(any_run_row.get("kind") if any_run_row else None),
                started_at=started_at,
                ended_at=ended_at,
                status=_status(any_run_row.get("status") if any_run_row else None),
                agent_version=any_run_row.get("agent_version") if any_run_row else None,
                effective_policy_hash=any_run_row.get("effective_policy_hash")
                if any_run_row
                else None,
                summary=(any_run_row.get("summary") or {}) if any_run_row else {},
            )

        health_obj: DeviceHealth | None = None

        # Provide basic health insight even when include_health=False so clients
        # consistently receive last_run + health metadata.
        # Health is computed from the latest *apply* run (not heartbeat), so
        # frequent heartbeats do not mask stale policy application.
        apply_run_row = runs_apply_by_device_id.get(d.id)
        apply_started_at: datetime | None = (
            apply_run_row.get("apply_started_at") if apply_run_row else None
        )
        apply_ended_at: datetime | None = (
            apply_run_row.get("apply_ended_at") if apply_run_row else None
        )
        apply_run_at: datetime | None = apply_ended_at or apply_started_at
        apply_run_status: str | None = _status(
            apply_run_row.get("apply_status") if apply_run_row else None
        )

        if include_health or apply_run_at is not None or d.last_seen_at is not None:
            seen_age_s = _age_seconds(d.last_seen_at)
            run_age_s = _age_seconds(apply_run_at)

            offline = (seen_age_s is None) or (seen_age_s > int(offline_after_seconds))
            stale = (run_age_s is None) or (run_age_s > int(stale_after_seconds))
            if stale and any_run_row:
                any_run_at = any_run_row.get("ended_at") or any_run_row.get("started_at")
                any_run_status = _status(any_run_row.get("status"))
                any_run_kind = _status(any_run_row.get("kind"))
                any_summary = (
                    any_run_row.get("summary")
                    if isinstance(any_run_row.get("summary"), dict)
                    else {}
                )
                if _heartbeat_confirms_fresh_policy(
                    run_at=any_run_at,
                    run_status=any_run_status,
                    run_kind=any_run_kind,
                    run_summary=any_summary,
                    stale_after_seconds=int(stale_after_seconds),
                ):
                    stale = False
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


# ---------------------------------------------------------------------------
# Logs (admin)
# ---------------------------------------------------------------------------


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
    "/admin/logs/tail",
    dependencies=[Depends(require_admin)],
)
async def tail_log_events(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    run_id: uuid.UUID | None = Query(None),
    run_item_id: uuid.UUID | None = Query(None),
    device_id: uuid.UUID | None = Query(None),
    correlation_id: str | None = Query(None),
    level: list[str] | None = Query(None),
    q: str | None = Query(None),
    start_ts: datetime | None = Query(None),
    after_id: uuid.UUID | None = Query(None),
    end_ts: datetime | None = Query(None),
    interval_ms: int = Query(2000, ge=250, le=10000),
    batch_limit: int = Query(200, ge=1),
) -> StreamingResponse:
    """Stream log events over SSE (newest events only)."""

    cursor_ts = start_ts or utcnow()
    cursor_id = after_id or uuid.UUID(int=0)
    parsed_levels: list[LogLevel] | None = None
    effective_batch_limit = min(batch_limit, settings.admin_log_stream_batch_limit_max)
    if level:
        try:
            parsed_levels = [LogLevel(level_value) for level_value in level]
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid level")

    def _serialize(event: LogEventOut) -> str:
        return json.dumps(event.model_dump(), default=str)

    registry = getattr(request.app.state, "log_tail_stream_registry", None)
    if not isinstance(registry, LogTailStreamRegistry):
        registry = LogTailStreamRegistry(
            max_global=settings.admin_log_stream_max_connections_global,
            max_per_tenant=settings.admin_log_stream_max_connections_per_tenant,
        )
        request.app.state.log_tail_stream_registry = registry

    try:
        lease = await registry.acquire(str(tenant.id))
    except LogTailStreamLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=exc.detail) from exc

    async def _event_stream():
        nonlocal cursor_ts, cursor_id
        started_at = asyncio.get_running_loop().time()
        heartbeat_interval = max(5, int(settings.admin_log_stream_heartbeat_seconds))
        next_heartbeat_at = started_at + heartbeat_interval
        termination_reason = "client_disconnect"

        try:
            while True:
                if await request.is_disconnected():
                    termination_reason = "client_disconnect"
                    break

                now = asyncio.get_running_loop().time()
                if now - started_at >= settings.admin_log_stream_max_session_seconds:
                    termination_reason = "session_limit"
                    break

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
                if end_ts:
                    stmt = stmt.where(LogEvent.ts <= end_ts)

                stmt = stmt.where(
                    or_(
                        LogEvent.ts > cursor_ts,
                        and_(LogEvent.ts == cursor_ts, LogEvent.id > cursor_id),
                    )
                )
                stmt = stmt.order_by(LogEvent.ts.asc(), LogEvent.id.asc()).limit(
                    effective_batch_limit
                )

                rows = list(db.execute(stmt).all())
                if rows:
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
                            run_item_id=str(log_event.run_item_id)
                            if log_event.run_item_id
                            else None,
                            device_id=str(dev_id) if dev_id else None,
                            correlation_id=corr_id,
                        )
                        yield f"id: {payload.id}\ndata: {_serialize(payload)}\n\n"
                    next_heartbeat_at = asyncio.get_running_loop().time() + heartbeat_interval
                    continue

                if now >= next_heartbeat_at:
                    yield ": keep-alive\n\n"
                    next_heartbeat_at = now + heartbeat_interval

                await asyncio.sleep(interval_ms / 1000)
        except asyncio.CancelledError:
            termination_reason = "client_disconnect"
            raise
        except Exception:
            termination_reason = "error"
            raise
        finally:
            await registry.release(lease)
            duration = asyncio.get_running_loop().time() - started_at
            record_admin_log_stream_event(outcome="closed", reason=termination_reason)
            record_admin_log_stream_session(
                reason=termination_reason,
                duration_seconds=duration,
            )

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Baseliner-Budget-Class": "live-log-stream",
            "X-Baseliner-Concurrency-Remaining": str(lease.tenant_remaining),
        },
    )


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
