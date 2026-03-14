from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from baseliner_server.api.deps import (
    _enforce_tenant_active,
    _get_tenant,
    get_admin_tenant_context,
    get_db,
    get_principal,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.config import settings
from baseliner_server.core.policy_validation import (
    PolicyDocValidationError,
    validate_and_normalize_document,
)
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.rbac import assert_tenant_admin_or_owner
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    AssignmentMode,
    AutomationWindow,
    Device,
    DeviceGroup,
    DeviceStatus,
    OnboardingPlan,
    Policy,
    PolicyAssignment,
    RemediationPlaybook,
    RemediationPlaybookRun,
    Tenant,
)
from baseliner_server.schemas.admin import (
    AssignPolicyRequest,
    AssignPolicyResponse,
    ClearAssignmentsResponse,
    DeviceAssignmentsResponse,
    GroupPolicyAssignmentOut,
    PolicyAssignmentOut,
    PolicyAssignTargetRequest,
    PolicyAssignTargetResponse,
    RemoveAssignmentResponse,
    UpsertGroupPolicyAssignmentRequest,
)
from baseliner_server.schemas.policy_admin import (
    PoliciesListResponse,
    PolicyAssignmentPlanMatch,
    PolicyAssignmentsSummaryResponse,
    PolicyAssignmentSummaryItem,
    PolicyBulkActionRequest,
    PolicyBulkActionResponse,
    PolicyComplianceValidationResponse,
    PolicyDetailResponse,
    PolicyOperationsPlaybookSummary,
    PolicyOperationsResourceSummary,
    PolicyOperationsRuleSummary,
    PolicyOperationsRuleUpsertRequest,
    PolicyOperationsSummaryResponse,
    PolicySummary,
    UpsertPolicyRequest,
    UpsertPolicyResponse,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.compliance_controls import (
    baseline_pack_coverage,
    sync_policy_resource_controls,
)
from baseliner_server.services.device_capabilities import (
    device_supported_resource_types,
    unsupported_policy_resource_types_for_device,
)
from baseliner_server.services.policy_compiler import compile_effective_policy
from baseliner_server.services.policy_dependencies import sync_policy_dependency_refs
from baseliner_server.services.remediation_actions import (
    actions_for_playbook,
    extract_legacy_fix_params,
    merge_legacy_payload,
)
from baseliner_server.services.script_library import validate_policy_script_library_refs

from ._common import (
    _admin_scope_for_principal,
    _device_group_memberships,
    _device_ids_for_policies,
    _get_device_group_or_404,
    _get_policy_or_404,
    _get_tenant_or_404,
    _invalidate_device_policies,
    _ordered_device_assignments,
    _status,
)

router = APIRouter(tags=["admin"])


def _baseline_pack_metadata(document: dict[str, Any] | None) -> tuple[bool, list[str]]:
    if not isinstance(document, dict):
        return False, []

    inferred_frameworks: set[str] = set()
    has_resource_controls = False
    resources = document.get("resources")
    if isinstance(resources, list):
        for resource in resources:
            if not isinstance(resource, dict):
                continue
            controls = resource.get("controls")
            if not isinstance(controls, list):
                continue
            if controls:
                has_resource_controls = True
            for control in controls:
                if not isinstance(control, dict):
                    continue
                framework = str(control.get("framework") or "").strip()
                if framework:
                    inferred_frameworks.add(framework)

    baseline_pack = document.get("baseline_pack")
    if isinstance(baseline_pack, dict):
        frameworks_value = baseline_pack.get("frameworks")
        if not isinstance(frameworks_value, list):
            return True, sorted(inferred_frameworks)
        frameworks = {
            str(value).strip()
            for value in frameworks_value
            if isinstance(value, str) and value.strip()
        }
        if not frameworks:
            frameworks = inferred_frameworks
        return True, sorted(frameworks)

    if has_resource_controls:
        return True, sorted(inferred_frameworks)
    return False, []


def _baseline_pack_validation(
    document: dict[str, Any] | None,
) -> tuple[dict[str, int | bool], list[str]]:
    coverage = baseline_pack_coverage(document)
    warnings: list[str] = []
    if int(coverage.get("total_resources", 0)) == 0:
        warnings.append("baseline pack has no policy resources")
    if int(coverage.get("unmapped_resources", 0)) > 0:
        warnings.append(f"{coverage['unmapped_resources']} resources are missing controls mapping")
    return coverage, warnings


def _is_production_env() -> bool:
    env = (settings.env or "").strip().lower()
    return env not in {"", "dev", "development", "test", "ci", "local"}


def _resource_key(resource_type: str, resource_id: str) -> str:
    return f"{resource_type}:{resource_id}"


def _parse_policy_resources(document: dict[str, Any] | None) -> list[tuple[str, str, str]]:
    if not isinstance(document, dict):
        return []
    resources = document.get("resources")
    if not isinstance(resources, list):
        return []

    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        resource_type = str(resource.get("type") or "").strip().lower()
        if not resource_type:
            continue
        resource_id = (
            str(
                resource.get("id")
                or resource.get("resource_id")
                or resource.get("package_id")
                or resource.get("setting_name")
                or resource.get("service_name")
                or ""
            )
            .strip()
            .lower()
        )
        if not resource_id:
            continue
        label = (
            str(resource.get("name") or resource.get("package_id") or resource_id).strip()
            or resource_id
        )
        key = _resource_key(resource_type, resource_id)
        if key in seen:
            continue
        seen.add(key)
        out.append((resource_type, resource_id, label))
    return out


def _parse_resource_key(resource_key: str) -> tuple[str, str]:
    raw = str(resource_key or "").strip()
    if ":" not in raw:
        raise HTTPException(
            status_code=400, detail="resource_key must be <resource_type>:<resource_id>"
        )
    resource_type, resource_id = raw.split(":", 1)
    resource_type = resource_type.strip().lower()
    resource_id = resource_id.strip().lower()
    if not resource_type or not resource_id:
        raise HTTPException(
            status_code=400, detail="resource_key must include both resource type and id"
        )
    return resource_type, resource_id


def _raise_policy_device_capability_conflict(
    *,
    policy: Policy,
    device: Device,
    unsupported_resource_types: list[str],
) -> None:
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "message": "Policy contains resource types unsupported by target device",
            "policy_id": str(policy.id),
            "policy_name": policy.name,
            "device_id": str(device.id),
            "device_key": device.device_key,
            "agent_version": device.agent_version,
            "unsupported_resource_types": unsupported_resource_types,
            "supported_resource_types": sorted(device_supported_resource_types(device)),
        },
    )


@router.get(
    "/admin/policies/{policy_id}/operations",
    response_model=PolicyOperationsSummaryResponse,
    dependencies=[Depends(require_admin)],
)
def get_policy_operations_summary(
    policy_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PolicyOperationsSummaryResponse:
    policy = db.scalar(select(Policy).where(Policy.id == policy_id, Policy.tenant_id == tenant.id))
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    resources = _parse_policy_resources(policy.document)

    playbook_rows = list(
        db.scalars(select(RemediationPlaybook).where(RemediationPlaybook.tenant_id == tenant.id))
    )
    playbook_by_key: dict[str, RemediationPlaybook] = {
        _resource_key(row.resource_type, row.resource_id): row for row in playbook_rows
    }

    now = utcnow()
    window_start = now - timedelta(hours=max(int(settings.remediation_heuristic_window_hours), 1))
    open_statuses = {"queued", "running", "paused"}

    automation_suppressed = False
    suppression_reason: str | None = None
    active_window = db.scalar(
        select(AutomationWindow)
        .where(
            AutomationWindow.tenant_id == tenant.id,
            AutomationWindow.is_active.is_(True),
            AutomationWindow.starts_at <= now,
            AutomationWindow.ends_at >= now,
        )
        .order_by(AutomationWindow.created_at.desc())
        .limit(1)
    )
    if active_window is not None:
        automation_suppressed = True
        suppression_reason = active_window.reason

    resource_summaries: list[PolicyOperationsResourceSummary] = []
    for resource_type, resource_id, label in resources:
        latest_run = db.scalar(
            select(RemediationPlaybookRun)
            .where(
                RemediationPlaybookRun.tenant_id == tenant.id,
                RemediationPlaybookRun.resource_type == resource_type,
                RemediationPlaybookRun.resource_id == resource_id,
            )
            .order_by(RemediationPlaybookRun.created_at.desc())
            .limit(1)
        )
        recent_runs_24h = int(
            db.scalar(
                select(func.count())
                .select_from(RemediationPlaybookRun)
                .where(
                    RemediationPlaybookRun.tenant_id == tenant.id,
                    RemediationPlaybookRun.resource_type == resource_type,
                    RemediationPlaybookRun.resource_id == resource_id,
                    RemediationPlaybookRun.created_at >= window_start,
                )
            )
            or 0
        )
        failed_runs_24h = int(
            db.scalar(
                select(func.count())
                .select_from(RemediationPlaybookRun)
                .where(
                    RemediationPlaybookRun.tenant_id == tenant.id,
                    RemediationPlaybookRun.resource_type == resource_type,
                    RemediationPlaybookRun.resource_id == resource_id,
                    RemediationPlaybookRun.created_at >= window_start,
                    RemediationPlaybookRun.status.in_(["failed", "canceled"]),
                )
            )
            or 0
        )
        open_runs = int(
            db.scalar(
                select(func.count())
                .select_from(RemediationPlaybookRun)
                .where(
                    RemediationPlaybookRun.tenant_id == tenant.id,
                    RemediationPlaybookRun.resource_type == resource_type,
                    RemediationPlaybookRun.resource_id == resource_id,
                    RemediationPlaybookRun.status.in_(list(open_statuses)),
                )
            )
            or 0
        )

        latest_summary: PolicyOperationsPlaybookSummary | None = None
        if latest_run is not None:
            device_name = None
            device = db.get(Device, latest_run.device_id)
            if device is not None:
                device_name = device.hostname or device.device_key
            latest_summary = PolicyOperationsPlaybookSummary(
                id=str(latest_run.id),
                remediation_run_id=str(latest_run.id),
                status=latest_run.status,
                terminal_reason=latest_run.terminal_reason,
                human_action_required=bool(latest_run.human_action_required),
                human_action_hint=latest_run.human_action_hint,
                device_id=str(latest_run.device_id),
                device_name=device_name,
                created_at=latest_run.created_at,
                updated_at=latest_run.updated_at,
                evidence_run_id=str(latest_run.evidence_run_id)
                if latest_run.evidence_run_id
                else None,
                diagnostic_command_id=(
                    str(latest_run.diagnostic_command_id)
                    if latest_run.diagnostic_command_id
                    else None
                ),
            )

        playbook = playbook_by_key.get(_resource_key(resource_type, resource_id))
        rule_summary: PolicyOperationsRuleSummary | None = None
        if playbook is not None:
            actions = actions_for_playbook(playbook)
            rule_summary = PolicyOperationsRuleSummary(
                id=str(playbook.id),
                enabled=bool(playbook.enabled),
                actions=actions,
                fix_script_id=str(playbook.fix_script_id) if playbook.fix_script_id else None,
                fix_params_json=extract_legacy_fix_params(playbook.fix_params_json),
                created_by=playbook.created_by,
                created_at=playbook.created_at,
                updated_at=playbook.updated_at,
            )

        summary = PolicyOperationsResourceSummary(
            resource_key=_resource_key(resource_type, resource_id),
            resource_type=resource_type,
            resource_id=resource_id,
            display_name=label,
            rule=rule_summary,
            recent_runs_24h=recent_runs_24h,
            failed_runs_24h=failed_runs_24h,
            open_runs=open_runs,
            latest_playbook=latest_summary,
        )
        resource_summaries.append(summary)

    resource_summaries.sort(key=lambda r: (r.resource_type, r.resource_id))
    return PolicyOperationsSummaryResponse(
        policy_id=str(policy.id),
        policy_name=policy.name,
        is_active=bool(policy.is_active),
        heuristic_threshold_count=int(settings.remediation_heuristic_failure_threshold),
        heuristic_window_hours=int(settings.remediation_heuristic_window_hours),
        automation_suppressed=automation_suppressed,
        suppression_reason=suppression_reason,
        resources=resource_summaries,
    )


@router.put(
    "/admin/policies/{policy_id}/operations/resources/{resource_key}/rule",
    response_model=PolicyOperationsRuleSummary,
)
def upsert_policy_operations_rule(
    request: Request,
    payload: PolicyOperationsRuleUpsertRequest,
    policy_id: uuid.UUID = Path(...),
    resource_key: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PolicyOperationsRuleSummary:
    policy = db.scalar(select(Policy).where(Policy.id == policy_id, Policy.tenant_id == tenant.id))
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    policy_resource_keys = {
        _resource_key(resource_type, resource_id)
        for resource_type, resource_id, _ in _parse_policy_resources(policy.document)
    }

    resource_type, resource_id = _parse_resource_key(resource_key)
    normalized_key = _resource_key(resource_type, resource_id)
    if normalized_key not in policy_resource_keys:
        raise HTTPException(status_code=404, detail="Resource not found in policy")

    row = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.tenant_id == tenant.id,
            RemediationPlaybook.resource_type == resource_type,
            RemediationPlaybook.resource_id == resource_id,
        )
    )
    created = row is None
    if row is None:
        row = RemediationPlaybook(
            tenant_id=tenant.id,
            resource_type=resource_type,
            resource_id=resource_id,
            fix_script_id=None,
            fix_params_json={},
            enabled=bool(payload.enabled),
            created_by=admin_actor,
        )
    else:
        row.enabled = bool(payload.enabled)
    merge_legacy_payload(
        playbook=row,
        actions=[action.model_dump(exclude_none=True) for action in payload.actions],
        fix_script_id=payload.fix_script_id,
        fix_params_json=payload.fix_params_json,
    )
    db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="policy_operations.rule.upsert",
        target_type="policy",
        target_id=str(policy.id),
        data={
            "resource_key": normalized_key,
            "created": created,
            "enabled": bool(payload.enabled),
            "fix_script_id": payload.fix_script_id or None,
            "actions": [action.model_dump(exclude_none=True) for action in payload.actions],
        },
    )
    db.commit()
    db.refresh(row)
    actions = actions_for_playbook(row)
    return PolicyOperationsRuleSummary(
        id=str(row.id),
        enabled=bool(row.enabled),
        actions=actions,
        fix_script_id=str(row.fix_script_id) if row.fix_script_id else None,
        fix_params_json=extract_legacy_fix_params(row.fix_params_json),
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _enforce_policy_supported_for_device(policy: Policy, device: Device) -> None:
    unsupported = unsupported_policy_resource_types_for_device(policy.document, device)
    if unsupported:
        _raise_policy_device_capability_conflict(
            policy=policy,
            device=device,
            unsupported_resource_types=unsupported,
        )


def _enforce_policy_supported_for_group(
    db: Session,
    *,
    tenant: Tenant,
    policy: Policy,
    group: DeviceGroup,
) -> None:
    memberships = _device_group_memberships(db, tenant, group)
    if not memberships:
        return

    member_ids = [m.device_id for m in memberships]
    member_devices = list(
        db.scalars(
            select(Device).where(
                Device.tenant_id == tenant.id,
                Device.id.in_(member_ids),
                Device.status == DeviceStatus.active,
            )
        ).all()
    )
    unsupported_by_device: list[dict[str, Any]] = []
    for device in member_devices:
        unsupported = unsupported_policy_resource_types_for_device(policy.document, device)
        if not unsupported:
            continue
        unsupported_by_device.append(
            {
                "device_id": str(device.id),
                "device_key": device.device_key,
                "agent_version": device.agent_version,
                "unsupported_resource_types": unsupported,
                "supported_resource_types": sorted(device_supported_resource_types(device)),
            }
        )

    if unsupported_by_device:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Policy contains resource types unsupported by one or more devices in target group",
                "policy_id": str(policy.id),
                "policy_name": policy.name,
                "group_id": str(group.id),
                "group_name": group.name,
                "unsupported_device_count": len(unsupported_by_device),
                "unsupported_devices": unsupported_by_device,
            },
        )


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
    _enforce_policy_supported_for_device(policy, device)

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

    _invalidate_device_policies(db.db, [device.id])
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
        _enforce_policy_supported_for_device(policy, device)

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
        _enforce_policy_supported_for_group(
            db=scoped_db.db,
            tenant=tenant_row,
            policy=policy,
            group=group,
        )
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

    _invalidate_device_policies(db.db, [device.id])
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

    _invalidate_device_policies(db.db, [device.id])
    db.commit()
    return RemoveAssignmentResponse(
        device_id=str(device.id), policy_id=str(policy_id), removed=int(removed or 0)
    )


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
    _enforce_policy_supported_for_group(
        db=db.db if isinstance(db, TenantScopedSession) else db,
        tenant=tenant,
        policy=policy,
        group=group,
    )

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


@router.get(
    "/admin/tenants/{tenant_id}/policy-assignments/summary",
    response_model=PolicyAssignmentsSummaryResponse,
)
def list_policy_assignments_summary(
    tenant_id: uuid.UUID,
    db: TenantScopedSession = Depends(get_scoped_session),
    principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    q: str | None = Query(
        None,
        description="Substring search on policy name, target name, or target key.",
    ),
    policy_id: str | None = Query(
        None,
        description="Filter to a specific policy UUID.",
    ),
    target_type: str = Query(
        "all",
        pattern="^(all|device|group)$",
        description="Filter by assignment target type.",
    ),
    include_inactive: bool = Query(
        False,
        description="If true, include inactive assignments.",
    ),
) -> PolicyAssignmentsSummaryResponse:
    tenant = _get_tenant_or_404(db, tenant_id, principal)
    requested_policy_id: uuid.UUID | None = None
    if policy_id:
        try:
            requested_policy_id = uuid.UUID(policy_id)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid policy_id") from exc

    stmt = (
        select(
            PolicyAssignment.id.label("assignment_id"),
            PolicyAssignment.policy_id.label("policy_id"),
            PolicyAssignment.device_id.label("device_id"),
            PolicyAssignment.group_id.label("group_id"),
            PolicyAssignment.mode.label("mode"),
            PolicyAssignment.priority.label("priority"),
            PolicyAssignment.active.label("active"),
            PolicyAssignment.created_at.label("created_at"),
            PolicyAssignment.updated_at.label("updated_at"),
            Policy.name.label("policy_name"),
            Policy.is_active.label("policy_active"),
            Policy.document.label("policy_document"),
            Device.hostname.label("device_hostname"),
            Device.device_key.label("device_key"),
            DeviceGroup.name.label("group_name"),
        )
        .join(Policy, Policy.id == PolicyAssignment.policy_id)
        .outerjoin(Device, Device.id == PolicyAssignment.device_id)
        .outerjoin(DeviceGroup, DeviceGroup.id == PolicyAssignment.group_id)
        .where(PolicyAssignment.tenant_id == tenant.id, Policy.tenant_id == tenant.id)
        .order_by(
            desc(PolicyAssignment.updated_at),
            desc(PolicyAssignment.created_at),
            desc(PolicyAssignment.id),
        )
    )
    if not include_inactive:
        stmt = stmt.where(PolicyAssignment.active.is_(True))
    if requested_policy_id is not None:
        stmt = stmt.where(PolicyAssignment.policy_id == requested_policy_id)
    if target_type == "device":
        stmt = stmt.where(PolicyAssignment.device_id.is_not(None))
    elif target_type == "group":
        stmt = stmt.where(PolicyAssignment.group_id.is_not(None))

    qv = (q or "").strip()
    if qv:
        like = f"%{qv}%"
        stmt = stmt.where(
            or_(
                Policy.name.ilike(like),
                Device.hostname.ilike(like),
                Device.device_key.ilike(like),
                DeviceGroup.name.ilike(like),
            )
        )

    rows = list(db.execute(stmt).mappings().all())
    total = len(rows)
    page_rows = rows[offset : offset + limit]

    onboarding_rows = list(
        db.scalars(select(OnboardingPlan).where(OnboardingPlan.tenant_id == tenant.id))
    )
    plan_map: dict[tuple[str, str], list[PolicyAssignmentPlanMatch]] = {}
    for row in onboarding_rows:
        for plan_policy_id in row.policy_ids or []:
            if not plan_policy_id:
                continue
            for plan_group_id in row.target_group_ids or []:
                if not plan_group_id:
                    continue
                key = (str(plan_policy_id), str(plan_group_id))
                plan_map.setdefault(key, []).append(
                    PolicyAssignmentPlanMatch(id=str(row.id), name=row.name)
                )

    total_assignments = 0
    device_assignments = 0
    group_assignments = 0
    baseline_pack_assignments = 0
    for row in rows:
        total_assignments += 1
        if row["device_id"] is not None:
            device_assignments += 1
        if row["group_id"] is not None:
            group_assignments += 1
        is_baseline_pack, _ = _baseline_pack_metadata(row["policy_document"])
        if is_baseline_pack:
            baseline_pack_assignments += 1

    items: list[PolicyAssignmentSummaryItem] = []
    for row in page_rows:
        policy_id_str = str(row["policy_id"])
        is_baseline_pack, _ = _baseline_pack_metadata(row["policy_document"])
        if row["device_id"] is not None:
            current_target_type = "device"
            target_id = str(row["device_id"])
            target_name = row["device_hostname"] or row["device_key"]
            matched_plans: list[PolicyAssignmentPlanMatch] = []
        else:
            current_target_type = "group"
            target_id = str(row["group_id"]) if row["group_id"] else ""
            target_name = row["group_name"]
            matched_plans = plan_map.get((policy_id_str, target_id), [])
        items.append(
            PolicyAssignmentSummaryItem(
                assignment_id=str(row["assignment_id"]),
                policy_id=policy_id_str,
                policy_name=str(row["policy_name"]),
                policy_active=bool(row["policy_active"]),
                policy_is_baseline_pack=is_baseline_pack,
                target_type=current_target_type,
                target_id=target_id,
                target_name=target_name,
                mode=_status(row["mode"]) or "enforce",
                priority=int(row["priority"]),
                active=bool(row["active"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                matched_onboarding_plans=matched_plans,
            )
        )

    return PolicyAssignmentsSummaryResponse(
        items=items,
        limit=int(limit),
        offset=int(offset),
        total=int(total),
        total_assignments=total_assignments,
        device_assignments=device_assignments,
        group_assignments=group_assignments,
        baseline_pack_assignments=baseline_pack_assignments,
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
    baseline_pack_only: bool = Query(
        False,
        description="If true, return only policies tagged as baseline packs.",
    ),
) -> PoliciesListResponse:
    stmt = select(Policy).where(Policy.tenant_id == tenant.id)

    if not include_inactive:
        stmt = stmt.where(Policy.is_active.is_(True))

    qv = (q or "").strip()
    if qv:
        like = f"%{qv}%"
        stmt = stmt.where(or_(Policy.name.ilike(like), Policy.description.ilike(like)))

    ordered_stmt = stmt.order_by(desc(Policy.updated_at), desc(Policy.created_at), desc(Policy.id))

    if baseline_pack_only:
        all_rows = list(db.scalars(ordered_stmt).all())
        filtered_rows: list[tuple[Policy, bool, list[str]]] = []
        for p in all_rows:
            is_baseline_pack, baseline_frameworks = _baseline_pack_metadata(p.document)
            if is_baseline_pack:
                filtered_rows.append((p, is_baseline_pack, baseline_frameworks))
        total = len(filtered_rows)
        rows_with_meta = filtered_rows[offset : offset + limit]
    else:
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        page_rows = list(db.scalars(ordered_stmt.offset(offset).limit(limit)).all())
        rows_with_meta = [(p, *_baseline_pack_metadata(p.document)) for p in page_rows]

    items: list[PolicySummary] = []
    for p, is_baseline_pack, baseline_frameworks in rows_with_meta:
        coverage, warnings = _baseline_pack_validation(p.document)
        items.append(
            PolicySummary(
                id=str(p.id),
                name=p.name,
                description=p.description,
                schema_version=p.schema_version,
                is_active=bool(p.is_active),
                is_baseline_pack=is_baseline_pack,
                baseline_frameworks=baseline_frameworks,
                baseline_pack_coverage=coverage if is_baseline_pack else {},
                baseline_pack_validation=warnings if is_baseline_pack else [],
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
        )

    return PoliciesListResponse(
        items=items,
        limit=int(limit),
        offset=int(offset),
        total=int(total),
    )


@router.post(
    "/admin/policies/bulk-action",
    response_model=PolicyBulkActionResponse,
)
def bulk_policy_action(
    request: Request,
    payload: PolicyBulkActionRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PolicyBulkActionResponse:
    parsed_ids: list[uuid.UUID] = []
    seen_ids: set[uuid.UUID] = set()
    invalid_ids: list[str] = []
    for raw_id in payload.policy_ids:
        try:
            policy_id = uuid.UUID(str(raw_id))
        except Exception:
            invalid_ids.append(str(raw_id))
            continue
        if policy_id in seen_ids:
            continue
        seen_ids.add(policy_id)
        parsed_ids.append(policy_id)

    if invalid_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "One or more policy_ids are not valid UUIDs",
                "invalid_ids": invalid_ids,
            },
        )
    if not parsed_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="policy_ids must not be empty"
        )

    policies = list(
        db.scalars(
            select(Policy).where(Policy.tenant_id == tenant.id, Policy.id.in_(parsed_ids))
        ).all()
    )
    policies_by_id = {policy.id: policy for policy in policies}
    matched_policy_ids = [policy.id for policy in policies]
    not_found_ids = [str(policy_id) for policy_id in parsed_ids if policy_id not in policies_by_id]

    affected_device_ids = _device_ids_for_policies(
        db, tenant_id=tenant.id, policy_ids=matched_policy_ids
    )
    now = utcnow()
    updated = 0
    deleted = 0

    if payload.action == "delete":
        deleted = len(policies)
        for policy in policies:
            db.delete(policy)
    else:
        target_active = payload.action == "activate"
        for policy in policies:
            if bool(policy.is_active) != target_active:
                policy.is_active = target_active
                policy.updated_at = now
                db.add(policy)
                updated += 1

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="policy.bulk_action",
        target_type="policy",
        target_id=str(tenant.id),
        data={
            "operation": payload.action,
            "requested": len(parsed_ids),
            "matched": len(matched_policy_ids),
            "updated": updated,
            "deleted": deleted,
            "not_found_ids": not_found_ids,
            "policy_ids": [str(policy_id) for policy_id in parsed_ids],
        },
    )

    db.commit()
    _invalidate_device_policies(db, affected_device_ids)
    return PolicyBulkActionResponse(
        action=payload.action,
        requested=len(parsed_ids),
        matched=len(matched_policy_ids),
        updated=updated,
        deleted=deleted,
        not_found_ids=not_found_ids,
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
    is_baseline_pack, baseline_frameworks = _baseline_pack_metadata(policy.document)
    coverage, warnings = _baseline_pack_validation(policy.document)

    return PolicyDetailResponse(
        id=str(policy.id),
        name=policy.name,
        description=policy.description,
        schema_version=policy.schema_version,
        is_active=bool(policy.is_active),
        is_baseline_pack=is_baseline_pack,
        baseline_frameworks=baseline_frameworks,
        baseline_pack_coverage=coverage if is_baseline_pack else {},
        baseline_pack_validation=warnings if is_baseline_pack else [],
        created_at=policy.created_at,
        updated_at=policy.updated_at,
        document=policy.document or {},
    )


@router.delete(
    "/admin/policies/{policy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_policy(
    request: Request,
    policy_id: uuid.UUID = Path(..., description="Policy UUID"),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    policy = db.scalar(select(Policy).where(Policy.id == policy_id, Policy.tenant_id == tenant.id))
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    affected_device_ids = _device_ids_for_policies(db, tenant_id=tenant.id, policy_ids=[policy.id])
    policy_name = policy.name
    db.delete(policy)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="policy.delete",
        target_type="policy",
        target_id=str(policy_id),
        data={
            "name": policy_name,
            "affected_devices": len(affected_device_ids),
        },
    )
    db.commit()
    _invalidate_device_policies(db, affected_device_ids)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/admin/policies/{policy_id}/compliance-validate",
    response_model=PolicyComplianceValidationResponse,
)
def validate_policy_compliance(
    policy_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _principal: AdminPrincipal | UserPrincipal = Depends(require_admin),
) -> PolicyComplianceValidationResponse:
    policy = db.scalar(select(Policy).where(Policy.id == policy_id, Policy.tenant_id == tenant.id))
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    is_baseline_pack, baseline_frameworks = _baseline_pack_metadata(policy.document)
    coverage, warnings = _baseline_pack_validation(policy.document)
    errors: list[str] = []
    if is_baseline_pack and int(coverage.get("unmapped_resources", 0)) > 0 and _is_production_env():
        errors.append(
            "baseline pack activation is blocked in production until all resources map to controls"
        )
    return PolicyComplianceValidationResponse(
        policy_id=str(policy.id),
        is_baseline_pack=is_baseline_pack,
        baseline_frameworks=baseline_frameworks,
        baseline_pack_coverage=coverage if is_baseline_pack else {},
        warnings=warnings if is_baseline_pack else [],
        errors=errors,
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
    is_baseline_pack, baseline_frameworks = _baseline_pack_metadata(normalized_doc)
    coverage, warnings = _baseline_pack_validation(normalized_doc)
    compliance_warnings: list[str] = []
    if is_baseline_pack and warnings:
        compliance_warnings.extend(warnings)
        if (
            payload.is_active
            and _is_production_env()
            and int(coverage.get("unmapped_resources", 0)) > 0
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "baseline pack activation blocked in production: unmapped resources",
                    "policy_name": payload.name,
                    "baseline_frameworks": baseline_frameworks,
                    "baseline_pack_coverage": coverage,
                    "errors": warnings,
                },
            )

    if existing:
        existing.description = payload.description
        existing.schema_version = payload.schema_version
        existing.document = normalized_doc
        existing.is_active = payload.is_active
        existing.updated_at = utcnow()
        db.add(existing)
        policy_id = str(existing.id)
        sync_policy_resource_controls(
            db, tenant_id=tenant.id, policy_id=existing.id, document=normalized_doc
        )
        sync_policy_dependency_refs(
            db, tenant_id=tenant.id, policy_id=existing.id, document=normalized_doc
        )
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
        sync_policy_resource_controls(
            db, tenant_id=tenant.id, policy_id=policy.id, document=normalized_doc
        )
        sync_policy_dependency_refs(
            db, tenant_id=tenant.id, policy_id=policy.id, document=normalized_doc
        )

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
            "is_baseline_pack": bool(is_baseline_pack),
            "baseline_pack_coverage": coverage if is_baseline_pack else None,
        },
    )

    db.commit()
    affected_device_ids = _device_ids_for_policies(
        db, tenant_id=tenant.id, policy_ids=[uuid.UUID(policy_id)]
    )
    _invalidate_device_policies(db, affected_device_ids)
    return UpsertPolicyResponse(
        policy_id=policy_id,
        name=payload.name,
        is_active=payload.is_active,
        compliance_warnings=compliance_warnings,
    )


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
