from __future__ import annotations

from fastapi.testclient import TestClient


def _create_tenant(client: TestClient, name: str) -> str:
    r = client.post(
        "/api/v1/admin/admin/tenants",
        json={"name": name},
    )
    assert r.status_code == 200, r.text
    return r.json()["tenant"]["id"]


def _issue_tenant_admin_key(client: TestClient, tenant_id: str) -> str:
    r = client.post(
        f"/api/v1/admin/admin/tenants/{tenant_id}/admin-keys",
        json={"scope": "tenant_admin"},
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_superadmin_can_crud_global_and_tenant_can_view_global(client: TestClient) -> None:
    # Create a global (platform) item
    r = client.post(
        "/api/v1/admin/software-library/items",
        json={
            "name": "Google Chrome",
            "publisher": "Google",
            "category": "browser",
            "source_type": "winget",
            "winget_id": "Google.Chrome",
        },
    )
    assert r.status_code == 200, r.text
    global_item_id = r.json()["item"]["id"]

    # Create a tenant and issue a tenant admin key
    tenant_id = _create_tenant(client, name="t_swlib")
    tenant_admin_key = _issue_tenant_admin_key(client, tenant_id)

    # Tenant can list global catalog (read-only)
    r = client.get(
        f"/api/v1/admin/tenants/{tenant_id}/software-library/global",
        headers={"X-Admin-Key": tenant_admin_key},
    )
    assert r.status_code == 200, r.text
    ids = {it["id"] for it in r.json()["items"]}
    assert global_item_id in ids

    # Tenant cannot write global catalog
    r = client.post(
        "/api/v1/admin/software-library/items",
        headers={"X-Admin-Key": tenant_admin_key},
        json={
            "name": "Should fail",
            "source_type": "winget",
            "winget_id": "Foo.Bar",
        },
    )
    assert r.status_code in (401, 403), r.text


def test_tenant_crud_validate_and_cross_tenant_blocked(client: TestClient) -> None:
    # Two tenants
    tenant_a = _create_tenant(client, name="t_swlib_a")
    tenant_b = _create_tenant(client, name="t_swlib_b")

    key_a = _issue_tenant_admin_key(client, tenant_a)
    key_b = _issue_tenant_admin_key(client, tenant_b)

    # Validate request error: powershell without ps_script
    r = client.post(
        f"/api/v1/admin/tenants/{tenant_a}/software-library/items",
        headers={"X-Admin-Key": key_a},
        json={
            "name": "LOB App",
            "source_type": "powershell",
        },
    )
    assert r.status_code == 422, r.text

    # Create a tenant-scoped powershell item
    r = client.post(
        f"/api/v1/admin/tenants/{tenant_a}/software-library/items",
        headers={"X-Admin-Key": key_a},
        json={
            "name": "LOB App",
            "source_type": "powershell",
            "ps_script": "Write-Host 'install'",
            "detect_script": "exit 0",
        },
    )
    assert r.status_code == 200, r.text
    item_id = r.json()["item"]["id"]

    # Validate endpoint populates last_validated_at
    r = client.post(
        f"/api/v1/admin/tenants/{tenant_a}/software-library/items/{item_id}/validate",
        headers={"X-Admin-Key": key_a},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["result"]["ok"] is True
    assert body["item"]["last_validated_at"] is not None

    # Cross-tenant attempt blocked
    r = client.get(
        f"/api/v1/admin/tenants/{tenant_a}/software-library/items/{item_id}",
        headers={"X-Admin-Key": key_b},
    )
    assert r.status_code in (403, 404), r.text
