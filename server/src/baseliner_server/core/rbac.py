from __future__ import annotations

import uuid

from fastapi import HTTPException, status

from baseliner_server.core.principals import (
    AdminPrincipal,
    ServiceKeyPrincipal,
    UserPrincipal,
)
from baseliner_server.core.scopes import require_scope
from baseliner_server.db.models import AdminScope, MembershipRole


def assert_tenant_admin_or_owner(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal, tenant_id: uuid.UUID
) -> None:
    """Enforce that the caller can administer the given tenant.

    - Superadmin admin keys can manage any tenant
    - Tenant-admin keys are limited to their tenant
    - User principals must have selected the tenant *and* hold owner/admin role
    """

    if isinstance(principal, AdminPrincipal):
        scope_val = getattr(principal.admin_key, "scope", AdminScope.tenant_admin)
        scope = scope_val if isinstance(scope_val, AdminScope) else AdminScope(str(scope_val))
        if scope == AdminScope.superadmin:
            return
        effective_tenant_raw = getattr(principal, "effective_tenant_id", None)
        if effective_tenant_raw:
            try:
                effective_tenant_id = uuid.UUID(str(effective_tenant_raw))
            except Exception:
                effective_tenant_id = principal.admin_key.tenant_id
        else:
            effective_tenant_id = principal.admin_key.tenant_id
        if effective_tenant_id != tenant_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant mismatch")
        return

    if isinstance(principal, ServiceKeyPrincipal):
        # Service keys are least-privilege: they must be explicitly scoped at the endpoint.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Service keys cannot perform tenant-admin actions",
        )

    if isinstance(principal, UserPrincipal):
        if principal.selected_tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Tenant not accessible"
            )
        membership = next((m for m in principal.memberships if m.tenant_id == tenant_id), None)
        if membership and membership.role in {MembershipRole.owner, MembershipRole.admin}:
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


def assert_tenant_admin_or_owner_or_scoped_service_key(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal,
    tenant_id: uuid.UUID,
    scope: str,
) -> None:
    """Allow tenant-admin behavior for admins/users, or service keys with an explicit scope.

    This helps prevent accidentally granting broad admin powers to service keys.
    """

    if isinstance(principal, ServiceKeyPrincipal):
        if principal.tenant_id != tenant_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant mismatch")
        require_scope(principal, scope)
        return

    assert_tenant_admin_or_owner(principal, tenant_id)
