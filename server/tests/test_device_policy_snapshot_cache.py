from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.api.v1 import device as device_api
from baseliner_server.db.models import Policy
from baseliner_server.services.policy_cache import policy_snapshot_cache


def _enroll(user_client, admin_headers, suffix: str) -> dict[str, str]:
    token_resp = user_client.post("/api/v1/admin/enroll-tokens", headers=admin_headers, json={})
    assert token_resp.status_code == 200, token_resp.text
    enroll_token = token_resp.json()["token"]

    payload = {
        "enroll_token": enroll_token,
        "device_key": f"CACHE-{suffix}-{uuid.uuid4().hex[:6]}".upper(),
        "hostname": f"cache-{suffix}",
        "os": "windows",
        "os_version": "11",
        "arch": "x64",
        "agent_version": "1.0.0",
        "tags": {},
    }
    enroll = user_client.post("/api/v1/enroll", json=payload)
    assert enroll.status_code == 200, enroll.text
    return enroll.json()


def _create_policy(user_client, admin_headers, name: str, resource_id: str) -> str:
    resp = user_client.post(
        "/api/v1/admin/policies",
        headers=admin_headers,
        json={
            "name": name,
            "description": name,
            "schema_version": "1.0",
            "is_active": True,
            "document": {
                "schema_version": "1",
                "resources": [
                    {
                        "type": "winget.package",
                        "id": resource_id,
                        "package_id": resource_id,
                        "name": name,
                    }
                ],
            },
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["policy_id"]


def _assign(user_client, admin_headers, *, device_id: str, policy_name: str) -> None:
    resp = user_client.post(
        "/api/v1/admin/assign-policy",
        headers=admin_headers,
        json={
            "device_id": device_id,
            "policy_name": policy_name,
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert resp.status_code == 200, resp.text


def test_repeated_policy_requests_use_cache_hit(user_client, admin_headers, monkeypatch):
    policy_snapshot_cache.clear()
    calls = {"count": 0}
    real_compile = device_api.compile_effective_policy

    def _counted(*args, **kwargs):
        calls["count"] += 1
        return real_compile(*args, **kwargs)

    monkeypatch.setattr(device_api, "compile_effective_policy", _counted)

    device = _enroll(user_client, admin_headers, "A")
    _create_policy(user_client, admin_headers, "cache-policy-a", "cache-a")
    _assign(user_client, admin_headers, device_id=device["device_id"], policy_name="cache-policy-a")

    headers = {"Authorization": f"Bearer {device['device_token']}"}
    r1 = user_client.get("/api/v1/device/policy", headers=headers)
    r2 = user_client.get("/api/v1/device/policy", headers=headers)

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.headers.get("X-Baseliner-Cache") == "miss"
    assert r2.headers.get("X-Baseliner-Cache") == "hit"
    assert calls["count"] == 1


def test_policy_and_assignment_mutations_invalidate_cache(user_client, admin_headers, monkeypatch):
    policy_snapshot_cache.clear()
    calls = {"count": 0}
    real_compile = device_api.compile_effective_policy

    def _counted(*args, **kwargs):
        calls["count"] += 1
        return real_compile(*args, **kwargs)

    monkeypatch.setattr(device_api, "compile_effective_policy", _counted)

    device = _enroll(user_client, admin_headers, "B")
    _create_policy(user_client, admin_headers, "cache-policy-b", "cache-b")
    _assign(user_client, admin_headers, device_id=device["device_id"], policy_name="cache-policy-b")
    headers = {"Authorization": f"Bearer {device['device_token']}"}

    assert user_client.get("/api/v1/device/policy", headers=headers).status_code == 200
    assert (
        user_client.get("/api/v1/device/policy", headers=headers).headers.get("X-Baseliner-Cache")
        == "hit"
    )
    assert calls["count"] == 1

    # Policy document mutation should invalidate.
    _create_policy(user_client, admin_headers, "cache-policy-b", "cache-b-updated")
    assert (
        user_client.get("/api/v1/device/policy", headers=headers).headers.get("X-Baseliner-Cache")
        == "miss"
    )
    assert calls["count"] == 2

    # Assignment mutation should invalidate.
    clear_resp = user_client.delete(
        f"/api/v1/admin/devices/{device['device_id']}/assignments",
        headers=admin_headers,
    )
    assert clear_resp.status_code == 200, clear_resp.text
    assert (
        user_client.get("/api/v1/device/policy", headers=headers).headers.get("X-Baseliner-Cache")
        == "miss"
    )
    assert calls["count"] == 3
    assert (
        user_client.get("/api/v1/device/policy", headers=headers).headers.get("X-Baseliner-Cache")
        == "hit"
    )
    assert calls["count"] == 3


def test_cache_key_is_tenant_isolated(client, db, monkeypatch):
    from baseliner_server.api.deps import hash_admin_key
    from baseliner_server.core.config import settings
    from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
    from baseliner_server.db.models import AdminKey, AdminScope, Tenant

    policy_snapshot_cache.clear()
    calls = {"count": 0}
    real_compile = device_api.compile_effective_policy

    def _counted(*args, **kwargs):
        calls["count"] += 1
        return real_compile(*args, **kwargs)

    monkeypatch.setattr(device_api, "compile_effective_policy", _counted)

    tenant_b = Tenant(name="cache-tenant-b", is_active=True)
    db.add(tenant_b)
    db.add(
        AdminKey(
            tenant_id=tenant_b.id,
            key_hash=hash_admin_key("cache-tenant-b-admin"),
            scope=AdminScope.tenant_admin,
            note="cache-tenant-b",
        )
    )
    db.commit()

    headers_a = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    headers_b = {"X-Admin-Key": "cache-tenant-b-admin", "X-Tenant-ID": str(tenant_b.id)}

    device_a = _enroll(client, headers_a, "TA")
    device_b = _enroll(client, headers_b, "TB")
    _create_policy(client, headers_a, "tenant-a-policy", "tenant-a")
    _create_policy(client, headers_b, "tenant-b-policy", "tenant-b")
    _assign(client, headers_a, device_id=device_a["device_id"], policy_name="tenant-a-policy")
    _assign(client, headers_b, device_id=device_b["device_id"], policy_name="tenant-b-policy")

    ra1 = client.get(
        "/api/v1/device/policy", headers={"Authorization": f"Bearer {device_a['device_token']}"}
    )
    rb1 = client.get(
        "/api/v1/device/policy", headers={"Authorization": f"Bearer {device_b['device_token']}"}
    )
    ra2 = client.get(
        "/api/v1/device/policy", headers={"Authorization": f"Bearer {device_a['device_token']}"}
    )
    rb2 = client.get(
        "/api/v1/device/policy", headers={"Authorization": f"Bearer {device_b['device_token']}"}
    )

    assert [ra1.headers.get("X-Baseliner-Cache"), rb1.headers.get("X-Baseliner-Cache")] == [
        "miss",
        "miss",
    ]
    assert [ra2.headers.get("X-Baseliner-Cache"), rb2.headers.get("X-Baseliner-Cache")] == [
        "hit",
        "hit",
    ]
    assert calls["count"] == 2


def test_policy_invalidation_timestamp_busts_cache_after_explicit_invalidation(
    user_client, admin_headers, db, monkeypatch
):
    policy_snapshot_cache.clear()
    calls = {"count": 0}
    real_compile = device_api.compile_effective_policy

    def _counted(*args, **kwargs):
        calls["count"] += 1
        return real_compile(*args, **kwargs)

    monkeypatch.setattr(device_api, "compile_effective_policy", _counted)

    device = _enroll(user_client, admin_headers, "REV")
    policy_id = _create_policy(user_client, admin_headers, "cache-policy-rev", "cache-rev-a")
    _assign(
        user_client,
        admin_headers,
        device_id=device["device_id"],
        policy_name="cache-policy-rev",
    )

    headers = {"Authorization": f"Bearer {device['device_token']}"}
    r1 = user_client.get("/api/v1/device/policy", headers=headers)
    r2 = user_client.get("/api/v1/device/policy", headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.headers.get("X-Baseliner-Cache") == "miss"
    assert r2.headers.get("X-Baseliner-Cache") == "hit"
    assert calls["count"] == 1

    # Simulate a direct policy document update plus the supported invalidation path.
    from baseliner_server.api.v1.admin._common import _invalidate_device_policies

    pol = db.get(Policy, uuid.UUID(policy_id))
    assert pol is not None
    pol.document = {
        "schema_version": "1",
        "resources": [
            {
                "type": "winget.package",
                "id": "cache-rev-b",
                "package_id": "cache-rev-b",
                "name": "cache-policy-rev",
            }
        ],
    }
    pol.updated_at = datetime.now(timezone.utc)
    db.add(pol)
    db.commit()
    _invalidate_device_policies(db, [uuid.UUID(device["device_id"])])

    r3 = user_client.get("/api/v1/device/policy", headers=headers)
    assert r3.status_code == 200
    assert r3.headers.get("X-Baseliner-Cache") == "miss"
    assert calls["count"] == 2
