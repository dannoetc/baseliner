from __future__ import annotations

from baseliner_server.core.config import settings


def _create_tenant_and_key(client) -> tuple[str, str]:
    created = client.post("/api/v1/admin/tenants", json={"name": "integration-tenant"})
    assert created.status_code == 200, created.text
    tenant_id = created.json()["tenant"]["id"]

    issued = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/admin-keys",
        json={"scope": "tenant_admin", "note": "integration-test"},
    )
    assert issued.status_code == 200, issued.text
    admin_key = issued.json()["admin_key"]
    return tenant_id, admin_key


def test_tenant_admin_lists_providers(client):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    resp = client.get("/api/v1/admin/integrations/providers", headers=headers)
    assert resp.status_code == 200, resp.text
    providers = {item["provider"] for item in resp.json()["items"]}
    assert {"microsoft365", "syncro", "defender"}.issubset(providers)


def test_tenant_admin_upserts_and_validates_connection(client):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    upsert = client.put(
        "/api/v1/admin/integrations/connections/syncro",
        headers=headers,
        json={
            "display_name": "Primary Syncro",
            "enabled": True,
            "config": {"subdomain": "acme"},
        },
    )
    assert upsert.status_code == 200, upsert.text
    body = upsert.json()["connection"]
    assert body["provider"] == "syncro"
    assert body["status"] == "pending"

    validate = client.get("/api/v1/admin/integrations/connections/syncro/validate", headers=headers)
    assert validate.status_code == 200, validate.text
    assert validate.json()["ok"] is False
    assert "api_key" in validate.json()["missing_fields"]


def test_tenant_admin_can_sync_after_secret_set(client, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    monkeypatch.setattr(
        settings,
        "oidc_secret_key",
        "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    )

    upsert = client.put(
        "/api/v1/admin/integrations/connections/syncro",
        headers=headers,
        json={
            "enabled": True,
            "config": {"subdomain": "acme"},
            "secrets": {"api_key": "syncro-secret-token"},
        },
    )
    assert upsert.status_code == 200, upsert.text
    assert upsert.json()["connection"]["status"] == "connected"

    sync = client.post(
        "/api/v1/admin/integrations/connections/syncro/sync",
        headers=headers,
        json={"reason": "manual-test"},
    )
    assert sync.status_code == 200, sync.text
    body = sync.json()
    payload = body["connection"]
    assert body["job_id"]
    assert payload["last_sync_status"] == "pending"
    assert payload["status"] == "pending"

    runs = client.get("/api/v1/admin/integrations/sync-runs", headers=headers)
    assert runs.status_code == 200, runs.text
    assert runs.json()["total"] == 1

    duplicate = client.post(
        "/api/v1/admin/integrations/connections/syncro/sync",
        headers=headers,
        json={"reason": "duplicate"},
    )
    assert duplicate.status_code == 200, duplicate.text
    assert body["job_id"]
    assert duplicate.json()["job_id"] == body["job_id"]


def test_tenant_integration_worker_status_visible(client):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    status = client.get("/api/v1/admin/integrations/worker/status", headers=headers)
    assert status.status_code == 200, status.text
    payload = status.json()
    assert {"pending", "running", "stale_running"}.issubset(payload.keys())
