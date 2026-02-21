from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from baseliner_server.schemas.tenancy_admin import AdminKeySummary


class MembershipOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str | None = None
    role: str
    created_at: datetime


class SelectedTenant(BaseModel):
    id: uuid.UUID
    name: str | None = None
    role: str


class UserPrincipalOut(BaseModel):
    principal_type: Literal["user"] = "user"
    user_id: uuid.UUID
    email: str | None
    display_name: str | None
    selected_tenant_id: uuid.UUID | None
    memberships: list[MembershipOut]


class AdminPrincipalOut(BaseModel):
    principal_type: Literal["admin"] = "admin"
    effective_tenant_id: str
    requested_tenant_id: str | None = None
    tenant_mismatch: bool = False
    admin_key: AdminKeySummary | None = None
    oidc_admin: dict[str, str | None] | None = None


class ServiceKeyPrincipalOut(BaseModel):
    principal_type: Literal["service_key"] = "service_key"
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


class WhoAmIResponse(BaseModel):
    principal_type: Literal["admin", "user", "service_key"]
    user: UserPrincipalOut | None = None
    admin: AdminPrincipalOut | None = None
    service_key: ServiceKeyPrincipalOut | None = None


class TenantMembershipsResponse(BaseModel):
    memberships: list[MembershipOut]


class CurrentTenantResponse(BaseModel):
    tenant: SelectedTenant


class SetTenantRequest(BaseModel):
    tenant_id: uuid.UUID


class DiscoverTenantSummary(BaseModel):
    id: uuid.UUID
    name: str | None = None


class AuthDiscoverRequest(BaseModel):
    identifier: str


class AuthDiscoverResponse(BaseModel):
    mode: Literal["oidc", "choose_tenant", "password_disabled"]
    tenant: DiscoverTenantSummary | None = None
    tenants: list[DiscoverTenantSummary] | None = None
    issuer_url: str | None = None
    client_id: str | None = None
    login_url: str | None = None
    error: str | None = None
