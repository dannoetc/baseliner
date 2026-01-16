from __future__ import annotations

import httpx
import pytest
from baseliner_server.core.config import settings
from baseliner_server.core.oidc_secrets import decrypt_secret, encrypt_secret
from baseliner_server.services.oidc_discovery import OIDCDiscoveryError, discover_oidc
from baseliner_server.services.oidc_flow import (
    OIDCAuthState,
    validate_nonce,
    validate_state,
)
from cryptography.fernet import Fernet


def test_oidc_secret_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr(settings, "oidc_secret_key", key)
    plaintext = "super-secret"
    enc = encrypt_secret(plaintext)
    assert enc != plaintext
    assert decrypt_secret(enc) == plaintext


def test_oidc_discovery_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail(*_args, **_kwargs):
        raise httpx.ConnectError("boom")

    monkeypatch.setattr(httpx, "get", _fail)
    with pytest.raises(OIDCDiscoveryError, match="OIDC discovery failed"):
        discover_oidc("https://issuer.example.com")


def test_oidc_state_and_nonce_validation() -> None:
    auth_state = OIDCAuthState(
        state="state-123",
        nonce="nonce-456",
        code_verifier="verifier",
        tenant_id="tenant",
        next_url="/",
    )

    validate_state("state-123", auth_state)
    validate_nonce("nonce-456", "nonce-456")

    with pytest.raises(ValueError, match="State mismatch"):
        validate_state("state-999", auth_state)

    with pytest.raises(ValueError, match="Nonce mismatch"):
        validate_nonce("nonce-456", "wrong")
