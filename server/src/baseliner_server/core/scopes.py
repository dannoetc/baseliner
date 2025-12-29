from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from fastapi import HTTPException, status

from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal

SERVICE_API_KEY_SCOPES = {
    "devices:read",
    "devices:write",
    "policies:read",
    "policies:write",
    "tokens:revoke",
    "tenants:members:read",
    "tenants:members:write",
    "software:read",
    "software:write",
}


def _is_service_principal(principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal) -> bool:
    return isinstance(principal, ServiceKeyPrincipal)


def has_scope(principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal, scope: str) -> bool:
    if not _is_service_principal(principal):
        return True
    service_principal = cast(ServiceKeyPrincipal, principal)
    return scope in service_principal.scopes


def require_scope(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal, scope: str
) -> None:
    if not _is_service_principal(principal):
        return
    service_principal = cast(ServiceKeyPrincipal, principal)
    if scope not in service_principal.scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": "Missing required scope", "required_scope": scope},
        )


def require_any_scope(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal, scopes: Iterable[str]
) -> None:
    if not _is_service_principal(principal):
        return
    service_principal = cast(ServiceKeyPrincipal, principal)
    for scope in scopes:
        if scope in service_principal.scopes:
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"message": "Missing required scope", "required_scopes": list(scopes)},
    )
