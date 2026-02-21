import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Generator, Optional

from fastapi import Cookie, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.core.oidc import JWKSCache, OIDCConfig, OIDCValidator
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.session import SessionTokenError, decode_session
from baseliner_server.core.tenancy import (
    DEFAULT_TENANT_ID,
    TenantContext,
    TenantScopedSession,
    ensure_default_tenant,
    get_tenant_context,
)
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    Device,
    DeviceAuthToken,
    DeviceStatus,
    PolicyAssignment,
    ServiceApiKey,
    Tenant,
    TenantMembership,
    User,
)
from baseliner_server.db.session import SessionLocal
from baseliner_server.observability.metrics import record_device_auth_attempt
from baseliner_server.services.identity import get_or_create_user, list_memberships


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_aware(dt: datetime) -> datetime:
    """Normalize datetimes so comparisons are safe across DB backends.

    SQLite may return naive datetimes even when DateTime(timezone=True) is used.
    We treat naive values as UTC.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def hash_token(token: str) -> str:
    """Deterministic token hash with a server-side pepper.

    We never store raw device/enroll tokens.
    """

    msg = (settings.baseliner_token_pepper + token).encode("utf-8")
    return hashlib.sha256(msg).hexdigest()


def verify_token(token: str, token_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), token_hash)


def hash_admin_key(admin_key: str) -> str:
    """Hash an admin key for audit logging.

    We reuse baseliner_token_pepper and add a domain separator so admin key hashes
    cannot collide with token hashes.
    """

    msg = (settings.baseliner_token_pepper + "admin:" + admin_key).encode("utf-8")
    return hashlib.sha256(msg).hexdigest()


def hash_service_api_key(token: str) -> str:
    msg = f"{settings.service_api_key_pepper}:{token}".encode("utf-8")
    return hashlib.sha256(msg).hexdigest()


def verify_service_api_key(token: str, token_hash: str) -> bool:
    return hmac.compare_digest(hash_service_api_key(token), token_hash)


def _resolve_jwks_url() -> str | None:
    if settings.oidc_jwks_url:
        return settings.oidc_jwks_url
    if settings.oidc_issuer:
        return settings.oidc_issuer.rstrip("/") + "/.well-known/jwks.json"
    return None


def _get_oidc_validator() -> OIDCValidator:
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OIDC disabled")

    if not settings.oidc_audience:
        raise HTTPException(status_code=500, detail="OIDC configuration incomplete")
    if not (settings.oidc_issuer or settings.oidc_discovery_url):
        raise HTTPException(status_code=500, detail="OIDC issuer not configured")

    cfg = OIDCConfig(
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
        jwks_url=_resolve_jwks_url(),
        enabled=settings.oidc_enabled,
        discovery_url=settings.oidc_discovery_url,
        clock_skew_seconds=settings.oidc_clock_skew_seconds,
    )
    return OIDCValidator(cfg, cache=_OIDC_JWKS_CACHE)


def _available_tenants(memberships: list[TenantMembership]) -> list[dict[str, str | None]]:
    tenants: list[dict[str, str | None]] = []
    for membership in memberships:
        tenants.append(
            {
                "id": str(membership.tenant_id),
                "name": getattr(getattr(membership, "tenant", None), "name", None),
                "role": getattr(membership.role, "value", membership.role),
            }
        )
    return tenants


def _select_user_tenant(
    memberships: list[TenantMembership],
    header_value: Optional[str],
    query_value: Optional[str],
    *,
    required_header: str,
) -> uuid.UUID | None:
    selection_raw = query_value or header_value

    if not memberships:
        return None

    if len(memberships) == 1 and not selection_raw:
        return memberships[0].tenant_id

    if not selection_raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": f"Multiple tenants available; provide {required_header}",
                "required_header": required_header,
                "available_tenants": _available_tenants(memberships),
            },
        )

    try:
        requested = uuid.UUID(str(selection_raw))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid tenant selection")

    match = next((m for m in memberships if m.tenant_id == requested), None)
    if match is None:
        raise HTTPException(status_code=403, detail="Tenant not accessible for user")
    return requested


def _build_admin_principal(request: Request, admin_key: AdminKey | None = None) -> AdminPrincipal:
    """Build an AdminPrincipal from either an AdminKey or OIDC superadmin context."""
    ctx = get_tenant_context(request)
    requested = getattr(request.state, "requested_tenant_id", None)
    effective = str(getattr(request.state, "effective_tenant_id", ctx.id))
    mismatch = bool(getattr(request.state, "tenant_mismatch", False))

    if requested and not mismatch:
        mismatch = requested != effective

    user_id = getattr(request.state, "user_id", None)
    user_id_obj = None

    if user_id:
        try:
            user_id_obj = uuid.UUID(user_id)
        except Exception:
            pass

    request.state.principal_type = "admin"
    return AdminPrincipal(
        admin_key=admin_key,
        requested_tenant_id=requested,
        effective_tenant_id=effective,
        tenant_mismatch=mismatch,
        user_id=user_id_obj,
    )


def _is_oidc_superadmin(claims: dict) -> bool:
    """Check if an OIDC token has superadmin claims based on configured groups/claim."""
    if not settings.oidc_superadmin_groups and not settings.oidc_superadmin_claim:
        return False

    # If superadmin_groups is configured, check for group membership
    if settings.oidc_superadmin_groups:
        superadmin_groups = {
            g.strip() for g in (settings.oidc_superadmin_groups or "").split(",") if g.strip()
        }
        if not superadmin_groups:
            return False

        # Look for groups in the token
        user_groups = claims.get("groups", [])
        if isinstance(user_groups, str):
            user_groups = [user_groups]
        if isinstance(user_groups, list):
            user_groups = {str(g).strip() for g in user_groups if g}
            if superadmin_groups & user_groups:
                return True

    # If superadmin_claim is configured, check that specific claim
    if settings.oidc_superadmin_claim:
        # Support nested claims like "realm_access.roles" by splitting on "."
        claim_path = settings.oidc_superadmin_claim.strip().split(".")
        claim_value: Any = claims
        for key in claim_path:
            if isinstance(claim_value, dict):
                claim_value = claim_value.get(key)
            else:
                claim_value = None
                break

        # If claim_value is truthy (non-empty list, non-empty string, True, etc.), grant superadmin
        if claim_value:
            return True

    return False


def _build_user_principal(
    request: Request,
    db: Session,
    *,
    token: str,
    x_baseliner_tenant: Optional[str],
    select_tenant: Optional[str],
) -> UserPrincipal | AdminPrincipal:
    validator = _get_oidc_validator()
    claims = validator.validate(token)

    issuer = claims.get("iss")
    subject = claims.get("sub")
    if not issuer or not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing iss/sub")

    email = claims.get("email")
    display_name = claims.get("name") or claims.get("preferred_username")

    user = get_or_create_user(
        db,
        issuer=str(issuer),
        subject=str(subject),
        email=email,
        display_name=display_name,
    )
    db.flush()

    # Check if this OIDC user is a superadmin
    if _is_oidc_superadmin(claims):
        # Promote to superadmin: create synthetic AdminPrincipal with tenant context
        # Superadmins can specify tenant via header; if not, use default or first membership
        effective_tenant_id = DEFAULT_TENANT_ID
        if x_baseliner_tenant:
            try:
                effective_tenant_id = uuid.UUID(x_baseliner_tenant)
            except Exception:
                pass

        tenant = _get_tenant(db, effective_tenant_id)
        request.state.tenant_context = TenantContext(
            id=effective_tenant_id, admin_scope="superadmin"
        )
        request.state.principal_type = "admin"
        request.state.user_id = str(user.id)

        db.commit()

        return AdminPrincipal(
            admin_key=None,  # OIDC-authenticated, no admin key
            requested_tenant_id=x_baseliner_tenant,
            effective_tenant_id=str(effective_tenant_id),
            tenant_mismatch=False,
            user_id=user.id,
            user_email=user.email,
            user_display_name=user.display_name,
        )

    memberships = list_memberships(db, user.id)
    selected_tenant_id = _select_user_tenant(
        memberships,
        x_baseliner_tenant,
        select_tenant,
        required_header=settings.oidc_tenant_header,
    )

    db.commit()

    if selected_tenant_id is not None:
        tenant = _get_tenant(db, selected_tenant_id)
        _enforce_tenant_active(tenant, admin_scope="user")
        request.state.tenant_context = TenantContext(id=selected_tenant_id, admin_scope="user")

    request.state.principal_type = "user"
    request.state.user_id = str(user.id)

    return UserPrincipal.from_memberships(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        memberships=memberships,
        selected_tenant_id=selected_tenant_id,
    )


def _build_user_principal_from_session(
    request: Request,
    db: Session,
    *,
    session_token: str,
    x_tenant_id: Optional[str] = None,
) -> UserPrincipal | AdminPrincipal:
    try:
        payload = decode_session(session_token, secret=settings.session_secret_key)
    except SessionTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    user_id_raw = payload.get("sub")
    tenant_id_raw = payload.get("tenant_id")
    is_superadmin = bool(payload.get("is_superadmin", False))
    if not user_id_raw:
        raise HTTPException(status_code=401, detail="Invalid session subject")

    try:
        user_id = uuid.UUID(str(user_id_raw))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid session subject") from exc

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Unknown session user")

    if is_superadmin:
        effective_tenant_id = DEFAULT_TENANT_ID
        if x_tenant_id:
            try:
                effective_tenant_id = uuid.UUID(str(x_tenant_id))
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid X-Tenant-ID: {exc}") from exc

        tenant = _get_tenant(db, effective_tenant_id)
        _enforce_tenant_active(tenant, admin_scope="superadmin")
        request.state.tenant_context = TenantContext(
            id=effective_tenant_id, admin_scope="superadmin"
        )
        request.state.principal_type = "admin"
        request.state.user_id = str(user.id)
        request.state.requested_tenant_id = str(x_tenant_id) if x_tenant_id else None
        request.state.effective_tenant_id = str(effective_tenant_id)
        request.state.tenant_mismatch = False

        return AdminPrincipal(
            admin_key=None,
            requested_tenant_id=str(x_tenant_id) if x_tenant_id else None,
            effective_tenant_id=str(effective_tenant_id),
            tenant_mismatch=False,
            user_id=user.id,
            user_email=user.email,
            user_display_name=user.display_name,
        )

    memberships = list_memberships(db, user.id)
    selected_tenant_id = None
    if tenant_id_raw:
        try:
            selected_tenant_id = uuid.UUID(str(tenant_id_raw))
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Invalid session tenant") from exc

    if selected_tenant_id is not None:
        match = next((m for m in memberships if m.tenant_id == selected_tenant_id), None)
        if match is None:
            raise HTTPException(status_code=403, detail="Tenant not accessible for user")

        tenant = _get_tenant(db, selected_tenant_id)
        _enforce_tenant_active(tenant, admin_scope="user")
        request.state.tenant_context = TenantContext(id=selected_tenant_id, admin_scope="user")

    request.state.principal_type = "user"
    request.state.user_id = str(user.id)

    return UserPrincipal.from_memberships(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        memberships=memberships,
        selected_tenant_id=selected_tenant_id,
    )


_OIDC_JWKS_CACHE = JWKSCache(ttl_seconds=settings.oidc_jwks_cache_seconds)


_SERVICE_API_KEY_PREFIX = "sk_"


def generate_service_api_key_token() -> str:
    """Generate a new service API key token.

    Returned token includes the required prefix and should only be shown once
    at creation/rotation time. Store only the hash server-side.
    """
    return _SERVICE_API_KEY_PREFIX + secrets.token_urlsafe(32)


def _resolve_service_api_key(
    request: Request, db: Session, *, token: str | None
) -> ServiceKeyPrincipal | None:
    if not token or not token.startswith(_SERVICE_API_KEY_PREFIX):
        return None

    prefix = token[len(_SERVICE_API_KEY_PREFIX) : len(_SERVICE_API_KEY_PREFIX) + 8]
    candidates = db.scalars(select(ServiceApiKey).where(ServiceApiKey.prefix == prefix)).all()
    for key in candidates:
        if key.revoked_at is not None:
            continue
        if key.expires_at is not None and _coerce_aware(key.expires_at) <= utcnow():
            continue
        if not verify_service_api_key(token, key.token_hash):
            continue

        tenant = _get_tenant(db, key.tenant_id)
        _enforce_tenant_active(tenant, admin_scope="tenant_admin")

        request.state.principal_type = "service_key"
        request.state.tenant_context = TenantContext(id=key.tenant_id, admin_scope="service_key")
        principal = ServiceKeyPrincipal(
            key=key,
            tenant_id=key.tenant_id,
            scopes=list(key.scopes or []),
            name=key.name,
        )

        try:
            key.last_used_at = utcnow()
            db.add(key)
            db.commit()
        except Exception:
            db.rollback()
        return principal
    return None


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        # Phase 0 tenancy plumbing: ensure the default tenant exists for dev/test DBs.
        ensure_default_tenant(db)
        yield db
    finally:
        db.close()


def _parse_tenant_id(raw: Optional[str]) -> uuid.UUID:
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Missing X-Tenant-ID header"
        )
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tenant id")


def _try_parse_tenant_id(raw: Optional[str]) -> uuid.UUID | None:
    """Parse X-Tenant-ID if present, else return None."""
    if not raw:
        return None
    try:
        return uuid.UUID(raw)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid X-Tenant-ID: {e}") from e


def _get_tenant(db: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


def _enforce_tenant_active(tenant: Tenant, *, admin_scope: str) -> None:
    """Enforce tenant.is_active for non-superadmin actors.

    - superadmin: allowed even if tenant is inactive (to recover / manage)
    - tenant_admin + devices: forbidden when tenant is inactive
    """

    if tenant.is_active:
        return
    if admin_scope == "superadmin":
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant disabled")


def get_admin_key_optional(
    request: Request,
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    x_tenant_id: Optional[str] = Header(default=None, alias="X-Tenant-ID"),
    db: Session = Depends(get_db),
) -> AdminKey | None:
    """Optional variant of get_admin_key.

    Used by get_scoped_session so if an admin key is present, we resolve the tenant
    context deterministically before choosing a tenant-scoped session.
    """
    if not x_admin_key:
        return None
    return get_admin_key(request=request, x_admin_key=x_admin_key, x_tenant_id=x_tenant_id, db=db)


def get_scoped_session(
    request: Request,
    tenant_ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_tenant_id: Optional[str] = Header(default=None, alias="X-Tenant-ID"),
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    _admin_key: AdminKey | None = Depends(get_admin_key_optional),
) -> TenantScopedSession:
    existing = getattr(getattr(request, "state", None), "scoped_session", None)
    if isinstance(existing, TenantScopedSession):
        return existing

    # IMPORTANT: use the dependency-injected tenant context so FastAPI dependency overrides
    # (tests) work consistently. Avoid calling get_tenant_context() directly here, which
    # would bypass overrides and lead to mismatched tenant ids between dependencies.
    state_ctx = getattr(getattr(request, "state", None), "tenant_context", None)
    if tenant_ctx is not None:
        if getattr(tenant_ctx, "admin_scope", None) == "superadmin" and state_ctx is not None:
            ctx = state_ctx
        else:
            ctx = tenant_ctx
    else:
        ctx = state_ctx
    tenant_id: uuid.UUID | None = getattr(ctx, "id", None)
    principal_type = getattr(getattr(request, "state", None), "principal_type", None)

    if principal_type == "user" and not isinstance(state_ctx, TenantContext):
        tenant_id = None

    # Device bearer tokens have the highest priority: they deterministically pick a tenant.
    if authorization and authorization.lower().startswith("bearer ") and principal_type != "user":
        token = authorization.split(" ", 1)[1].strip()
        token_h = hash_token(token)
        tok = db.scalar(select(DeviceAuthToken).where(DeviceAuthToken.token_hash == token_h))
        if tok is not None:
            token_tenant_id = getattr(tok, "tenant_id", None)
            device_tenant_id = None
            inferred_tenant_id = None
            if getattr(tok, "device_id", None):
                dev = db.get(Device, tok.device_id)
                device_tenant_id = getattr(dev, "tenant_id", None) if dev is not None else None
                if dev is not None and device_tenant_id is None and token_tenant_id is None:
                    inferred_tenant_id = db.scalar(
                        select(PolicyAssignment.tenant_id)
                        .where(PolicyAssignment.device_id == dev.id)
                        .order_by(
                            PolicyAssignment.updated_at.desc(),
                            PolicyAssignment.created_at.desc(),
                        )
                        .limit(1)
                    )

                chosen_tenant_id = device_tenant_id or token_tenant_id or inferred_tenant_id
                if dev is not None and device_tenant_id is None and chosen_tenant_id is not None:
                    dev.tenant_id = chosen_tenant_id
                    db.add(dev)

                if chosen_tenant_id is not None and token_tenant_id != chosen_tenant_id:
                    tok.tenant_id = chosen_tenant_id
                    db.add(tok)

            tenant_id = device_tenant_id or token_tenant_id or inferred_tenant_id
        else:
            dev = db.scalar(
                select(Device).where(
                    or_(
                        Device.auth_token_hash == token_h,
                        Device.revoked_auth_token_hash == token_h,
                    )
                )
            )
            if dev is not None:
                tenant_id = getattr(dev, "tenant_id", None) or DEFAULT_TENANT_ID

    # Explicit tenant header next (superadmin use case).
    if tenant_id is None and x_tenant_id:
        tenant = _get_tenant(db, _parse_tenant_id(x_tenant_id))
        tenant_id = tenant.id

    if principal_type == "user" and tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="User has no tenant memberships"
        )

    tenant_id = tenant_id or DEFAULT_TENANT_ID

    scope = getattr(ctx, "admin_scope", "superadmin")
    if (
        authorization
        and authorization.lower().startswith("bearer ")
        and not (x_admin_key or "").strip()
        and principal_type != "user"
    ):
        # Authenticated device request.
        scope = "device"

    tenant = _get_tenant(db, tenant_id)
    _enforce_tenant_active(tenant, admin_scope=scope)

    resolved_ctx = TenantContext(id=tenant_id, admin_scope=scope)
    request.state.tenant_context = resolved_ctx

    scoped = TenantScopedSession(db=db, tenant=resolved_ctx)
    request.state.scoped_session = scoped
    return scoped


def get_bearer_token(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    return authorization.split(" ", 1)[1].strip()


def get_admin_key(
    request: Request,
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    x_tenant_id: Optional[str] = Header(default=None, alias="X-Tenant-ID"),
    db: Session = Depends(get_db),
) -> AdminKey:
    """Authenticate an admin key and establish a tenant context for the request.

    Notes:
      * Admin key lookup is **not** scoped by X-Tenant-ID (except to disambiguate collisions).
      * For **tenant_admin** keys, the effective tenant is always the key's tenant.
        If X-Tenant-ID is provided and differs, we ignore it but expose the mismatch via /admin/whoami.
      * For **superadmin** keys, X-Tenant-ID selects the effective tenant; if missing we default
        to DEFAULT_TENANT_ID.
    """
    if settings.oidc_required_for_admin:
        raise HTTPException(status_code=401, detail="Admin key auth disabled")

    raw_key = x_admin_key.strip() if x_admin_key is not None else None
    if not raw_key:
        # If an OIDC bearer token is present and OIDC is enabled, do not
        # silently fall back to the bootstrap admin key. Require explicit
        # admin-key authentication for admin endpoints.
        auth_header = request.headers.get("Authorization")
        has_bearer = bool(auth_header and auth_header.lower().startswith("bearer "))
        if settings.oidc_enabled and has_bearer:
            raise HTTPException(status_code=401, detail="Missing X-Admin-Key")
        if settings.allow_oidc_admin_key_fallback or not settings.oidc_enabled:
            raw_key = settings.baseliner_admin_key
        else:
            raise HTTPException(status_code=401, detail="Missing X-Admin-Key")

    if raw_key is None:
        raise HTTPException(status_code=401, detail="Missing X-Admin-Key")
    key_hash = hash_admin_key(raw_key)
    requested_tenant_id = _try_parse_tenant_id(x_tenant_id)

    candidates = db.scalars(
        select(AdminKey).where(AdminKey.key_hash == key_hash, AdminKey.revoked_at.is_(None))
    ).all()
    if not candidates:
        # Fallback: allow the configured bootstrap admin key even if the admin_keys
        # table hasn't been seeded (e.g., when migrations haven't inserted it yet).
        if raw_key == settings.baseliner_admin_key:
            return AdminKey(
                tenant_id=DEFAULT_TENANT_ID,
                key_hash=key_hash,
                scope=AdminScope.superadmin,
            )
        raise HTTPException(status_code=401, detail="Invalid admin key")

    if len(candidates) == 1:
        admin_key = candidates[0]
    else:
        if requested_tenant_id is None:
            raise HTTPException(status_code=400, detail="Ambiguous admin key; provide X-Tenant-ID")
        match = next((c for c in candidates if c.tenant_id == requested_tenant_id), None)
        if match is None:
            raise HTTPException(status_code=401, detail="Invalid admin key")
        admin_key = match

    if admin_key.scope == AdminScope.superadmin:
        effective_tenant_id = requested_tenant_id or DEFAULT_TENANT_ID
        admin_scope = "superadmin"
    else:
        effective_tenant_id = admin_key.tenant_id
        admin_scope = "tenant_admin"
        # NOTE: For tenant-scoped admin keys, the effective tenant is always the key's tenant.
        # If a mismatched X-Tenant-ID is supplied, we *do not* reject the request; we ignore
        # the requested tenant and surface the mismatch via request.state.tenant_mismatch
        # (and /api/v1/admin/whoami). This prevents "tenant scope creep" while keeping the
        # admin UX simple (clients can always send X-Tenant-ID without getting hard failures).

    normalized_requested = (
        uuid.UUID(str(requested_tenant_id)) if requested_tenant_id is not None else None
    )
    normalized_effective = uuid.UUID(str(effective_tenant_id))
    tenant_mismatch = (
        normalized_requested is not None and normalized_requested != normalized_effective
    )

    tenant = _get_tenant(db, effective_tenant_id)
    _enforce_tenant_active(tenant=tenant, admin_scope=admin_scope)

    request.state.admin_key = admin_key
    request.state.tenant_context = TenantContext(id=normalized_effective, admin_scope=admin_scope)
    request.state.requested_tenant_id = str(normalized_requested) if normalized_requested else None
    request.state.effective_tenant_id = str(normalized_effective)
    request.state.tenant_mismatch = tenant_mismatch

    return admin_key


def get_principal(
    request: Request,
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    x_tenant_id: Optional[str] = Header(default=None, alias="X-Tenant-ID"),
    x_api_key: Optional[str] = Header(default=None, alias="X-Api-Key"),
    select_tenant: Optional[str] = Query(default=None, alias="select_tenant"),
    baseliner_session: Optional[str] = Cookie(default=None, alias="baseliner_session"),
) -> AdminPrincipal | UserPrincipal | ServiceKeyPrincipal:
    bearer: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()

    service_token = x_api_key or None
    if bearer and bearer.startswith(_SERVICE_API_KEY_PREFIX):
        service_token = bearer

    if service_token:
        principal = _resolve_service_api_key(request, db, token=service_token)
        if principal:
            return principal
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid service key")

    if x_admin_key:
        admin_key = get_admin_key(
            request=request, x_admin_key=x_admin_key, x_tenant_id=x_tenant_id, db=db
        )
        return _build_admin_principal(request, admin_key)

    if bearer and settings.oidc_enabled:
        tenant_header_value = request.headers.get(settings.oidc_tenant_header)
        return _build_user_principal(
            request,
            db,
            token=bearer,
            x_baseliner_tenant=tenant_header_value,
            select_tenant=select_tenant,
        )

    if baseliner_session:
        return _build_user_principal_from_session(
            request, db, session_token=baseliner_session, x_tenant_id=x_tenant_id
        )

    try:
        if x_admin_key == settings.baseliner_admin_key:
            bootstrap_key = AdminKey(
                tenant_id=DEFAULT_TENANT_ID,
                scope=AdminScope.superadmin,
                key_hash=hash_admin_key(x_admin_key),
            )
            return _build_admin_principal(request, bootstrap_key)

        admin_key = get_admin_key(
            request=request, x_admin_key=x_admin_key, x_tenant_id=x_tenant_id, db=db
        )
        return _build_admin_principal(request, admin_key)
    except HTTPException:
        if bearer and settings.oidc_enabled:
            raise

    if bearer and not settings.oidc_enabled:
        raise HTTPException(status_code=401, detail="OIDC disabled")

    fallback_key = AdminKey(
        tenant_id=DEFAULT_TENANT_ID,
        scope=AdminScope.superadmin,
        key_hash=hash_admin_key(settings.baseliner_admin_key),
    )
    return _build_admin_principal(request, fallback_key)


def require_admin(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal = Depends(get_principal),
) -> AdminPrincipal:
    if not isinstance(principal, AdminPrincipal):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin authentication required",
        )
    return principal


def get_admin_tenant_context(
    request: Request, _principal: AdminPrincipal = Depends(require_admin)
) -> TenantContext:
    """Resolve tenant context after admin auth."""
    return get_tenant_context(request)


def require_admin_scope(required: AdminScope):
    """Require at least the given admin scope.

    Scope ordering (higher can do lower):
      - superadmin >= tenant_admin
    """

    allowed: dict[AdminScope, set[AdminScope]] = {
        AdminScope.superadmin: {AdminScope.superadmin},
        AdminScope.tenant_admin: {AdminScope.tenant_admin, AdminScope.superadmin},
    }

    def _dep(
        request: Request,
        principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal = Depends(get_principal),
    ) -> AdminKey | None:
        if not isinstance(principal, AdminPrincipal):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin authentication required",
            )

        if principal.admin_key is not None:
            scope_val = getattr(principal.admin_key, "scope", AdminScope.tenant_admin)
            scope = scope_val if isinstance(scope_val, AdminScope) else AdminScope(str(scope_val))
        else:
            # OIDC-authenticated admin principal.
            tenant_ctx = getattr(request.state, "tenant_context", None)
            admin_scope = getattr(tenant_ctx, "admin_scope", "tenant_admin")
            scope = (
                AdminScope.superadmin if admin_scope == "superadmin" else AdminScope.tenant_admin
            )

        if scope not in allowed.get(required, {required}):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient admin scope",
            )
        return principal.admin_key

    return _dep


def require_admin_actor(
    principal: AdminPrincipal | UserPrincipal | ServiceKeyPrincipal = Depends(get_principal),
) -> str:
    """Validate admin authentication and return a stable actor id for auditing.

    Returns either the admin key hash (for key-based auth) or the user ID (for OIDC auth).
    """
    if not isinstance(principal, AdminPrincipal):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin authentication required",
        )

    if principal.admin_key:
        return principal.admin_key.key_hash
    elif principal.user_id:
        return str(principal.user_id)
    else:
        # Fallback (should not happen with proper auth)
        return hash_admin_key(settings.baseliner_admin_key)


def get_current_device(
    request: Request,
    db: TenantScopedSession = Depends(get_scoped_session),
    token: str = Depends(get_bearer_token),
) -> Device:
    """Resolve the authenticated device by bearer token.

    We prefer the device_auth_tokens table for deterministic token lifecycle handling
    (history + revoked/active + last_used). As a compatibility bridge (tests / pre-migration
    DBs), we can fall back to the legacy devices.auth_token_hash / revoked_auth_token_hash
    fields if no token-row exists yet.
    """

    token_h = hash_token(token)

    tok = db.scalar(select(DeviceAuthToken).where(DeviceAuthToken.token_hash == token_h))
    device: Device | None = tok.device if tok is not None else None

    if device is None:
        # Legacy fallback: map to device by current/most-recently revoked hash so we can return a
        # clear 403 instead of a generic 401. If we find a match and no token row exists, we may
        # lazily create a token-history row (active path only).
        device = db.scalar(
            select(Device).where(
                or_(
                    Device.auth_token_hash == token_h,
                    Device.revoked_auth_token_hash == token_h,
                )
            )
        )
        if not device:
            record_device_auth_attempt(outcome="fail", reason="unknown")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid device token"
            )

        if device.revoked_auth_token_hash == token_h:
            # Revoked token presented (deny, but don't mutate device state).
            record_device_auth_attempt(outcome="fail", reason="revoked")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Device token revoked"
            )

        # Active legacy token: create a history row so subsequent lookups are consistent.
        tok = DeviceAuthToken(
            tenant_id=(getattr(device, "tenant_id", None) or DEFAULT_TENANT_ID),
            device_id=device.id,
            token_hash=token_h,
            created_at=getattr(device, "enrolled_at", None) or utcnow(),
        )
        db.add(tok)
        db.flush()

    # Lifecycle gates
    if getattr(device, "status", None) != DeviceStatus.active:
        record_device_auth_attempt(outcome="fail", reason="other")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Device deactivated")

    if tok is not None and tok.revoked_at is not None:
        record_device_auth_attempt(outcome="fail", reason="revoked")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Device token revoked")

    now = utcnow()
    device.last_seen_at = now

    # Token usage signal: update only for device report posts (to keep this "meaningful").
    try:
        if (
            request.method.upper() == "POST"
            and request.url.path.endswith("/api/v1/device/reports")
            and tok is not None
        ):
            tok.last_used_at = now
            db.add(tok)
    except Exception:
        pass

    db.add(device)
    db.commit()

    record_device_auth_attempt(outcome="success", reason="other")

    return device
