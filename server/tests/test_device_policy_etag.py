from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.db.models import Device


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


def _enroll_device_and_headers(client, user_client, admin_headers):
    r = client.post("/api/v1/admin/enroll-tokens", headers=admin_headers, json={})
    assert r.status_code == 200, r.text
    enroll_token = r.json()["token"]
    device_token = _enroll_device(user_client, enroll_token)
    return device_token, {"Authorization": f"Bearer {device_token}"}


def test_device_policy_first_request_returns_body_and_etag(client, user_client, admin_headers):
    _device_token, headers = _enroll_device_and_headers(client, user_client, admin_headers)

    r1 = user_client.get("/api/v1/device/policy", headers=headers)
    assert r1.status_code == 200, r1.text

    etag = r1.headers.get("ETag")
    assert etag, "Expected ETag header on /api/v1/device/policy"
    assert r1.headers.get("Cache-Control") == "private, max-age=0, must-revalidate"
    assert r1.headers.get("X-Baseliner-Cache") in {"miss", "hit"}

    body = r1.json()
    # The response includes a stable hash for the effective policy.
    assert body.get("effectivePolicyHash") or body.get("effective_policy_hash")


def test_device_policy_etag_not_modified_returns_304(client, user_client, admin_headers):
    device_token, headers = _enroll_device_and_headers(client, user_client, admin_headers)

    r1 = user_client.get("/api/v1/device/policy", headers=headers)
    assert r1.status_code == 200, r1.text
    etag = r1.headers.get("ETag")
    assert etag, "Expected ETag header on /api/v1/device/policy"

    r2 = user_client.get(
        "/api/v1/device/policy",
        headers={"Authorization": f"Bearer {device_token}", "If-None-Match": etag},
    )
    assert r2.status_code == 304, r2.text
    assert r2.headers.get("ETag") == etag
    assert r2.headers.get("X-Baseliner-Cache") == "hit"
    assert r2.headers.get("Cache-Control") == "private, max-age=0, must-revalidate"
    assert r2.text == ""


def test_device_policy_invalidation_forces_200_even_with_matching_etag(
    client, user_client, admin_headers, db
):
    _device_token, headers = _enroll_device_and_headers(client, user_client, admin_headers)

    r1 = user_client.get("/api/v1/device/policy", headers=headers)
    assert r1.status_code == 200, r1.text
    etag = r1.headers.get("ETag")
    assert etag

    # Simulate server-side invalidation for this device.
    device = (
        db.query(Device)
        .filter(Device.device_key.like("ETAG-TEST-%"))
        .order_by(Device.enrolled_at.desc())
        .first()
    )
    assert device is not None
    device.policy_invalidated_at = datetime.now(timezone.utc)
    db.add(device)
    db.commit()

    r2 = user_client.get(
        "/api/v1/device/policy",
        headers={"Authorization": headers["Authorization"], "If-None-Match": etag},
    )
    assert r2.status_code == 200, r2.text
    assert r2.headers.get("ETag") != etag
    body = r2.json()
    assert "effective_policy_hash" in body
