from __future__ import annotations


def test_admin_whoami_requires_explicit_auth(user_client):
    resp = user_client.get("/api/v1/admin/whoami")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Authentication required"


def test_auth_whoami_requires_explicit_auth(user_client):
    resp = user_client.get("/api/v1/auth/whoami")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Authentication required"


def test_auth_tenants_requires_explicit_auth(user_client):
    resp = user_client.get("/api/v1/auth/tenants")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Authentication required"


def test_auth_discover_remains_public(user_client):
    resp = user_client.post("/api/v1/auth/discover", json={"identifier": "user@example.com"})
    assert resp.status_code == 200
    body = resp.json()
    assert "mode" in body
