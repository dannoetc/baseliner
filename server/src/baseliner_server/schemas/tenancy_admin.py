"""Admin schemas for tenant lifecycle + admin key management."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TenantSummary(BaseModel):
    id: str
    name: str
    created_at: datetime
    is_active: bool


class CreateTenantRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    is_active: bool = True


class CreateTenantResponse(BaseModel):
    tenant: TenantSummary


class TenantsListResponse(BaseModel):
    items: list[TenantSummary]


class UpdateTenantRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class UpdateTenantResponse(BaseModel):
    tenant: TenantSummary


class AdminKeySummary(BaseModel):
    id: str
    tenant_id: str
    scope: str
    created_at: datetime
    revoked_at: datetime | None = None
    note: str | None = None


class IssueAdminKeyRequest(BaseModel):
    tenant_id: str | None = None
    scope: str = Field("tenant_admin", description="superadmin or tenant_admin")
    note: str | None = None


class IssueAdminKeyResponse(BaseModel):
    key_id: str
    tenant_id: str
    scope: str
    created_at: datetime
    note: str | None = None

    # Returned only once.
    admin_key: str

    # Backward-compat alias (older clients/tests expect `token`).
    token: str


class AdminKeysListResponse(BaseModel):
    items: list[AdminKeySummary]
    total: int
    limit: int
    offset: int


class AdminKeyResponse(BaseModel):
    admin_key: AdminKeySummary


class TenantInfo(BaseModel):
    id: str
    name: str | None = None


class OIDCAdminInfo(BaseModel):
    """OIDC admin (superadmin via OIDC) user information."""

    user_id: str
    email: str | None = None
    display_name: str | None = None


class WhoAmIResponse(BaseModel):
    """Identity/tenancy debugging endpoint.

    `tenant_id` is kept for backward compatibility and matches `effective_tenant_id`.
    """

    tenant_id: str
    effective_tenant_id: str
    requested_tenant_id: str | None = None
    tenant_mismatch: bool = False
    tenant: TenantInfo | None = None
    admin_key: AdminKeySummary | None = None  # None if OIDC superadmin
    oidc_admin: OIDCAdminInfo | None = None  # Present if OIDC superadmin
