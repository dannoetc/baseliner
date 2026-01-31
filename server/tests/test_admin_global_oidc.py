from __future__ import annotations

<<<<<<< HEAD
from typing import Generator
=======
from collections.abc import Generator
>>>>>>> f51b4f1d64cbca7f1c6e10e444a561bb8be33cf6

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def reset_global_oidc_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
    """Ensure each test leaves global OIDC settings unchanged."""
    from baseliner_server.core.config import settings

    original = {
        "oidc_enabled": settings.oidc_enabled,
        "oidc_required_for_admin": settings.oidc_required_for_admin,
        "allow_admin_keys_with_oidc": settings.allow_admin_keys_with_oidc,
        "allow_oidc_admin_key_fallback": settings.allow_oidc_admin_key_fallback,
        "oidc_issuer": settings.oidc_issuer,
        "oidc_audience": settings.oidc_audience,
        "oidc_jwks_url": settings.oidc_jwks_url,
        "oidc_discovery_url": settings.oidc_discovery_url,
        "oidc_jwks_cache_seconds": settings.oidc_jwks_cache_seconds,
        "oidc_clock_skew_seconds": settings.oidc_clock_skew_seconds,
        "oidc_superadmin_groups": settings.oidc_superadmin_groups,
        "oidc_superadmin_claim": settings.oidc_superadmin_claim,
    }

    yield

    for key, value in original.items():
        monkeypatch.setattr(settings, key, value)


def test_get_global_oidc_settings_defaults(client: TestClient, monkeypatch):
    """GET /api/v1/admin/oidc returns current global OIDC settings."""
    from baseliner_server.core.config import settings

    # Reset to defaults
    monkeypatch.setattr(settings, "oidc_enabled", False)

    response = client.get("/api/v1/admin/oidc")
    assert response.status_code == 200
    data = response.json()
    assert "enabled" in data
    assert "required_for_admin" in data
    assert "issuer" in data
    assert "audience" in data


def test_upsert_global_oidc_settings_enable(client: TestClient, monkeypatch):
    """PUT /api/v1/admin/oidc can enable global OIDC with required fields."""
    from baseliner_server.core.config import settings

    # Reset to defaults
    monkeypatch.setattr(settings, "oidc_enabled", False)

    # First, get current settings
    response = client.get("/api/v1/admin/oidc")
    assert response.status_code == 200

    # Enable OIDC with required fields
    payload = {
        "enabled": True,
        "issuer": "https://issuer.example.com",
        "audience": "baseliner-api",
    }
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "settings" in data
    assert data["settings"]["enabled"] is True
    assert data["settings"]["issuer"] == "https://issuer.example.com"
    assert data["settings"]["audience"] == "baseliner-api"

    # Verify settings persisted
    response = client.get("/api/v1/admin/oidc")
    assert response.status_code == 200
    data = response.json()
    assert data["enabled"] is True
    assert data["issuer"] == "https://issuer.example.com"
    assert data["audience"] == "baseliner-api"

    # Reset
    monkeypatch.setattr(settings, "oidc_enabled", False)


def test_upsert_global_oidc_settings_disable(client: TestClient, monkeypatch):
    """PUT /api/v1/admin/oidc can disable global OIDC."""
    from baseliner_server.core.config import settings

    # Reset to defaults
    monkeypatch.setattr(settings, "oidc_enabled", False)

    payload = {"enabled": False}
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["settings"]["enabled"] is False


def test_upsert_global_oidc_settings_validation_no_audience_when_enabled(
    client: TestClient, monkeypatch
):
    """PUT /api/v1/admin/oidc validates audience is required when enabled."""
    from baseliner_server.core.config import settings

    # Clear any existing audience
    monkeypatch.setattr(settings, "oidc_audience", None)

    payload = {
        "enabled": True,
        "issuer": "https://issuer.example.com",
        # Missing audience
    }
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 400
    assert "audience is required" in response.json()["detail"]


def test_upsert_global_oidc_settings_validation_no_issuer_when_enabled(
    client: TestClient, monkeypatch
):
    """PUT /api/v1/admin/oidc validates issuer or discovery_url is required when enabled."""
    from baseliner_server.core.config import settings

    # Clear any existing issuer/discovery_url
    monkeypatch.setattr(settings, "oidc_issuer", None)
    monkeypatch.setattr(settings, "oidc_discovery_url", None)

    payload = {
        "enabled": True,
        "audience": "baseliner-api",
        # Missing issuer and discovery_url
    }
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 400
    assert "issuer or discovery_url is required" in response.json()["detail"]


def test_upsert_global_oidc_settings_validation_required_for_admin_requires_enabled(
    client: TestClient, monkeypatch
):
    """PUT /api/v1/admin/oidc validates required_for_admin requires enabled=True."""
    from baseliner_server.core.config import settings

    # Reset to defaults
    monkeypatch.setattr(settings, "oidc_enabled", False)

    payload = {
        "enabled": False,
        "required_for_admin": True,
    }
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 400
    assert "OIDC must be enabled when required_for_admin is true" in response.json()["detail"]


def test_upsert_global_oidc_settings_validation_negative_cache_seconds(client: TestClient):
    """PUT /api/v1/admin/oidc validates jwks_cache_seconds is non-negative."""
    payload = {
        "enabled": True,
        "issuer": "https://issuer.example.com",
        "audience": "baseliner-api",
        "jwks_cache_seconds": -100,
    }
    resp = client.put("/api/v1/admin/oidc", json=payload)
    assert resp.status_code == 400
    assert "jwks_cache_seconds must be non-negative" in resp.json()["detail"]


def test_upsert_global_oidc_settings_validation_negative_clock_skew(
    client: TestClient, monkeypatch
):
    """PUT /api/v1/admin/oidc validates clock_skew_seconds is non-negative."""
    from baseliner_server.core.config import settings

    # Reset to defaults
    monkeypatch.setattr(settings, "oidc_enabled", False)

    payload = {
        "enabled": True,
        "issuer": "https://issuer.example.com",
        "audience": "baseliner-api",
        "clock_skew_seconds": -30,
    }
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 400
    assert "clock_skew_seconds must be non-negative" in response.json()["detail"]


def test_global_oidc_settings_full_config(client: TestClient, monkeypatch):
    """PUT /api/v1/admin/oidc can set all optional fields."""
    from baseliner_server.core.config import settings

    # Reset to defaults
    monkeypatch.setattr(settings, "oidc_enabled", False)

    payload = {
        "enabled": True,
        "required_for_admin": True,
        "allow_admin_keys_with_oidc": False,
        "allow_oidc_admin_key_fallback": True,
        "issuer": "https://auth.example.com",
        "audience": "baseliner",
        "jwks_url": "https://auth.example.com/.well-known/jwks.json",
        "discovery_url": "https://auth.example.com/.well-known/openid-configuration",
        "jwks_cache_seconds": 3600,
        "clock_skew_seconds": 60,
        "superadmin_groups": "admins,superusers",
        "superadmin_claim": "roles",
    }
    response = client.put("/api/v1/admin/oidc", json=payload)
    assert response.status_code == 200
    data = response.json()
    settings_out = data["settings"]
    assert settings_out["enabled"] is True
    assert settings_out["required_for_admin"] is True
    assert settings_out["allow_admin_keys_with_oidc"] is False
    assert settings_out["allow_oidc_admin_key_fallback"] is True
    assert settings_out["issuer"] == "https://auth.example.com"
    assert settings_out["audience"] == "baseliner"
    assert settings_out["jwks_url"] == "https://auth.example.com/.well-known/jwks.json"
    assert (
        settings_out["discovery_url"] == "https://auth.example.com/.well-known/openid-configuration"
    )
    assert settings_out["jwks_cache_seconds"] == 3600
    assert settings_out["clock_skew_seconds"] == 60
    assert settings_out["superadmin_groups"] == "admins,superusers"
    assert settings_out["superadmin_claim"] == "roles"

    # Reset
    monkeypatch.setattr(settings, "oidc_enabled", False)
    monkeypatch.setattr(settings, "oidc_required_for_admin", False)
    monkeypatch.setattr(settings, "oidc_superadmin_groups", None)
    monkeypatch.setattr(settings, "oidc_superadmin_claim", None)
