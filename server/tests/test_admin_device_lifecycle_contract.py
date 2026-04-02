import uuid
from datetime import datetime, timezone

from baseliner_server.api.deps import hash_admin_key
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    AuditLog,
    Device,
    DeviceCommand,
    DeviceStatus,
    Tenant,
)
from fastapi.testclient import TestClient
from sqlalchemy import select


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _make_tenant(db, *, name: str, admin_key: str) -> Tenant:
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


def _device_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Admin-Key": "", "X-Tenant-ID": ""}


def _enroll_device(client: TestClient, *, headers: dict[str, str], device_key: str) -> dict:
    enroll = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert enroll.status_code == 200, enroll.text
    tok = enroll.json()["token"]

    payload = {
        "enroll_token": tok,
        "device_key": device_key,
        "hostname": device_key,
        "os": "windows",
        "arch": "x64",
        "agent_version": "1.0.0",
        "tags": {},
    }
    dev = client.post("/api/v1/enroll", json=payload, headers=headers)
    assert dev.status_code == 200, dev.text
    return dev.json()


def test_tenant_admin_deactivate_blocks_device(client: TestClient, db) -> None:
    tenant = _make_tenant(db, name="tenant-deact", admin_key="tenant-deact-key")
    headers = {"X-Admin-Key": "tenant-deact-key", "X-Tenant-ID": str(tenant.id)}

    device = _enroll_device(client, headers=headers, device_key="DEACT100")
    device_headers = _device_headers(device["device_token"])

    ok = client.get("/api/v1/device/policy", headers=device_headers)
    assert ok.status_code == 200, ok.text

    resp = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/deactivate",
        headers=headers,
        json={"reason": "offboard"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body.get("status") or "").lower() == DeviceStatus.deactivated.value
    assert body.get("revoked_tokens") is True

    blocked = client.get("/api/v1/device/policy", headers=device_headers)
    assert blocked.status_code == 403, blocked.text
    assert "deactivated" in blocked.text.lower()

    db.expire_all()
    d_row = db.scalar(select(Device).where(Device.id == uuid.UUID(device["device_id"])))
    assert d_row is not None
    assert d_row.status == DeviceStatus.deactivated

    audit = db.scalar(select(AuditLog).where(AuditLog.action == "device.deactivate"))
    assert audit is not None
    assert audit.tenant_id == tenant.id
    assert audit.target_id == device["device_id"]


def test_rotate_token_blocks_old_allows_new(client: TestClient, db) -> None:
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    device = _enroll_device(client, headers=headers, device_key="ROTATION1")
    old_token = device["device_token"]
    device_headers = _device_headers(old_token)

    rotate = client.post(f"/api/v1/admin/devices/{device['device_id']}/rotate-token")
    assert rotate.status_code == 200, rotate.text
    rotated_body = rotate.json()
    assert rotated_body.get("token")
    new_token = rotated_body["token"]

    blocked = client.get("/api/v1/device/policy", headers=device_headers)
    assert blocked.status_code == 403, blocked.text

    new_ok = client.get("/api/v1/device/policy", headers=_device_headers(new_token))
    assert new_ok.status_code == 200, new_ok.text

    audit = db.scalar(select(AuditLog).where(AuditLog.action == "device.rotate_token"))
    assert audit is not None
    assert audit.target_id == device["device_id"]


def test_rotate_token_twice_revokes_previous_tokens(client: TestClient, db) -> None:
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    device = _enroll_device(client, headers=headers, device_key="ROTATION2")

    token_one = device["device_token"]
    rotate_one = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/rotate-token", headers=headers
    )
    assert rotate_one.status_code == 200, rotate_one.text
    token_two = rotate_one.json()["token"]

    # First token should now be blocked; second should work.
    blocked_one = client.get("/api/v1/device/policy", headers=_device_headers(token_one))
    assert blocked_one.status_code == 403
    ok_two = client.get("/api/v1/device/policy", headers=_device_headers(token_two))
    assert ok_two.status_code == 200

    rotate_two = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/rotate-token", headers=headers
    )
    assert rotate_two.status_code == 200, rotate_two.text
    token_three = rotate_two.json()["token"]

    # Second token now revoked, third works.
    blocked_two = client.get("/api/v1/device/policy", headers=_device_headers(token_two))
    assert blocked_two.status_code == 403
    ok_three = client.get("/api/v1/device/policy", headers=_device_headers(token_three))
    assert ok_three.status_code == 200

    assert token_one != token_two != token_three


def test_schedule_rotate_token_returns_secret_once_and_redacts_command_views(
    client: TestClient, db
) -> None:
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    device = _enroll_device(client, headers=headers, device_key="ROTATION3")

    scheduled = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/schedule-token-rotation",
        headers=headers,
    )
    assert scheduled.status_code == 200, scheduled.text
    scheduled_body = scheduled.json()
    command_id = scheduled_body["command_id"]
    minted_token = scheduled_body["token"]
    assert minted_token

    # Old token stays valid until the agent completes the rotation command.
    old_ok = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert old_ok.status_code == 200, old_ok.text

    detail = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-commands/{command_id}",
        headers=headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["payload"]["new_token"] == "[redacted]"

    listing = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device['device_id']}/commands",
        headers=headers,
    )
    assert listing.status_code == 200, listing.text
    matching = next(item for item in listing.json()["items"] if item["id"] == command_id)
    assert matching["payload"]["new_token"] == "[redacted]"
    assert matching["payload"]["new_token"] != minted_token

    db.expire_all()
    row = db.get(DeviceCommand, uuid.UUID(command_id))
    assert row is not None
    assert row.payload["new_token"] == minted_token


def test_tenant_admin_cannot_target_other_tenant_device(client: TestClient, db) -> None:
    tenant_one = _make_tenant(db, name="tenant-one", admin_key="tenant-one-key")
    tenant_two = _make_tenant(db, name="tenant-two", admin_key="tenant-two-key")

    headers_two = {"X-Admin-Key": "tenant-two-key", "X-Tenant-ID": str(tenant_two.id)}
    device = _enroll_device(client, headers=headers_two, device_key="ISOLATE1")

    headers_one = {"X-Admin-Key": "tenant-one-key", "X-Tenant-ID": str(tenant_one.id)}
    resp = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/deactivate", headers=headers_one
    )
    assert resp.status_code in (403, 404)

    rotate = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/rotate-token", headers=headers_one
    )
    assert rotate.status_code in (403, 404)


def test_reactivate_keeps_token_revocation_until_rotated(client: TestClient, db) -> None:
    tenant = _make_tenant(db, name="tenant-react", admin_key="tenant-react-key")
    headers = {"X-Admin-Key": "tenant-react-key", "X-Tenant-ID": str(tenant.id)}
    device = _enroll_device(client, headers=headers, device_key="REACTDEV1")
    device_headers = _device_headers(device["device_token"])

    deactivate = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/deactivate", headers=headers
    )
    assert deactivate.status_code == 200, deactivate.text

    reactivate = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/reactivate", headers=headers
    )
    assert reactivate.status_code == 200, reactivate.text
    body = reactivate.json()
    assert (body.get("status") or "").lower() == DeviceStatus.active.value

    blocked = client.get("/api/v1/device/policy", headers=device_headers)
    assert blocked.status_code == 403

    rotate = client.post(
        f"/api/v1/admin/devices/{device['device_id']}/rotate-token", headers=headers
    )
    assert rotate.status_code == 200, rotate.text
    new_token = rotate.json()["token"]

    new_ok = client.get("/api/v1/device/policy", headers=_device_headers(new_token))
    assert new_ok.status_code == 200, new_ok.text

    audits = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.target_id == device["device_id"],
                AuditLog.action.in_(
                    ["device.deactivate", "device.reactivate", "device.rotate_token"]
                ),
            )
        ).all()
    )
    assert {a.action for a in audits} == {
        "device.deactivate",
        "device.reactivate",
        "device.rotate_token",
    }
    assert all(a.tenant_id == tenant.id for a in audits)
