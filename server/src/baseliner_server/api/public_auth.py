from __future__ import annotations

import logging
import uuid
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.api.deps import _enforce_tenant_active, get_db
from baseliner_server.core.config import settings
from baseliner_server.core.oidc import OIDCConfig, OIDCValidator
from baseliner_server.core.oidc_secrets import decrypt_secret
from baseliner_server.core.session import encode_session
from baseliner_server.db.models import MembershipRole, Tenant, TenantMembership, TenantOIDCSettings
from baseliner_server.services.identity import get_or_create_user
from baseliner_server.services.oidc_discovery import OIDCDiscoveryError, discover_oidc
from baseliner_server.services.oidc_flow import (
    build_code_challenge,
    generate_oidc_state,
    sign_state_cookie,
    unsign_state_cookie,
    validate_nonce,
    validate_state,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

_STATE_COOKIE = "oidc_auth_state"
_SESSION_COOKIE = "baseliner_session"


def _redirect_base(request: Request) -> str:
    base = settings.public_base_url or str(request.base_url)
    return base.rstrip("/")


def _redirect_uri(request: Request) -> str:
    return _redirect_base(request) + "/auth/callback"


def _sanitize_next_url(next_url: str | None) -> str:
    if not next_url:
        return "/"
    parsed = urlparse(next_url)
    if parsed.scheme or parsed.netloc:
        return "/"
    if not next_url.startswith("/") or next_url.startswith("//"):
        return "/"
    return next_url


def _extract_claim(claims: dict, claim_name: str | None) -> str | list[str] | None:
    if not claim_name:
        return None
    value = claims
    for part in claim_name.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return None
    if isinstance(value, list):
        return [str(v) for v in value if v is not None]
    if value is None:
        return None
    return str(value)


def _normalize_groups(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _is_oidc_superadmin(groups: list[str]) -> bool:
    groups_cfg = [
        g.strip() for g in (settings.oidc_superadmin_groups or "").split(",") if g.strip()
    ]
    if groups_cfg:
        return bool(set(groups_cfg) & set(groups))
    return False


def _resolve_membership_role(
    groups: list[str], role_mappings: dict[str, str]
) -> tuple[MembershipRole, bool]:
    precedence = {
        MembershipRole.owner: 3,
        MembershipRole.admin: 2,
        MembershipRole.member: 1,
    }
    chosen = None
    for group in groups:
        mapped = role_mappings.get(group)
        if not mapped:
            continue
        try:
            role = MembershipRole(str(mapped))
        except ValueError:
            continue
        if chosen is None or precedence[role] > precedence[chosen]:
            chosen = role
    if chosen is None:
        return MembershipRole.member, False
    return chosen, True


def _load_oidc_settings(db: Session, tenant_id: uuid.UUID) -> TenantOIDCSettings:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    _enforce_tenant_active(tenant, admin_scope="user")
    settings_row = db.get(TenantOIDCSettings, tenant_id)
    if settings_row is None or not settings_row.enabled:
        raise HTTPException(
            status_code=400,
            detail="OIDC is not configured for this tenant",
        )
    if not settings_row.issuer_url or not settings_row.client_id:
        raise HTTPException(
            status_code=400,
            detail="OIDC settings missing issuer URL or client ID",
        )
    return settings_row


@router.get("/login")
def oidc_login(
    request: Request,
    tenant_id: str = Query(...),
    next_url: str | None = Query(default=None, alias="next"),
    login_hint: str | None = Query(default=None, alias="login_hint"),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        tenant_uuid = uuid.UUID(str(tenant_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid tenant id") from exc

    settings_row = _load_oidc_settings(db, tenant_uuid)

    try:
        discovery = discover_oidc(settings_row.issuer_url)
    except OIDCDiscoveryError as exc:
        logger.warning("OIDC discovery failed for tenant %s: %s", tenant_uuid, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    next_safe = _sanitize_next_url(next_url)
    auth_state = generate_oidc_state(str(tenant_uuid), next_safe)
    scope = settings_row.scopes or "openid profile email"

    redirect_params = {
        "client_id": settings_row.client_id,
        "redirect_uri": _redirect_uri(request),
        "response_type": "code",
        "scope": scope,
        "state": auth_state.state,
        "nonce": auth_state.nonce,
        "code_challenge": build_code_challenge(auth_state.code_verifier),
        "code_challenge_method": "S256",
    }
    if login_hint:
        redirect_params["login_hint"] = login_hint

    redirect_url = httpx.URL(discovery.authorization_endpoint).copy_merge_params(redirect_params)
    response = RedirectResponse(url=str(redirect_url))

    response.set_cookie(
        _STATE_COOKIE,
        sign_state_cookie(auth_state, secret=settings.session_secret_key),
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        max_age=600,
    )
    return response


@router.get("/callback")
def oidc_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    oidc_state: str | None = Cookie(default=None, alias=_STATE_COOKIE),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing authorization response parameters")
    if not oidc_state:
        raise HTTPException(status_code=400, detail="Missing login session state")

    try:
        auth_state = unsign_state_cookie(oidc_state, secret=settings.session_secret_key)
        validate_state(state, auth_state)
    except ValueError as exc:
        logger.warning("OIDC state validation failed: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        tenant_uuid = uuid.UUID(auth_state.tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid tenant in state") from exc

    settings_row = _load_oidc_settings(db, tenant_uuid)
    try:
        discovery = discover_oidc(settings_row.issuer_url)
    except OIDCDiscoveryError as exc:
        logger.warning("OIDC discovery failed for tenant %s: %s", tenant_uuid, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    token_payload = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": _redirect_uri(request),
        "client_id": settings_row.client_id,
        "code_verifier": auth_state.code_verifier,
    }
    if settings_row.client_secret_enc:
        try:
            token_payload["client_secret"] = decrypt_secret(settings_row.client_secret_enc)
        except RuntimeError as exc:
            logger.error("OIDC client secret decryption failed for tenant %s", tenant_uuid)
            raise HTTPException(status_code=500, detail="OIDC client secret unavailable") from exc

    try:
        resp = httpx.post(
            discovery.token_endpoint,
            data=token_payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=5.0,
        )
        resp.raise_for_status()
        token_data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("OIDC token exchange failed for tenant %s: %s", tenant_uuid, exc)
        raise HTTPException(status_code=400, detail="OIDC token exchange failed") from exc

    id_token = token_data.get("id_token") if isinstance(token_data, dict) else None
    if not id_token:
        raise HTTPException(status_code=400, detail="OIDC id_token missing")

    validator = OIDCValidator(
        OIDCConfig(
            issuer=discovery.issuer,
            audience=settings_row.client_id,
            jwks_url=discovery.jwks_uri,
            enabled=True,
            clock_skew_seconds=settings.oidc_clock_skew_seconds,
        )
    )
    claims = validator.validate(id_token)

    try:
        validate_nonce(auth_state.nonce, claims.get("nonce"))
    except ValueError as exc:
        logger.warning("OIDC nonce validation failed for tenant %s: %s", tenant_uuid, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    email_claim = settings_row.email_claim or "email"
    name_claim = settings_row.name_claim or "name"
    groups_claim = settings_row.groups_claim or "groups"

    email = _extract_claim(claims, email_claim)
    name = _extract_claim(claims, name_claim)
    groups_value = _extract_claim(claims, groups_claim)
    groups = _normalize_groups(groups_value)

    if isinstance(email, list):
        email = email[0] if email else None

    allowed_domains = [d.lower() for d in (settings_row.allowed_domains or []) if d]
    if allowed_domains:
        if not isinstance(email, str) or "@" not in email:
            raise HTTPException(status_code=403, detail="Email claim required for this tenant")
        domain = email.split("@", 1)[1].lower()
        if domain not in allowed_domains:
            raise HTTPException(status_code=403, detail="Email domain is not allowed")

    required_groups = [g for g in (settings_row.required_groups or []) if g]
    if required_groups:
        missing = [g for g in required_groups if g not in groups]
        if missing:
            raise HTTPException(status_code=403, detail="Required group membership missing")

    subject = claims.get("sub")
    issuer = claims.get("iss")
    if not subject or not issuer:
        raise HTTPException(status_code=400, detail="OIDC claims missing subject or issuer")

    user = get_or_create_user(
        db,
        issuer=str(issuer),
        subject=str(subject),
        email=str(email) if isinstance(email, str) else None,
        display_name=str(name) if isinstance(name, str) else None,
    )
    db.flush()

    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.user_id == user.id,
            TenantMembership.tenant_id == tenant_uuid,
        )
    )

    role, mapped = _resolve_membership_role(groups, dict(settings_row.role_mappings or {}))
    if membership is None:
        if not settings.jit_membership_enabled:
            raise HTTPException(status_code=403, detail="User is not a member of this tenant")
        membership = TenantMembership(
            user_id=user.id,
            tenant_id=tenant_uuid,
            role=role if mapped else MembershipRole.member,
        )
        db.add(membership)
    else:
        if mapped and membership.role != role:
            membership.role = role
            db.add(membership)

    tenant = db.get(Tenant, tenant_uuid)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    _enforce_tenant_active(tenant, admin_scope="user")

    db.commit()

    session_token = encode_session(
        {
            "sub": str(user.id),
            "tenant_id": str(tenant_uuid),
            "is_superadmin": _is_oidc_superadmin(groups),
        },
        ttl_seconds=settings.oidc_session_ttl_seconds,
        secret=settings.session_secret_key,
    )

    redirect_target = _sanitize_next_url(auth_state.next_url)
    response = RedirectResponse(url=redirect_target)
    response.delete_cookie(_STATE_COOKIE)
    response.set_cookie(
        _SESSION_COOKIE,
        session_token,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        max_age=settings.oidc_session_ttl_seconds,
    )

    return response
