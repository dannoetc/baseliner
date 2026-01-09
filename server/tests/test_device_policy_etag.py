from __future__ import annotations

import uuid


def _enroll_device(user_client, enroll_token: str) -> str:
    device_key = f"ETAG-TEST-{uuid.uuid4().hex[:8]}".upper()
    payload = {
        "enroll_token": enroll_token,
        "device_key": device_key,
        "hostname": device_key,
        "os": "windows",
        "os_version": "0",
        "arch": "AMD64",
        "agent_version": "0.0.0-test",
        "tags": {"env": "test"},
    }
    r = user_client.post("/api/v1/enroll", json=payload)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "device_token" in data
    return data["device_token"]


def test_device_policy_etag_not_modified(client, user_client, admin_headers):
    # Create an enroll token (admin)
    r = client.post("/api/v1/admin/enroll-tokens", headers=admin_headers, json={})
    assert r.status_code == 200, r.text
    enroll_token = r.json()["token"]

    device_token = _enroll_device(user_client, enroll_token)

    headers = {"Authorization": f"Bearer {device_token}"}

    r1 = user_client.get("/api/v1/device/policy", headers=headers)
    assert r1.status_code == 200, r1.text
    etag = r1.headers.get("ETag")
    assert etag, "Expected ETag header on /api/v1/device/policy"

    body = r1.json()
    # The response includes a stable hash for the effective policy.
    assert body.get("effectivePolicyHash") or body.get("effective_policy_hash")

    r2 = user_client.get(
        "/api/v1/device/policy",
        headers={"Authorization": f"Bearer {device_token}", "If-None-Match": etag},
    )
    assert r2.status_code == 200, r2.text
    assert r2.headers.get("ETag") == etag
    assert r2.headers.get("X-Baseliner-Cache") == "hit"
    body2 = r2.json()
    assert body2.get("effectivePolicyHash") or body2.get("effective_policy_hash")
