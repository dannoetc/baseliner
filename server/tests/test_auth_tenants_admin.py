from __future__ import annotations

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_TENANT_NAME


def test_auth_tenants_superadmin_key_returns_memberships(client):
    created = client.post("/api/v1/admin/tenants", json={"name": "superadmin-visible"})
    assert created.status_code == 200, created.text
    extra_tenant_id = created.json()["tenant"]["id"]

    resp = client.get("/api/v1/auth/tenants")
    assert resp.status_code == 200, resp.text

    memberships = resp.json()["memberships"]
    assert memberships
    tenant_ids = {m["tenant_id"] for m in memberships}
    assert str(DEFAULT_TENANT_ID) in tenant_ids
    assert extra_tenant_id in tenant_ids
    default_membership = next(m for m in memberships if m["tenant_id"] == str(DEFAULT_TENANT_ID))
    assert default_membership["tenant_name"] == DEFAULT_TENANT_NAME
    assert default_membership["role"] == "superadmin"


def test_auth_tenants_tenant_admin_key_returns_effective_tenant_only(client):
    created = client.post("/api/v1/admin/tenants", json={"name": "auth-tenants-tenant-admin"})
    assert created.status_code == 200, created.text
    tenant_id = created.json()["tenant"]["id"]

    issued = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/admin-keys",
        json={"scope": "tenant_admin", "note": "auth-tenants-test"},
    )
    assert issued.status_code == 200, issued.text
    tenant_admin_key = issued.json()["admin_key"]

    resp = client.get("/api/v1/auth/tenants", headers={"X-Admin-Key": tenant_admin_key})
    assert resp.status_code == 200, resp.text
    memberships = resp.json()["memberships"]
    assert len(memberships) == 1
    assert memberships[0]["tenant_id"] == tenant_id
    assert memberships[0]["role"] == "tenant_admin"
