from baseliner_server.core.tenancy import DEFAULT_TENANT_ID


def _find_key(items, key_id):
    for item in items:
        if str(item["id"]) == str(key_id):
            return item
    return None


def test_service_api_key_lifecycle(client):
    tenant_id = str(DEFAULT_TENANT_ID)
    create = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/service-keys",
        json={"name": "automation", "scopes": ["devices:read", "tenants:members:write"]},
    )
    assert create.status_code == 200, create.text
    created = create.json()
    token = created["token"]
    key_id = created["id"]

    listed = client.get(f"/api/v1/admin/tenants/{tenant_id}/service-keys")
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert "token" not in payload
    assert payload["items"], payload
    assert all("token" not in item for item in payload["items"])
    created_item = _find_key(payload["items"], key_id)
    assert created_item is not None
    assert created_item["prefix"]

    whoami = client.get("/api/v1/auth/whoami", headers={"X-Api-Key": token})
    assert whoami.status_code == 200, whoami.text
    whoami_data = whoami.json()
    assert whoami_data["principal_type"] == "service_key"
    sk = whoami_data["service_key"]
    assert sk["prefix"] == created_item["prefix"]
    assert sk["tenant_id"] == tenant_id

    listed_after = client.get(f"/api/v1/admin/tenants/{tenant_id}/service-keys")
    assert listed_after.status_code == 200, listed_after.text
    refreshed = _find_key(listed_after.json()["items"], key_id)
    assert refreshed["last_used_at"] is not None

    revoke = client.post(f"/api/v1/admin/tenants/{tenant_id}/service-keys/{key_id}/revoke")
    assert revoke.status_code == 200, revoke.text
    revoke_data = revoke.json()
    assert revoke_data["revoked_at"] is not None

    unauthorized = client.get("/api/v1/auth/whoami", headers={"X-Api-Key": token})
    assert unauthorized.status_code == 401

    audit_created = client.get("/api/v1/admin/audit", params={"action": "service_api_key.created"})
    assert audit_created.status_code == 200, audit_created.text
    assert any(it["target_id"] == key_id for it in audit_created.json()["items"])

    audit_revoked = client.get("/api/v1/admin/audit", params={"action": "service_api_key.revoked"})
    assert audit_revoked.status_code == 200, audit_revoked.text
    assert any(it["target_id"] == key_id for it in audit_revoked.json()["items"])
