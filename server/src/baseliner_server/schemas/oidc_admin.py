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


class GlobalOIDCSettings(BaseModel):
    enabled: bool
    required_for_admin: bool
    allow_admin_keys_with_oidc: bool
    allow_oidc_admin_key_fallback: bool
    issuer: str | None = None
    audience: str | None = None
    jwks_url: str | None = None
    discovery_url: str | None = None
    jwks_cache_seconds: int | None = None
    clock_skew_seconds: int | None = None
    superadmin_groups: str | None = None
    superadmin_claim: str | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None


class UpsertGlobalOIDCSettingsRequest(BaseModel):
    enabled: bool | None = None
    required_for_admin: bool | None = None
    allow_admin_keys_with_oidc: bool | None = None
    allow_oidc_admin_key_fallback: bool | None = None
    issuer: str | None = None
    audience: str | None = None
    jwks_url: str | None = None
    discovery_url: str | None = None
    jwks_cache_seconds: int | None = None
    clock_skew_seconds: int | None = None
    superadmin_groups: str | None = None
    superadmin_claim: str | None = None


class UpsertGlobalOIDCSettingsResponse(BaseModel):
    settings: GlobalOIDCSettings


class OIDCDiscoveryResponse(BaseModel):
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    issuer: str
    supported_scopes: list[str] | None = None
