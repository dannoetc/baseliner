from __future__ import annotations

from baseliner_server.core.config import settings
from baseliner_server.core.integration_secrets import decrypt_secret, encrypt_secret


def test_integration_secret_uses_dedicated_key(monkeypatch):
    key = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    monkeypatch.setattr(settings, "integration_secret_key", key)
    monkeypatch.setattr(settings, "oidc_secret_key", None)
    enc = encrypt_secret("integration-secret")
    assert decrypt_secret(enc) == "integration-secret"


def test_integration_secret_fallbacks_to_oidc_key(monkeypatch):
    key = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    monkeypatch.setattr(settings, "integration_secret_key", None)
    monkeypatch.setattr(settings, "oidc_secret_key", key)
    enc = encrypt_secret("fallback-secret")
    assert decrypt_secret(enc) == "fallback-secret"
