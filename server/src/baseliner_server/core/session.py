from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any


class SessionTokenError(Exception):
    pass


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")


def _b64url_decode(val: str) -> bytes:
    padding = "=" * ((4 - len(val) % 4) % 4)
    return base64.urlsafe_b64decode(val + padding)


def _sign(input_bytes: bytes, *, secret: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), input_bytes, hashlib.sha256).digest()


def encode_session(payload: dict[str, Any], *, ttl_seconds: int, secret: str) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=max(1, ttl_seconds))
    body = dict(payload)
    body.setdefault("iat", int(now.timestamp()))
    body.setdefault("exp", int(exp.timestamp()))

    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    signature = _b64url_encode(_sign(signing_input, secret=secret))
    return f"{header_b64}.{payload_b64}.{signature}"


def decode_session(token: str, *, secret: str) -> dict[str, Any]:
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
    except ValueError as exc:
        raise SessionTokenError("Malformed session token") from exc

    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = _sign(signing_input, secret=secret)
    actual_sig = _b64url_decode(signature_b64)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise SessionTokenError("Invalid session signature")

    try:
        payload = json.loads(_b64url_decode(payload_b64))
    except Exception as exc:
        raise SessionTokenError("Invalid session payload") from exc

    if not isinstance(payload, dict):
        raise SessionTokenError("Invalid session payload")

    exp = payload.get("exp")
    if exp is None:
        raise SessionTokenError("Missing session expiration")
    now = datetime.now(timezone.utc).timestamp()
    if float(exp) < now:
        raise SessionTokenError("Session expired")

    return payload
