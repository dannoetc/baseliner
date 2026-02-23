from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status

from .config import Settings

SESSION_COOKIE_NAME = "control_session"
OIDC_STATE_COOKIE_NAME = "control_oidc_state"
OIDC_STATE_TTL_SECONDS = 600


def _settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def _b64url_encode(raw: bytes) -> str:
    return urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return urlsafe_b64decode((value + padding).encode("ascii"))


def _sign(value: str, *, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), value.encode("ascii"), hashlib.sha256).hexdigest()


def _create_session_token(
    settings: Settings, *, claims: dict[str, str] | None = None
) -> tuple[str, str]:
    expires_epoch = int(time.time()) + settings.control_session_ttl_seconds
    payload: dict[str, int | str] = {"exp": expires_epoch}
    for key in ("actor", "display_name", "email", "role", "org_id", "org_type"):
        value = (claims or {}).get(key, "").strip()
        if value:
            payload[key] = value
    payload_raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(payload_raw)
    signature = _sign(payload_b64, secret=settings.control_session_secret)
    expires_at = (
        datetime.fromtimestamp(expires_epoch, tz=UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    return f"{payload_b64}.{signature}", expires_at


def _verify_session_token(
    token: str, settings: Settings
) -> tuple[bool, str | None, dict[str, str] | None]:
    try:
        payload_b64, signature = token.split(".", 1)
    except ValueError:
        return False, None, None
    expected_sig = _sign(payload_b64, secret=settings.control_session_secret)
    if not hmac.compare_digest(expected_sig, signature):
        return False, None, None
    try:
        decoded = _b64url_decode(payload_b64).decode("utf-8")
    except Exception:
        return False, None, None
    claims: dict[str, str] = {}
    if decoded.startswith("exp="):
        try:
            expires_epoch = int(decoded.split("=", 1)[1])
        except ValueError:
            return False, None, None
    else:
        try:
            payload = json.loads(decoded)
        except json.JSONDecodeError:
            return False, None, None
        if not isinstance(payload, dict):
            return False, None, None
        exp_value = payload.get("exp")
        if not isinstance(exp_value, int):
            return False, None, None
        expires_epoch = exp_value
        for key in ("actor", "display_name", "email", "role", "org_id", "org_type"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                claims[key] = value.strip()
    if expires_epoch <= int(time.time()):
        return False, None, None
    expires_at = (
        datetime.fromtimestamp(expires_epoch, tz=UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    return True, expires_at, claims


def issue_session(settings: Settings, *, claims: dict[str, str] | None = None) -> tuple[str, str]:
    return _create_session_token(settings, claims=claims)


def clear_session_cookie(response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")


def attach_session_cookie(response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.control_session_ttl_seconds,
        httponly=True,
        secure=settings.control_session_cookie_secure,
        samesite="lax",
        path="/",
    )


def sanitize_next_path(next_path: str | None) -> str:
    candidate = (next_path or "").strip()
    if not candidate.startswith("/") or candidate.startswith("//"):
        return "/dashboard"
    return candidate


def generate_nonce() -> str:
    return secrets.token_urlsafe(24)


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = _b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def issue_oidc_state(
    settings: Settings, *, next_path: str | None, code_verifier: str, nonce: str
) -> tuple[str, str, str]:
    safe_next_path = sanitize_next_path(next_path)
    expires_epoch = int(time.time()) + OIDC_STATE_TTL_SECONDS
    payload = {
        "exp": expires_epoch,
        "next": safe_next_path,
        "verifier": code_verifier,
        "nonce": nonce,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _sign(payload_b64, secret=settings.control_session_secret)
    expires_at = (
        datetime.fromtimestamp(expires_epoch, tz=UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    return f"{payload_b64}.{signature}", expires_at, safe_next_path


def verify_oidc_state(token: str, settings: Settings) -> dict[str, str] | None:
    try:
        payload_b64, signature = token.split(".", 1)
    except ValueError:
        return None
    expected_sig = _sign(payload_b64, secret=settings.control_session_secret)
    if not hmac.compare_digest(expected_sig, signature):
        return None
    try:
        decoded = _b64url_decode(payload_b64).decode("utf-8")
        payload = json.loads(decoded)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    exp_value = payload.get("exp")
    if not isinstance(exp_value, int):
        return None
    if exp_value <= int(time.time()):
        return None
    next_value = payload.get("next")
    verifier = payload.get("verifier")
    nonce = payload.get("nonce")
    if (
        not isinstance(next_value, str)
        or not isinstance(verifier, str)
        or not isinstance(nonce, str)
    ):
        return None
    return {"next": sanitize_next_path(next_value), "verifier": verifier, "nonce": nonce}


def attach_oidc_state_cookie(response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=OIDC_STATE_COOKIE_NAME,
        value=token,
        max_age=OIDC_STATE_TTL_SECONDS,
        httponly=True,
        secure=settings.control_session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_oidc_state_cookie(response) -> None:
    response.delete_cookie(OIDC_STATE_COOKIE_NAME, path="/")


def authenticated(request: Request, settings: Settings) -> tuple[bool, str | None]:
    key = request.headers.get("X-Control-Admin-Key")
    if key and key == settings.control_admin_key:
        return True, None
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return False, None
    ok, expires_at, _ = _verify_session_token(token, settings)
    return ok, expires_at


def session_claims(request: Request, settings: Settings) -> dict[str, str]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        ok, _, claims = _verify_session_token(token, settings)
        if ok and claims:
            return claims
    key = request.headers.get("X-Control-Admin-Key")
    if key and key == settings.control_admin_key:
        return {"actor": "admin-key", "display_name": "Admin Key"}
    return {}


def request_actor(request: Request, settings: Settings) -> str:
    claims = session_claims(request, settings)
    for key in ("actor", "display_name", "email"):
        value = claims.get(key, "").strip()
        if value:
            return value
    return "operator@local"


def require_admin_key(request: Request, settings: Settings = Depends(_settings_dep)) -> None:
    ok, _ = authenticated(request, settings)
    if ok:
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="unauthorized",
    )
