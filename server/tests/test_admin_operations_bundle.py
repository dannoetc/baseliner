import uuid
from datetime import timedelta

from baseliner_server.api.deps import hash_token
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import DeviceAuthToken
from sqlalchemy import select


def _utcnow():
    return utcnow()


def _create_tenant(client, name: str) -> str:
    resp = client.post("/api/v1/admin/tenants", json={"name": name})
    assert resp.status_code == 200, resp.text
    return resp.json()["tenant"]["id"]


def test_admin_key_revocation_blocks_auth(client, db):
    tenant_id = _create_tenant(client, "tenant-admin-key-revoke")

    issue_resp = client.post(
        "/api/v1/admin/admin-keys",
        json={"tenant_id": tenant_id, "scope": "tenant_admin", "note": "temp"},
    )
    assert issue_resp.status_code == 200, issue_resp.text
    issued = issue_resp.json()
    raw_key = issued["admin_key"]
    key_id = issued["key_id"]

    revoke_resp = client.post(
        f"/api/v1/admin/admin-keys/{key_id}/revoke", headers={"X-Tenant-ID": tenant_id}
    )
    assert revoke_resp.status_code == 200, revoke_resp.text

    auth_headers = {"X-Admin-Key": raw_key, "X-Tenant-ID": tenant_id}
    denied = client.get("/api/v1/admin/devices", headers=auth_headers)
    assert denied.status_code == 401


def test_admin_key_list_respects_effective_tenant(client):
    tenant_a = _create_tenant(client, "tenant-a")
    tenant_b = _create_tenant(client, "tenant-b")

    key_a = client.post(
        "/api/v1/admin/admin-keys",
        json={"tenant_id": tenant_a, "scope": "tenant_admin", "note": "A"},
    ).json()
    key_b = client.post(
        "/api/v1/admin/admin-keys",
        json={"tenant_id": tenant_b, "scope": "tenant_admin", "note": "B"},
    ).json()

    list_a = client.get(
        "/api/v1/admin/admin-keys", headers={"X-Tenant-ID": tenant_a}
    ).json()
    assert all(it["tenant_id"] == tenant_a for it in list_a["items"])
    assert any(it["id"] == key_a["key_id"] for it in list_a["items"])
    assert all(it["tenant_id"] != tenant_b for it in list_a["items"])

    tenant_headers = {"X-Admin-Key": key_a["admin_key"], "X-Tenant-ID": tenant_b}
    tenant_view = client.get("/api/v1/admin/admin-keys", headers=tenant_headers)
    assert tenant_view.status_code == 200
    body = tenant_view.json()
    assert all(it["tenant_id"] == tenant_a for it in body["items"])
    assert any(it["id"] == key_a["key_id"] for it in body["items"])
    assert all(it["tenant_id"] != tenant_b for it in body["items"])

    list_b = client.get(
        "/api/v1/admin/admin-keys", headers={"X-Tenant-ID": tenant_b}
    ).json()
    assert any(it["id"] == key_b["key_id"] for it in list_b["items"])
    assert all(it["tenant_id"] == tenant_b for it in list_b["items"])


def test_device_token_history_and_revoke(client, db):
    enroll_resp = client.post("/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600})
    assert enroll_resp.status_code == 200, enroll_resp.text
    enroll_token = enroll_resp.json()["token"]

    payload = {
        "enroll_token": enroll_token,
        "device_key": "history-device",
        "hostname": "hist-host",
        "os": "linux",
        "os_version": "1.0",
        "arch": "x64",
        "agent_version": "0.1",
        "tags": {"env": "test"},
    }
    enroll_resp = client.post("/api/v1/enroll", json=payload)
    assert enroll_resp.status_code == 200, enroll_resp.text
    device = enroll_resp.json()
    device_id = device["device_id"]
    token1 = device["device_token"]

    rotate_resp = client.post(f"/api/v1/admin/devices/{device_id}/revoke-token")
    assert rotate_resp.status_code == 200, rotate_resp.text
    token2 = rotate_resp.json()["device_token"]

    list_resp = client.get(f"/api/v1/admin/devices/{device_id}/tokens")
    assert list_resp.status_code == 200, list_resp.text
    list_body = list_resp.json()
    assert list_body["total"] >= 2
    token_ids = [uuid.UUID(it["id"]) for it in list_body["items"]]

    revoke_resp = client.post(
        f"/api/v1/admin/devices/{device_id}/tokens/{token_ids[0]}/revoke"
    )
    assert revoke_resp.status_code == 200, revoke_resp.text

    report_payload = {
        "started_at": _utcnow().isoformat(),
        "status": "succeeded",
        "items": [],
        "summary": {},
    }
    denied = client.post(
        "/api/v1/device/reports",
        headers={"Authorization": f"Bearer {token2}"},
        json=report_payload,
    )
    assert denied.status_code == 403
    db.expire_all()
    row = db.scalars(
        select(DeviceAuthToken).where(DeviceAuthToken.token_hash == hash_token(token2))
    ).first()
    assert row is not None and row.revoked_at is not None


def test_enroll_token_expiry_and_single_use(client, db):
    past = _utcnow() - timedelta(hours=1)
    expired_resp = client.post(
        "/api/v1/admin/enroll-tokens",
        json={"expires_at": past.isoformat()},
    )
    assert expired_resp.status_code == 200, expired_resp.text
    expired_token = expired_resp.json()["token"]

    enroll_payload = {
        "enroll_token": expired_token,
        "device_key": "expired-device",
        "hostname": "exp",
        "os": "linux",
        "os_version": "1.0",
        "arch": "x64",
        "agent_version": "0.1",
        "tags": {"env": "test"},
    }
    denied = client.post("/api/v1/enroll", json=enroll_payload)
    assert denied.status_code == 403

    active_resp = client.post(
        "/api/v1/admin/enroll-tokens",
        json={"expires_in_seconds": 3600, "note": "single"},
    )
    assert active_resp.status_code == 200, active_resp.text
    active_token = active_resp.json()["token"]

    enroll_payload["enroll_token"] = active_token
    enroll_payload["device_key"] = "active-device"
    success = client.post("/api/v1/enroll", json=enroll_payload)
    assert success.status_code == 200, success.text
    token_value = success.json()["device_token"]

    db.expire_all()
    rows = db.scalars(
        select(DeviceAuthToken).where(DeviceAuthToken.token_hash == hash_token(token_value))
    ).all()
    assert rows

    reuse = client.post("/api/v1/enroll", json=enroll_payload)
    assert reuse.status_code == 409


def test_enroll_token_list_defaults_to_active(client, db):
    active_token = client.post(
        "/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600}
    ).json()

    expired_resp = client.post(
        "/api/v1/admin/enroll-tokens",
        json={"expires_at": (_utcnow() - timedelta(minutes=5)).isoformat()},
    )
    assert expired_resp.status_code == 200, expired_resp.text

    used_token = client.post(
        "/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600}
    ).json()

    enroll_payload = {
        "enroll_token": used_token["token"],
        "device_key": "used-device-list",
        "hostname": "used-host",
        "os": "linux",
        "os_version": "1.0",
        "arch": "x64",
        "agent_version": "0.1",
        "tags": {"env": "test"},
    }
    used_enroll = client.post("/api/v1/enroll", json=enroll_payload)
    assert used_enroll.status_code == 200, used_enroll.text

    revoked_token = client.post(
        "/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600}
    ).json()
    revoke_resp = client.post(
        f"/api/v1/admin/enroll-tokens/{revoked_token['token_id']}/revoke",
        json={},
    )
    assert revoke_resp.status_code == 200, revoke_resp.text

    default_list = client.get("/api/v1/admin/enroll-tokens")
    assert default_list.status_code == 200, default_list.text
    default_statuses = {item["status"] for item in default_list.json().get("items", [])}
    assert default_statuses == {"active"}
    ids = {item["id"] for item in default_list.json().get("items", [])}
    assert active_token["token_id"] in ids
    assert used_token["token_id"] not in ids
    assert revoked_token["token_id"] not in ids


def test_enroll_token_list_status_all_includes_all_states(client):
    active = client.post(
        "/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600}
    ).json()["token_id"]

    used_token = client.post(
        "/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600}
    ).json()
    enroll_payload = {
        "enroll_token": used_token["token"],
        "device_key": "used-device-all",
        "hostname": "used-host",
        "os": "linux",
        "os_version": "1.0",
        "arch": "x64",
        "agent_version": "0.1",
        "tags": {"env": "test"},
    }
    enroll_resp = client.post("/api/v1/enroll", json=enroll_payload)
    assert enroll_resp.status_code == 200, enroll_resp.text

    expired = client.post(
        "/api/v1/admin/enroll-tokens",
        json={"expires_at": (_utcnow() - timedelta(minutes=10)).isoformat()},
    ).json()["token_id"]

    revoked = client.post(
        "/api/v1/admin/enroll-tokens", json={"expires_in_seconds": 3600}
    ).json()["token_id"]
    revoked_resp = client.post(
        f"/api/v1/admin/enroll-tokens/{revoked}/revoke",
        json={},
    )
    assert revoked_resp.status_code == 200, revoked_resp.text

    other_tenant = _create_tenant(client, "other-tenant")
    other_token_resp = client.post(
        "/api/v1/admin/enroll-tokens",
        headers={"X-Tenant-ID": other_tenant},
        json={"expires_in_seconds": 3600},
    )
    assert other_token_resp.status_code == 200, other_token_resp.text

    list_resp = client.get("/api/v1/admin/enroll-tokens", params={"status": "all"})
    assert list_resp.status_code == 200, list_resp.text
    items = list_resp.json().get("items", [])
    statuses = {item["status"] for item in items}
    assert statuses == {"active", "used", "expired", "revoked"}
    ids = {item["id"] for item in items}
    assert active in ids and expired in ids and revoked in ids and used_token["token_id"] in ids
    assert other_token_resp.json()["token_id"] not in ids
