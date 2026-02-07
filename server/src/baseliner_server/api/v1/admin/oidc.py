from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.requests import Request

from baseliner_server.api.deps import (
    _OIDC_JWKS_CACHE,
    get_db,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.config import settings
from baseliner_server.core.oidc_secrets import encrypt_secret as encrypt_oidc_secret
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import AdminScope, Tenant, TenantOIDCSettings
from baseliner_server.schemas.oidc_admin import (
    GlobalOIDCSettings,
    OIDCDiscoveryResponse,
    TenantOIDCSettingsResponse,
    UpsertGlobalOIDCSettingsRequest,
    UpsertGlobalOIDCSettingsResponse,
    UpsertTenantOIDCSettingsRequest,
    UpsertTenantOIDCSettingsResponse,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.oidc_discovery import OIDCDiscoveryError, discover_oidc

router = APIRouter(tags=["admin"])


_GLOBAL_OIDC_META: dict[str, datetime | str | None] = {
    "updated_at": None,
    "updated_by": None,
}


def _normalize_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    return [v.strip() for v in values if v and v.strip()]


def _oidc_settings_response(
    tenant_id: uuid.UUID, row: TenantOIDCSettings | None
) -> TenantOIDCSettingsResponse:
    if row is None:
        return TenantOIDCSettingsResponse(
            tenant_id=str(tenant_id),
            enabled=False,
            issuer_url=None,
            client_id=None,
            scopes=None,
            email_claim=None,
            name_claim=None,
            groups_claim=None,
            allowed_domains=[],
            required_groups=[],
            role_mappings={},
            has_client_secret=False,
            created_at=None,
            updated_at=None,
            updated_by=None,
        )

    return TenantOIDCSettingsResponse(
        tenant_id=str(row.tenant_id),
        enabled=bool(row.enabled),
        issuer_url=row.issuer_url,
        client_id=row.client_id,
        scopes=row.scopes,
        email_claim=row.email_claim,
        name_claim=row.name_claim,
        groups_claim=row.groups_claim,
        allowed_domains=list(row.allowed_domains or []),
        required_groups=list(row.required_groups or []),
        role_mappings=dict(row.role_mappings or {}),
        has_client_secret=bool(row.client_secret_enc),
        created_at=row.created_at,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


def _normalize_opt_str(val: str | None) -> str | None:
    if val is None:
        return None
    v = val.strip()
    return v or None


def _current_global_oidc_settings() -> GlobalOIDCSettings:
    return GlobalOIDCSettings(
        enabled=bool(settings.oidc_enabled),
        required_for_admin=bool(settings.oidc_required_for_admin),
        allow_admin_keys_with_oidc=bool(settings.allow_admin_keys_with_oidc),
        allow_oidc_admin_key_fallback=bool(settings.allow_oidc_admin_key_fallback),
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
        jwks_url=settings.oidc_jwks_url,
        discovery_url=settings.oidc_discovery_url,
        jwks_cache_seconds=settings.oidc_jwks_cache_seconds,
        clock_skew_seconds=settings.oidc_clock_skew_seconds,
        superadmin_groups=settings.oidc_superadmin_groups,
        superadmin_claim=settings.oidc_superadmin_claim,
        updated_at=_GLOBAL_OIDC_META.get("updated_at"),  # type: ignore[arg-type]
        updated_by=_GLOBAL_OIDC_META.get("updated_by"),  # type: ignore[arg-type]
    )


def _merge_global_oidc_settings(
    payload: UpsertGlobalOIDCSettingsRequest,
) -> GlobalOIDCSettings:
    enabled = payload.enabled if payload.enabled is not None else settings.oidc_enabled
    required_for_admin = (
        payload.required_for_admin
        if payload.required_for_admin is not None
        else settings.oidc_required_for_admin
    )
    allow_admin_keys_with_oidc = (
        payload.allow_admin_keys_with_oidc
        if payload.allow_admin_keys_with_oidc is not None
        else settings.allow_admin_keys_with_oidc
    )
    allow_oidc_admin_key_fallback = (
        payload.allow_oidc_admin_key_fallback
        if payload.allow_oidc_admin_key_fallback is not None
        else settings.allow_oidc_admin_key_fallback
    )

    issuer = (
        _normalize_opt_str(payload.issuer) if payload.issuer is not None else settings.oidc_issuer
    )
    audience = (
        _normalize_opt_str(payload.audience)
        if payload.audience is not None
        else settings.oidc_audience
    )
    jwks_url = (
        _normalize_opt_str(payload.jwks_url)
        if payload.jwks_url is not None
        else settings.oidc_jwks_url
    )
    discovery_url = (
        _normalize_opt_str(payload.discovery_url)
        if payload.discovery_url is not None
        else settings.oidc_discovery_url
    )
    superadmin_groups = (
        _normalize_opt_str(payload.superadmin_groups)
        if payload.superadmin_groups is not None
        else settings.oidc_superadmin_groups
    )
    superadmin_claim = (
        _normalize_opt_str(payload.superadmin_claim)
        if payload.superadmin_claim is not None
        else settings.oidc_superadmin_claim
    )

    jwks_cache_seconds = (
        payload.jwks_cache_seconds
        if payload.jwks_cache_seconds is not None
        else settings.oidc_jwks_cache_seconds
    )
    clock_skew_seconds = (
        payload.clock_skew_seconds
        if payload.clock_skew_seconds is not None
        else settings.oidc_clock_skew_seconds
    )

    if required_for_admin and not enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OIDC must be enabled when required_for_admin is true",
        )

    if enabled:
        if not audience:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="audience is required when OIDC is enabled",
            )
        if not issuer and not discovery_url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="issuer or discovery_url is required when OIDC is enabled",
            )

    if jwks_cache_seconds is not None and jwks_cache_seconds < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="jwks_cache_seconds must be non-negative",
        )
    if clock_skew_seconds is not None and clock_skew_seconds < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="clock_skew_seconds must be non-negative",
        )

    return GlobalOIDCSettings(
        enabled=bool(enabled),
        required_for_admin=bool(required_for_admin),
        allow_admin_keys_with_oidc=bool(allow_admin_keys_with_oidc),
        allow_oidc_admin_key_fallback=bool(allow_oidc_admin_key_fallback),
        issuer=issuer,
        audience=audience,
        jwks_url=jwks_url,
        discovery_url=discovery_url,
        jwks_cache_seconds=jwks_cache_seconds,
        clock_skew_seconds=clock_skew_seconds,
        superadmin_groups=superadmin_groups,
        superadmin_claim=superadmin_claim,
        updated_at=_GLOBAL_OIDC_META.get("updated_at"),  # type: ignore[arg-type]
        updated_by=_GLOBAL_OIDC_META.get("updated_by"),  # type: ignore[arg-type]
    )


def _apply_global_oidc_settings(
    payload: UpsertGlobalOIDCSettingsRequest, *, updated_by: str | None
) -> GlobalOIDCSettings:
    cfg = _merge_global_oidc_settings(payload)

    settings.oidc_enabled = cfg.enabled
    settings.oidc_required_for_admin = cfg.required_for_admin
    settings.allow_admin_keys_with_oidc = cfg.allow_admin_keys_with_oidc
    settings.allow_oidc_admin_key_fallback = cfg.allow_oidc_admin_key_fallback
    settings.oidc_issuer = cfg.issuer
    settings.oidc_audience = cfg.audience
    settings.oidc_jwks_url = cfg.jwks_url
    settings.oidc_discovery_url = cfg.discovery_url
    if cfg.jwks_cache_seconds is not None:
        settings.oidc_jwks_cache_seconds = cfg.jwks_cache_seconds
        try:
            _OIDC_JWKS_CACHE.ttl_seconds = cfg.jwks_cache_seconds
            _OIDC_JWKS_CACHE.clear()
        except Exception:
            pass
    if cfg.clock_skew_seconds is not None:
        settings.oidc_clock_skew_seconds = cfg.clock_skew_seconds
    settings.oidc_superadmin_groups = cfg.superadmin_groups
    settings.oidc_superadmin_claim = cfg.superadmin_claim

    _GLOBAL_OIDC_META["updated_at"] = utcnow()
    _GLOBAL_OIDC_META["updated_by"] = updated_by

    return _current_global_oidc_settings()


# ---------------------------------------------------------------------------
# Global OIDC settings (superadmin-only)
# ---------------------------------------------------------------------------


@router.get(
    "/admin/oidc",
    response_model=GlobalOIDCSettings,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def get_global_oidc_settings_admin() -> GlobalOIDCSettings:
    return _current_global_oidc_settings()


@router.put(
    "/admin/oidc",
    response_model=UpsertGlobalOIDCSettingsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def upsert_global_oidc_settings_admin(
    payload: UpsertGlobalOIDCSettingsRequest,
    request: Request,
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> UpsertGlobalOIDCSettingsResponse:
    settings_out = _apply_global_oidc_settings(payload, updated_by=admin_actor)

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=None,
        actor_id=str(admin_actor),
        action="global_oidc.update",
        target_type="global_oidc",
        target_id="global",
        data={
            "enabled": settings_out.enabled,
            "issuer": settings_out.issuer,
            "audience": settings_out.audience,
            "required_for_admin": settings_out.required_for_admin,
        },
    )
    db.commit()

    return UpsertGlobalOIDCSettingsResponse(settings=settings_out)


@router.post(
    "/admin/oidc/test",
    response_model=OIDCDiscoveryResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def test_global_oidc_settings_admin(
    payload: UpsertGlobalOIDCSettingsRequest,
) -> OIDCDiscoveryResponse:
    issuer_url = (
        _normalize_opt_str(payload.issuer) or settings.oidc_issuer or settings.oidc_discovery_url
    )
    if not issuer_url:
        raise HTTPException(status_code=400, detail="issuer is required for discovery")

    try:
        metadata = discover_oidc(issuer_url)
    except OIDCDiscoveryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return OIDCDiscoveryResponse(
        authorization_endpoint=metadata.authorization_endpoint,
        token_endpoint=metadata.token_endpoint,
        jwks_uri=metadata.jwks_uri,
        issuer=metadata.issuer,
        supported_scopes=metadata.supported_scopes,
    )


# ---------------------------------------------------------------------------
# Tenant OIDC settings
# ---------------------------------------------------------------------------


@router.get(
    "/admin/tenants/{tenant_id}/oidc",
    response_model=TenantOIDCSettingsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def get_tenant_oidc_settings(
    tenant_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> TenantOIDCSettingsResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    row = db.get(TenantOIDCSettings, tenant_id)
    return _oidc_settings_response(tenant_id, row)


@router.put(
    "/admin/tenants/{tenant_id}/oidc",
    response_model=UpsertTenantOIDCSettingsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def upsert_tenant_oidc_settings(
    tenant_id: uuid.UUID,
    payload: UpsertTenantOIDCSettingsRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_actor: str = Depends(require_admin_actor),
) -> UpsertTenantOIDCSettingsResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    row = db.get(TenantOIDCSettings, tenant_id)
    creating = row is None
    if row is None:
        row = TenantOIDCSettings(tenant_id=tenant_id)

    if payload.enabled is not None:
        row.enabled = bool(payload.enabled)
    if payload.issuer_url is not None:
        row.issuer_url = payload.issuer_url.strip() or None
    if payload.client_id is not None:
        row.client_id = payload.client_id.strip() or None
    if payload.scopes is not None:
        row.scopes = payload.scopes.strip() or None
    if payload.email_claim is not None:
        row.email_claim = payload.email_claim.strip() or None
    if payload.name_claim is not None:
        row.name_claim = payload.name_claim.strip() or None
    if payload.groups_claim is not None:
        row.groups_claim = payload.groups_claim.strip() or None
    if payload.allowed_domains is not None:
        row.allowed_domains = _normalize_str_list(payload.allowed_domains)
    if payload.required_groups is not None:
        row.required_groups = _normalize_str_list(payload.required_groups)
    if payload.role_mappings is not None:
        row.role_mappings = {
            str(k).strip(): str(v).strip()
            for k, v in payload.role_mappings.items()
            if str(k).strip() and str(v).strip()
        }
    if payload.client_secret is not None and payload.client_secret.strip():
        row.client_secret_enc = encrypt_oidc_secret(payload.client_secret.strip())

    row.updated_by = str(admin_actor)
    db.add(row)
    if creating:
        db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_id,
        actor_id=str(admin_actor),
        action="tenant.oidc.update",
        target_type="tenant",
        target_id=str(tenant_id),
        data={"enabled": row.enabled, "issuer_url": row.issuer_url, "client_id": row.client_id},
    )

    db.commit()
    db.refresh(row)
    return UpsertTenantOIDCSettingsResponse(settings=_oidc_settings_response(tenant_id, row))


@router.post(
    "/admin/tenants/{tenant_id}/oidc/test",
    response_model=OIDCDiscoveryResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.superadmin))],
)
def test_tenant_oidc_settings(
    tenant_id: uuid.UUID,
    payload: UpsertTenantOIDCSettingsRequest,
    db: Session = Depends(get_db),
) -> OIDCDiscoveryResponse:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    issuer_url = payload.issuer_url or ""
    if not issuer_url.strip():
        row = db.get(TenantOIDCSettings, tenant_id)
        issuer_url = row.issuer_url if row else ""
    if not issuer_url or not issuer_url.strip():
        raise HTTPException(status_code=400, detail="issuer_url is required for discovery")

    try:
        metadata = discover_oidc(issuer_url)
    except OIDCDiscoveryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return OIDCDiscoveryResponse(
        authorization_endpoint=metadata.authorization_endpoint,
        token_endpoint=metadata.token_endpoint,
        jwks_uri=metadata.jwks_uri,
        issuer=metadata.issuer,
        supported_scopes=metadata.supported_scopes,
    )
