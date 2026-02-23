from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, selectinload
from starlette.requests import Request

from baseliner_server.api.deps import (
    _enforce_tenant_active,
    generate_service_api_key_token,
    get_admin_key,
    get_admin_tenant_context,
    get_db,
    get_principal,
    get_scoped_session,
    hash_admin_key,
    hash_service_api_key,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.scopes import SERVICE_API_KEY_SCOPES, require_scope
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    MembershipRole,
    ServiceApiKey,
    Tenant,
    TenantMembership,
    User,
)
from baseliner_server.schemas.membership_admin import (
    RemoveTenantMemberResponse,
    TenantMember,
    TenantMembershipResponse,
    TenantMembersListResponse,
    UpdateTenantMemberRoleRequest,
    UpsertTenantMemberRequest,
)
from baseliner_server.schemas.service_keys import (
    CreateServiceApiKeyRequest,
    CreateServiceApiKeyResponse,
    RotateServiceApiKeyResponse,
    ServiceApiKeyListResponse,
    ServiceApiKeySummary,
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
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.compliance_controls import (
    ensure_default_baseline_packs_seed,
    ensure_default_controls_seed,
)
from baseliner_server.services.identity import (
    MultipleUsersFound,
    find_user_by_email,
    find_user_by_identity,
)

from ._common import (
    _actor_id,
    _actor_type,
    _audit_actor,
    _get_tenant_or_404,
    _get_tenant_or_404_with_service_scope,
)

router = APIRouter(tags=["admin"])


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
    try:
        ensure_default_controls_seed(db, tenant_id=tenant.id)
        ensure_default_baseline_packs_seed(db, tenant_id=tenant.id)
    except Exception:
        # Controls table may not exist before migration; tenant creation should still succeed.
        pass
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
    response_model=None,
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
    prefix = token[len("sk_") : len("sk_") + 8]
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
# Admin keys (scoped)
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
