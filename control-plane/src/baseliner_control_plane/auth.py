from __future__ import annotations

import hashlib
import hmac
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status

from .config import Settings

SESSION_COOKIE_NAME = "control_session"


def _settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def _b64url_encode(raw: bytes) -> str:
    return urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return urlsafe_b64decode((value + padding).encode("ascii"))


def _create_session_token(settings: Settings) -> tuple[str, str]:
    expires_epoch = int(time.time()) + settings.control_session_ttl_seconds
    payload = f"exp={expires_epoch}".encode("utf-8")
    payload_b64 = _b64url_encode(payload)
    signature = hmac.new(
        settings.control_session_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    expires_at = (
        datetime.fromtimestamp(expires_epoch, tz=UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    return f"{payload_b64}.{signature}", expires_at


def _verify_session_token(token: str, settings: Settings) -> tuple[bool, str | None]:
    try:
        payload_b64, signature = token.split(".", 1)
    except ValueError:
        return False, None
    expected_sig = hmac.new(
        settings.control_session_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected_sig, signature):
        return False, None
    try:
        payload = _b64url_decode(payload_b64).decode("utf-8")
    except Exception:
        return False, None
    if not payload.startswith("exp="):
        return False, None
    try:
        expires_epoch = int(payload.split("=", 1)[1])
    except ValueError:
        return False, None
    if expires_epoch <= int(time.time()):
        return False, None
    expires_at = (
        datetime.fromtimestamp(expires_epoch, tz=UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    return True, expires_at


def issue_session(settings: Settings) -> tuple[str, str]:
    return _create_session_token(settings)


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


def authenticated(request: Request, settings: Settings) -> tuple[bool, str | None]:
    key = request.headers.get("X-Control-Admin-Key")
    if key and key == settings.control_admin_key:
        return True, None
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return False, None
    return _verify_session_token(token, settings)


def require_admin_key(request: Request, settings: Settings = Depends(_settings_dep)) -> None:
    ok, _ = authenticated(request, settings)
    if ok:
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="unauthorized",
    )
