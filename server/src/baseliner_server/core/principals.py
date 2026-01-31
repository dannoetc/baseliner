from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from baseliner_server.db.models import AdminKey, MembershipRole, ServiceApiKey, TenantMembership


@dataclass
class AdminPrincipal:
    admin_key: AdminKey | None  # None if authenticated via OIDC superadmin
    requested_tenant_id: str | None
    effective_tenant_id: str
    tenant_mismatch: bool
    # OIDC user info (present if authenticated via OIDC)
    user_id: uuid.UUID | None = None
    user_email: str | None = None
    user_display_name: str | None = None


@dataclass
class UserMembership:
    tenant_id: uuid.UUID
    role: MembershipRole
    created_at: datetime
    tenant_name: str | None = None


@dataclass
class UserPrincipal:
    user_id: uuid.UUID
    email: str | None
    display_name: str | None
    memberships: list[UserMembership]
    selected_tenant_id: uuid.UUID | None

    @classmethod
    def from_memberships(
        cls,
        *,
        user_id: uuid.UUID,
        email: str | None,
        display_name: str | None,
        memberships: list[TenantMembership],
        selected_tenant_id: uuid.UUID | None,
    ) -> "UserPrincipal":
        return cls(
            user_id=user_id,
            email=email,
            display_name=display_name,
            memberships=[
                UserMembership(
                    tenant_id=m.tenant_id,
                    role=m.role,
                    created_at=m.created_at,
                    tenant_name=getattr(getattr(m, "tenant", None), "name", None),
                )
                for m in memberships
            ],
            selected_tenant_id=selected_tenant_id,
        )


@dataclass
class ServiceKeyPrincipal:
    key: ServiceApiKey
    tenant_id: uuid.UUID
    scopes: list[str]
    name: str
