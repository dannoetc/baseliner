"""Admin schemas for tenant-scoped OIDC settings."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TenantOIDCSettingsBase(BaseModel):
    enabled: bool = False
    issuer_url: str | None = None
    client_id: str | None = None
    scopes: str | None = None
    email_claim: str | None = None
    name_claim: str | None = None
    groups_claim: str | None = None
    allowed_domains: list[str] = Field(default_factory=list)
    required_groups: list[str] = Field(default_factory=list)
    role_mappings: dict[str, str] = Field(default_factory=dict)


class TenantOIDCSettingsResponse(TenantOIDCSettingsBase):
    tenant_id: str
    has_client_secret: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None


class UpsertTenantOIDCSettingsRequest(BaseModel):
    enabled: bool | None = None
    issuer_url: str | None = None
    client_id: str | None = None
    client_secret: str | None = None
    scopes: str | None = None
    email_claim: str | None = None
    name_claim: str | None = None
    groups_claim: str | None = None
    allowed_domains: list[str] | None = None
    required_groups: list[str] | None = None
    role_mappings: dict[str, str] | None = None


class UpsertTenantOIDCSettingsResponse(BaseModel):
    settings: TenantOIDCSettingsResponse


class OIDCDiscoveryResponse(BaseModel):
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    issuer: str
    supported_scopes: list[str] | None = None
