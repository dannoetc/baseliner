from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.api.deps import hash_admin_key
from baseliner_server.db.models import AdminKey, AdminScope, Tenant
from fastapi.testclient import TestClient


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_tenant_with_admin(db, *, name: str, admin_key: str) -> Tenant:
    tenant = Tenant(id=uuid.uuid4(), name=name, created_at=_utcnow(), is_active=True)
    db.add(tenant)
    db.add(
        AdminKey(
            tenant_id=tenant.id,
            key_hash=hash_admin_key(admin_key),
            scope=AdminScope.tenant_admin,
            note=name,
        )
    )
    db.commit()
    return tenant


def _make_enroll_payload(token: str, *, device_key: str) -> dict:
    return {
        "enroll_token": token,
        "device_key": device_key,
        "hostname": f"host-{device_key}",
        "os": "windows",
        "arch": "x64",
        "agent_version": "1.0.0",
        "tags": {},
    }


def _device_headers(token: str) -> dict[str, str]:
    # Ensure admin headers don't get accidentally applied.
    return {"Authorization": f"Bearer {token}", "X-Admin-Key": "", "X-Tenant-ID": ""}


def test_policy_can_reference_global_software_library_item_end_to_end(
    client: TestClient, db
) -> None:
    # Create a global catalog item (superadmin default headers on client)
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

    # Create a tenant + tenant admin key directly in DB (keeps test fast)
    tenant = _create_tenant_with_admin(db, name="t_pol_swlib", admin_key="t-pol-swlib-key")
    headers = {"X-Admin-Key": "t-pol-swlib-key", "X-Tenant-ID": str(tenant.id)}

    # Create a policy referencing the software library item
    policy = {
        "name": "uses-chrome",
        "description": "uses global swlib item",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": global_item_id,
                    "ensure": "present",
                }
            ]
        },
        "is_active": True,
    }
    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 200, r.text

    # Enroll a device into the tenant
    tok = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert tok.status_code == 200, tok.text
    enroll = client.post(
        "/api/v1/enroll",
        headers=headers,
        json=_make_enroll_payload(tok.json()["token"], device_key="SWLIB-DEV1"),
    )
    assert enroll.status_code == 200, enroll.text
    device = enroll.json()

    # Assign policy and fetch effective device policy
    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": device["device_id"],
            "policy_name": "uses-chrome",
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text

    eff = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert eff.status_code == 200, eff.text
    body = eff.json()

    resources = body["effective_policy"]["document"]["resources"]
    assert any(r.get("type") == "winget.package" for r in resources)
    assert all(r.get("type") != "software.library_item" for r in resources)


def test_policy_upsert_rejects_invalid_swlib_reference(client: TestClient, db) -> None:
    tenant = _create_tenant_with_admin(db, name="t_pol_swlib_bad", admin_key="t-pol-swlib-bad")
    headers = {"X-Admin-Key": "t-pol-swlib-bad", "X-Tenant-ID": str(tenant.id)}

    policy = {
        "name": "bad-ref",
        "description": "bad swlib",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(uuid.uuid4()),
                    "ensure": "present",
                }
            ]
        },
        "is_active": True,
    }

    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 422, r.text
    detail = r.json().get("detail")
    assert isinstance(detail, dict)
    assert detail.get("errors")
