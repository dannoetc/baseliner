from fastapi import APIRouter, Depends, HTTPException, status

from baseliner_server.api.deps import get_principal
from baseliner_server.core.config import settings
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.schemas.auth import (
    AdminPrincipalOut,
    CurrentTenantResponse,
    MembershipOut,
    SelectedTenant,
    ServiceKeyPrincipalOut,
    TenantMembershipsResponse,
    UserPrincipalOut,
    WhoAmIResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/whoami", response_model=WhoAmIResponse)
def whoami(principal=Depends(get_principal)) -> WhoAmIResponse:
    if isinstance(principal, AdminPrincipal):
        admin_key = principal.admin_key
        return WhoAmIResponse(
            principal_type="admin",
            admin=AdminPrincipalOut(
                effective_tenant_id=principal.effective_tenant_id,
                requested_tenant_id=principal.requested_tenant_id,
                tenant_mismatch=principal.tenant_mismatch,
                admin_key={
                    "id": str(admin_key.id),
                    "tenant_id": str(admin_key.tenant_id),
                    "scope": admin_key.scope,
                    "created_at": admin_key.created_at,
                    "revoked_at": admin_key.revoked_at,
                    "note": admin_key.note,
                },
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


@router.get("/tenants", response_model=TenantMembershipsResponse)
def list_tenants(principal=Depends(get_principal)) -> TenantMembershipsResponse:
    if not isinstance(principal, UserPrincipal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User principal required")

    return TenantMembershipsResponse(
        memberships=[
            MembershipOut(
                tenant_id=m.tenant_id,
                role=getattr(m.role, "value", m.role),
                created_at=m.created_at,
            )
            for m in principal.memberships
        ]
    )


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
