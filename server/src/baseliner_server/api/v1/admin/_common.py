from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from baseliner_server.api.deps import _enforce_tenant_active
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.rbac import assert_tenant_admin_or_owner
from baseliner_server.core.scopes import require_scope
from baseliner_server.core.tenancy import TenantScopedSession
from baseliner_server.db.models import (
    AdminScope,
    DeviceGroup,
    DeviceGroupMembership,
    Policy,
    PolicyAssignment,
    PolicyDependencyRef,
    Tenant,
)
from baseliner_server.services.policy_cache import (
    mark_device_policies_invalidated,
)
from baseliner_server.services.policy_dependencies import (
    SCRIPT_ITEM_DEPENDENCY,
    SOFTWARE_ITEM_DEPENDENCY,
    policy_dependency_index_available,
    policy_ids_for_dependency,
)


def _status(v: Any) -> str | None:
    if v is None:
        return None
    return v.value if hasattr(v, "value") else str(v)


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
    mark_device_policies_invalidated(db, device_ids=device_ids)
    db.commit()


def _device_ids_for_policies(
    db: Session, *, tenant_id: uuid.UUID | None, policy_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    if not policy_ids:
        return []
    assignment_stmt = select(PolicyAssignment).where(
        PolicyAssignment.policy_id.in_(policy_ids),
        PolicyAssignment.active.is_(True),
    )
    if tenant_id is not None:
        assignment_stmt = assignment_stmt.where(PolicyAssignment.tenant_id == tenant_id)

    assignments = db.scalars(assignment_stmt).all()
    device_ids: set[uuid.UUID] = set()
    group_ids: list[uuid.UUID] = []
    for assignment in assignments:
        if assignment.device_id is not None:
            device_ids.add(assignment.device_id)
        if assignment.group_id is not None:
            group_ids.append(assignment.group_id)

    if group_ids:
        membership_stmt = select(DeviceGroupMembership.device_id).where(
            DeviceGroupMembership.group_id.in_(group_ids),
            DeviceGroupMembership.matched.is_(True),
        )
        if tenant_id is not None:
            membership_stmt = membership_stmt.where(DeviceGroupMembership.tenant_id == tenant_id)
        device_ids.update(db.scalars(membership_stmt).all())

    return list(device_ids)


def _invalidate_policies_for_script_item(
    db: Session, *, script_item_id: uuid.UUID, tenant_id: uuid.UUID | None = None
) -> None:
    if policy_dependency_index_available(db):
        normalized_script_id = str(script_item_id).strip().lower()
        if tenant_id is None:
            policy_ids = db.scalars(
                select(Policy.id)
                .join_from(Policy, PolicyDependencyRef, PolicyDependencyRef.policy_id == Policy.id)
                .where(
                    Policy.is_active.is_(True),
                    PolicyDependencyRef.dependency_type == SCRIPT_ITEM_DEPENDENCY,
                    PolicyDependencyRef.dependency_id == normalized_script_id,
                )
            ).all()
        else:
            policy_ids = (
                policy_ids_for_dependency(
                    db,
                    tenant_id=tenant_id,
                    dependency_type=SCRIPT_ITEM_DEPENDENCY,
                    dependency_id=script_item_id,
                )
                or []
            )
    else:
        script_id = str(script_item_id)
        candidate_stmt = select(Policy).where(Policy.is_active.is_(True))
        if tenant_id is not None:
            candidate_stmt = candidate_stmt.where(Policy.tenant_id == tenant_id)
        candidates = db.scalars(candidate_stmt).all()

        policy_ids = []
        for policy in candidates:
            resources = (policy.document or {}).get("resources") or []
            for resource in resources:
                if not isinstance(resource, dict):
                    continue
                for key in (
                    "pre_install_ref",
                    "post_install_ref",
                    "detect_ref",
                    "remediate_ref",
                    "uninstall_ref",
                ):
                    ref = resource.get(key)
                    if isinstance(ref, dict) and str(ref.get("id") or "") == script_id:
                        policy_ids.append(policy.id)
                        break
                else:
                    continue
                break

    _invalidate_device_policies(
        db, _device_ids_for_policies(db, tenant_id=tenant_id, policy_ids=policy_ids)
    )


def _invalidate_policies_for_software_item(
    db: Session, *, software_item_id: uuid.UUID, tenant_id: uuid.UUID | None = None
) -> None:
    if policy_dependency_index_available(db):
        normalized_software_id = str(software_item_id).strip().lower()
        if tenant_id is None:
            policy_ids = db.scalars(
                select(Policy.id)
                .join_from(Policy, PolicyDependencyRef, PolicyDependencyRef.policy_id == Policy.id)
                .where(
                    Policy.is_active.is_(True),
                    PolicyDependencyRef.dependency_type == SOFTWARE_ITEM_DEPENDENCY,
                    PolicyDependencyRef.dependency_id == normalized_software_id,
                )
            ).all()
        else:
            policy_ids = (
                policy_ids_for_dependency(
                    db,
                    tenant_id=tenant_id,
                    dependency_type=SOFTWARE_ITEM_DEPENDENCY,
                    dependency_id=software_item_id,
                )
                or []
            )
    else:
        target = str(software_item_id)
        candidate_stmt = select(Policy).where(Policy.is_active.is_(True))
        if tenant_id is not None:
            candidate_stmt = candidate_stmt.where(Policy.tenant_id == tenant_id)
        candidates = db.scalars(candidate_stmt).all()

        policy_ids = []
        for policy in candidates:
            resources = (policy.document or {}).get("resources") or []
            for resource in resources:
                if not isinstance(resource, dict):
                    continue
                if str(resource.get("type") or "").strip().lower() != "software.library_item":
                    continue
                if str(resource.get("id") or "") == target:
                    policy_ids.append(policy.id)
                    break

    _invalidate_device_policies(
        db, _device_ids_for_policies(db, tenant_id=tenant_id, policy_ids=policy_ids)
    )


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
