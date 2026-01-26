"""Tests for OIDC superadmin authentication.

This module tests the new functionality that allows OIDC-authenticated users
with specific groups or claims to be promoted to superadmin scope, enabling
per-customer instance deployments using OIDC for superadmin authentication.

NOTE: Full end-to-end OIDC tests are covered in test_auth_oidc.py.
This file focuses on regression tests for admin key auth and core logic.
"""

from __future__ import annotations

import pytest
from baseliner_server.api.deps import _is_oidc_superadmin
from baseliner_server.core.config import settings


@pytest.fixture(autouse=True)
def reset_superadmin_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure OIDC/superadmin settings are disabled for isolation."""
    monkeypatch.setattr(settings, "oidc_superadmin_groups", None)
    monkeypatch.setattr(settings, "oidc_superadmin_claim", None)
    monkeypatch.setattr(settings, "oidc_enabled", False)
    monkeypatch.setattr(settings, "oidc_required_for_admin", False)


def test_is_oidc_superadmin_no_config():
    """When no config, no one is a superadmin."""
    claims = {"groups": ["admins"], "sub": "user-123"}
    assert _is_oidc_superadmin(claims) is False


def test_is_oidc_superadmin_with_matching_group(monkeypatch):
    """User with matching group in token is promoted."""
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "baseliner-admins,system-ops")
    claims = {"groups": ["developers", "baseliner-admins"]}
    assert _is_oidc_superadmin(claims) is True


def test_is_oidc_superadmin_with_non_matching_group(monkeypatch):
    """User with non-matching groups is not promoted."""
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "baseliner-admins")
    claims = {"groups": ["developers", "ops"]}
    assert _is_oidc_superadmin(claims) is False


def test_is_oidc_superadmin_with_nested_claim(monkeypatch):
    """User with matching nested claim is promoted."""
    monkeypatch.setattr(settings, "oidc_superadmin_claim", "realm_access.roles")
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "")
    claims = {"realm_access": {"roles": ["user", "realm-admin"]}}
    assert _is_oidc_superadmin(claims) is True


def test_is_oidc_superadmin_nested_claim_missing(monkeypatch):
    """User without nested claim is not promoted."""
    monkeypatch.setattr(settings, "oidc_superadmin_claim", "realm_access.roles")
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "")
    claims = {"realm_access": {}}
    assert _is_oidc_superadmin(claims) is False


def test_is_oidc_superadmin_nested_claim_empty_list(monkeypatch):
    """Empty role list doesn't grant superadmin."""
    monkeypatch.setattr(settings, "oidc_superadmin_claim", "realm_access.roles")
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "")
    claims = {"realm_access": {"roles": []}}
    assert _is_oidc_superadmin(claims) is False


def test_admin_key_auth_still_works(client):
    """Regression test: existing admin key authentication should continue to work."""
    resp = client.get("/api/v1/admin/whoami")
    assert resp.status_code == 200
    body = resp.json()

    # Bootstrap admin key should return admin_key field, not oidc_admin
    assert body["admin_key"] is not None
    assert body["oidc_admin"] is None
    assert body["admin_key"]["scope"] == "superadmin"


def test_admin_key_creates_tenant(client):
    """Regression test: superadmin with key can still create tenants."""
    resp = client.post(
        "/api/v1/admin/tenants",
        json={"name": "regression-test-tenant", "is_active": True},
    )
    assert resp.status_code == 200, resp.text
    tenant_data = resp.json()
    assert tenant_data["tenant"]["name"] == "regression-test-tenant"
    assert tenant_data["tenant"]["is_active"] is True


def test_admin_key_creates_admin_key(client, db):
    """Regression test: superadmin with key can create tenant admin keys."""
    # Create a tenant
    resp = client.post(
        "/api/v1/admin/tenants",
        json={"name": "key-test-tenant", "is_active": True},
    )
    assert resp.status_code == 200
    tenant_id = resp.json()["tenant"]["id"]

    # Create an admin key
    resp = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/admin-keys",
        json={"scope": "tenant_admin", "note": "test-key"},
    )
    assert resp.status_code == 200, resp.text
    issued = resp.json()
    assert issued["admin_key"] is not None
    assert len(issued["admin_key"]) > 0


def test_is_oidc_superadmin_group_string(monkeypatch):
    """Single string group in token should be handled."""
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "admins")
    claims = {"groups": "admins"}  # String instead of list
    assert _is_oidc_superadmin(claims) is True


def test_is_oidc_superadmin_groups_with_spaces(monkeypatch):
    """Groups with leading/trailing spaces should be handled."""
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "  baseliner-admins  ,  ops  ")
    claims = {"groups": ["baseliner-admins"]}
    assert _is_oidc_superadmin(claims) is True


def test_is_oidc_superadmin_deep_nested_claim(monkeypatch):
    """Deep nested claims (3+ levels) should be supported."""
    monkeypatch.setattr(settings, "oidc_superadmin_claim", "org.admin.superadmin")
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "")
    claims = {"org": {"admin": {"superadmin": True}}}
    assert _is_oidc_superadmin(claims) is True


def test_is_oidc_superadmin_partial_nested_claim_missing(monkeypatch):
    """Partial nested path doesn't grant superadmin."""
    monkeypatch.setattr(settings, "oidc_superadmin_claim", "org.admin.superadmin")
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "")
    claims = {"org": {"other": "value"}}
    assert _is_oidc_superadmin(claims) is False


def test_is_oidc_superadmin_both_group_and_claim_configured(monkeypatch):
    """If both are configured, either matching gives superadmin."""
    monkeypatch.setattr(settings, "oidc_superadmin_groups", "admins")
    monkeypatch.setattr(settings, "oidc_superadmin_claim", "realm_access.roles")

    # Matches via group
    claims1 = {"groups": ["admins"], "realm_access": {"roles": []}}
    assert _is_oidc_superadmin(claims1) is True

    # Matches via claim
    claims2 = {"groups": ["developers"], "realm_access": {"roles": ["admin"]}}
    assert _is_oidc_superadmin(claims2) is True

    # Matches neither
    claims3 = {"groups": ["developers"], "realm_access": {"roles": []}}
    assert _is_oidc_superadmin(claims3) is False
