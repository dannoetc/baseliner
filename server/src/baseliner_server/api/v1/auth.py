import uuid
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baseliner_server.api.deps import get_db, get_principal
from baseliner_server.core.config import settings
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.session import encode_session
from baseliner_server.db.models import Tenant, TenantMembership, TenantOIDCSettings, User
from baseliner_server.schemas.auth import (
    AdminPrincipalOut,
    AuthDiscoverRequest,
    AuthDiscoverResponse,
    CurrentTenantResponse,
    DiscoverTenantSummary,
    MembershipOut,
    SelectedTenant,
    ServiceKeyPrincipalOut,
    SetTenantRequest,
    TenantMembershipsResponse,
    UserPrincipalOut,
    WhoAmIResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_SESSION_COOKIE = "baseliner_session"


@router.get("/whoami", response_model=WhoAmIResponse)
def whoami(principal=Depends(get_principal)) -> WhoAmIResponse:
    if isinstance(principal, AdminPrincipal):
        admin_key = principal.admin_key
        admin_key_out = None
        if admin_key is not None:
            admin_key_out = {
                "id": str(admin_key.id),
                "tenant_id": str(admin_key.tenant_id),
                "scope": admin_key.scope,
                "created_at": admin_key.created_at,
                "revoked_at": admin_key.revoked_at,
                "note": admin_key.note,
            }
        oidc_admin_out = None
        if principal.user_id is not None and admin_key is None:
            oidc_admin_out = {
                "user_id": str(principal.user_id),
                "email": principal.user_email,
                "display_name": principal.user_display_name,
            }
        return WhoAmIResponse(
            principal_type="admin",
            admin=AdminPrincipalOut(
                effective_tenant_id=principal.effective_tenant_id,
                requested_tenant_id=principal.requested_tenant_id,
                tenant_mismatch=principal.tenant_mismatch,
                admin_key=admin_key_out,
                oidc_admin=oidc_admin_out,
            ),
        )

    if isinstance(principal, ServiceKeyPrincipal):
        key = principal.key
        return WhoAmIResponse(
            principal_type="service_key",
            service_key=ServiceKeyPrincipalOut(
                id=key.id,
                tenant_id=key.tenant_id,
                name=key.name,
                prefix=key.prefix,
                scopes=list(key.scopes or []),
                created_at=key.created_at,
                revoked_at=key.revoked_at,
                last_used_at=key.last_used_at,
            ),
        )

    if isinstance(principal, UserPrincipal):
        return WhoAmIResponse(
            principal_type="user",
            user=UserPrincipalOut(
                user_id=principal.user_id,
                email=principal.email,
                display_name=principal.display_name,
                selected_tenant_id=principal.selected_tenant_id,
                memberships=[
                    MembershipOut(
                        tenant_id=m.tenant_id,
                        tenant_name=m.tenant_name,
                        role=getattr(m.role, "value", m.role),
                        created_at=m.created_at,
                    )
                    for m in principal.memberships
                ],
            ),
        )

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unknown principal"
    )


def _available_tenants_from_user(principal: UserPrincipal) -> list[dict[str, str | None]]:
    return [
        {
            "id": str(m.tenant_id),
            "name": m.tenant_name,
            "role": getattr(m.role, "value", m.role),
        }
        for m in principal.memberships
    ]


def _coerce_created_at(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@router.get("/tenants", response_model=TenantMembershipsResponse)
def list_tenants(
    principal=Depends(get_principal),
    db: Session = Depends(get_db),
) -> TenantMembershipsResponse:
    if isinstance(principal, UserPrincipal):
        return TenantMembershipsResponse(
            memberships=[
                MembershipOut(
                    tenant_id=m.tenant_id,
                    tenant_name=m.tenant_name,
                    role=getattr(m.role, "value", m.role),
                    created_at=m.created_at,
                )
                for m in principal.memberships
            ]
        )

    if isinstance(principal, AdminPrincipal):
        scope_raw = getattr(getattr(principal, "admin_key", None), "scope", "superadmin")
        scope = str(getattr(scope_raw, "value", scope_raw))
        if scope == "superadmin":
            tenants = (
                db.execute(
                    select(Tenant).where(Tenant.is_active.is_(True)).order_by(Tenant.name.asc())
                )
                .scalars()
                .all()
            )
            return TenantMembershipsResponse(
                memberships=[
                    MembershipOut(
                        tenant_id=tenant.id,
                        tenant_name=tenant.name,
                        role="superadmin",
                        created_at=_coerce_created_at(tenant.created_at),
                    )
                    for tenant in tenants
                ]
            )

        try:
            effective_tenant_id = uuid.UUID(str(principal.effective_tenant_id))
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tenant")

        tenant = db.get(Tenant, effective_tenant_id)
        if tenant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

        role = str(getattr(principal.admin_key.scope, "value", principal.admin_key.scope))
        created_at = _coerce_created_at(principal.admin_key.created_at)
        return TenantMembershipsResponse(
            memberships=[
                MembershipOut(
                    tenant_id=tenant.id,
                    tenant_name=tenant.name,
                    role=role,
                    created_at=created_at,
                )
            ]
        )

    if isinstance(principal, ServiceKeyPrincipal):
        tenant = db.get(Tenant, principal.key.tenant_id)
        return TenantMembershipsResponse(
            memberships=[
                MembershipOut(
                    tenant_id=principal.key.tenant_id,
                    tenant_name=getattr(tenant, "name", None),
                    role="service_key",
                    created_at=_coerce_created_at(principal.key.created_at),
                )
            ]
        )

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unsupported principal")


@router.get("/tenant", response_model=CurrentTenantResponse)
def current_tenant(principal=Depends(get_principal)) -> CurrentTenantResponse:
    if not isinstance(principal, UserPrincipal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User principal required")

    if principal.selected_tenant_id is None:
        if principal.memberships:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Tenant selection required",
                    "required_header": settings.oidc_tenant_header,
                    "available_tenants": _available_tenants_from_user(principal),
                },
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="User has no tenant memberships"
        )

    membership = next(
        (m for m in principal.memberships if m.tenant_id == principal.selected_tenant_id), None
    )
    tenant_name = getattr(membership, "tenant_name", None) if membership else None
    tenant_role = getattr(membership.role, "value", membership.role) if membership else None

    return CurrentTenantResponse(
        tenant=SelectedTenant(
            id=principal.selected_tenant_id,
            name=tenant_name,
            role=tenant_role or "",
        )
    )


@router.post("/tenant", response_model=CurrentTenantResponse)
def set_tenant(
    payload: SetTenantRequest,
    request: Request,
    response: Response,
    principal=Depends(get_principal),
) -> CurrentTenantResponse:
    if not isinstance(principal, UserPrincipal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User principal required")

    membership = next((m for m in principal.memberships if m.tenant_id == payload.tenant_id), None)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant not accessible")

    session_token = encode_session(
        {
            "sub": str(principal.user_id),
            "tenant_id": str(payload.tenant_id),
        },
        ttl_seconds=settings.oidc_session_ttl_seconds,
        secret=settings.session_secret_key,
    )
    response.set_cookie(
        _SESSION_COOKIE,
        session_token,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        max_age=settings.oidc_session_ttl_seconds,
    )

    return CurrentTenantResponse(
        tenant=SelectedTenant(
            id=payload.tenant_id,
            name=membership.tenant_name,
            role=getattr(membership.role, "value", membership.role),
        )
    )


def _build_login_url(tenant_id: str, identifier: str) -> str:
    return f"/auth/login?{urlencode({'tenant_id': tenant_id, 'login_hint': identifier})}"


@router.post("/discover", response_model=AuthDiscoverResponse)
def discover_auth(
    payload: AuthDiscoverRequest,
    db: Session = Depends(get_db),
) -> AuthDiscoverResponse:
    identifier = payload.identifier.strip()
    if not identifier:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Identifier required")

    identifier_lower = identifier.lower()
    tenants_by_id: dict[str, tuple[Tenant, TenantOIDCSettings]] = {}

    membership_stmt = (
        select(Tenant, TenantOIDCSettings)
        .join(TenantOIDCSettings, TenantOIDCSettings.tenant_id == Tenant.id)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .join(User, User.id == TenantMembership.user_id)
        .where(func.lower(User.email) == identifier_lower)
        .where(Tenant.is_active.is_(True))
        .where(TenantOIDCSettings.enabled.is_(True))
    )
    for tenant, settings_row in db.execute(membership_stmt).all():
        tenants_by_id[str(tenant.id)] = (tenant, settings_row)

    if "@" in identifier_lower:
        domain = identifier_lower.split("@", 1)[1].strip()
        if domain:
            domain_stmt = (
                select(Tenant, TenantOIDCSettings)
                .join(TenantOIDCSettings, TenantOIDCSettings.tenant_id == Tenant.id)
                .where(Tenant.is_active.is_(True))
                .where(TenantOIDCSettings.enabled.is_(True))
            )
            for tenant, settings_row in db.execute(domain_stmt).all():
                allowed_domains = [d.lower() for d in (settings_row.allowed_domains or [])]
                if domain in allowed_domains:
                    tenants_by_id.setdefault(str(tenant.id), (tenant, settings_row))

    tenants = list(tenants_by_id.values())

    if not tenants:
        return AuthDiscoverResponse(
            mode="password_disabled", error="SSO not configured for this user"
        )

    if len(tenants) > 1:
        return AuthDiscoverResponse(
            mode="choose_tenant",
            tenants=[
                DiscoverTenantSummary(id=tenant.id, name=tenant.name) for tenant, _ in tenants
            ],
        )

    tenant, settings_row = tenants[0]
    login_url = _build_login_url(str(tenant.id), identifier)
    return AuthDiscoverResponse(
        mode="oidc",
        tenant=DiscoverTenantSummary(id=tenant.id, name=tenant.name),
        issuer_url=settings_row.issuer_url,
        client_id=settings_row.client_id,
        login_url=login_url,
    )
