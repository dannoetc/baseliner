from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OIDCAuthState:
    state: str
    nonce: str
    code_verifier: str
    tenant_id: str
    next_url: str


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")


def _b64url_decode(val: str) -> bytes:
    padding = "=" * ((4 - len(val) % 4) % 4)
    return base64.urlsafe_b64decode(val + padding)


def generate_oidc_state(tenant_id: str, next_url: str) -> OIDCAuthState:
    return OIDCAuthState(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=secrets.token_urlsafe(48),
        tenant_id=tenant_id,
        next_url=next_url,
    )


def build_code_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("utf-8")).digest()
    return _b64url_encode(digest)


def sign_state_cookie(state: OIDCAuthState, *, secret: str) -> str:
    payload = json.dumps(
        {
            "state": state.state,
            "nonce": state.nonce,
            "code_verifier": state.code_verifier,
            "tenant_id": state.tenant_id,
            "next_url": state.next_url,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    data = _b64url_encode(payload)
    signature = _b64url_encode(
        hmac.new(secret.encode("utf-8"), data.encode("utf-8"), hashlib.sha256).digest()
    )
    return f"{data}.{signature}"


def unsign_state_cookie(value: str, *, secret: str) -> OIDCAuthState:
    try:
        data_b64, sig_b64 = value.split(".", 1)
    except ValueError as exc:
        raise ValueError("Malformed state cookie") from exc

    expected = hmac.new(secret.encode("utf-8"), data_b64.encode("utf-8"), hashlib.sha256).digest()
    actual = _b64url_decode(sig_b64)
    if not hmac.compare_digest(expected, actual):
        raise ValueError("Invalid state cookie signature")

    try:
        payload = json.loads(_b64url_decode(data_b64))
    except Exception as exc:
        raise ValueError("Invalid state cookie payload") from exc

    if not isinstance(payload, dict):
        raise ValueError("Invalid state cookie payload")

    return OIDCAuthState(
        state=str(payload.get("state", "")),
        nonce=str(payload.get("nonce", "")),
        code_verifier=str(payload.get("code_verifier", "")),
        tenant_id=str(payload.get("tenant_id", "")),
        next_url=str(payload.get("next_url", "")),
    )


def validate_state(expected_state: str, auth_state: OIDCAuthState) -> None:
    if not expected_state or not auth_state.state:
        raise ValueError("Missing state")
    if auth_state.state != expected_state:
        raise ValueError("State mismatch")


def validate_nonce(expected_nonce: str, token_nonce: Any) -> None:
    if not expected_nonce:
        raise ValueError("Missing nonce")
    if token_nonce is None:
        raise ValueError("Missing token nonce")
    if str(token_nonce) != expected_nonce:
        raise ValueError("Nonce mismatch")
