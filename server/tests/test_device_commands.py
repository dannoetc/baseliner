from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.api.deps import hash_admin_key, hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    Device,
    DeviceCommand,
    Tenant,
)
from fastapi.testclient import TestClient
from sqlalchemy import select


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(db, *, token: str, tenant_id: uuid.UUID = DEFAULT_TENANT_ID) -> Device:
    row = Device(
        tenant_id=tenant_id,
        device_key=f"device-{uuid.uuid4().hex[:8]}",
        hostname="host",
        os="linux",
        os_version="1.0",
        arch="x64",
        agent_version="1.0.0",
        auth_token_hash=hash_token(token),
        tags={},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_enqueue_fetch_lease_complete_happy_path(client: TestClient, db):
    token = "cmd-token"
    device = _create_device(db, token=token)

    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    resp = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={"type": "trigger_run", "payload": {"reason": "test"}, "ttl_seconds": 3600},
    )
    assert resp.status_code == 200, resp.text
    cmd_id = resp.json()["id"]

    nxt = client.get(
        "/api/v1/device/commands/next",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert nxt.status_code == 200, nxt.text
    assert nxt.json()["id"] == cmd_id

    lease = client.post(
        f"/api/v1/device/commands/{cmd_id}/lease",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert lease.status_code == 200, lease.text
    assert lease.json()["status"] == "leased"

    # Second lease while unexpired should fail.
    lease2 = client.post(
        f"/api/v1/device/commands/{cmd_id}/lease",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert lease2.status_code == 409, lease2.text

    complete = client.post(
        f"/api/v1/device/commands/{cmd_id}/complete",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "succeeded", "output": "ok"},
    )
    assert complete.status_code == 200, complete.text
    assert complete.json()["status"] == "succeeded"

    none = client.get(
        "/api/v1/device/commands/next",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert none.status_code == 204, none.text


def test_command_output_truncated(client: TestClient, db):
    token = "big-output"
    device = _create_device(db, token=token)

    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    resp = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={"type": "one_off", "payload": {}},
    )
    assert resp.status_code == 200, resp.text
    cmd_id = uuid.UUID(resp.json()["id"])

    lease = client.post(
        f"/api/v1/device/commands/{cmd_id}/lease",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert lease.status_code == 200, lease.text

    big = "x" * (70 * 1024)
    complete = client.post(
        f"/api/v1/device/commands/{cmd_id}/complete",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "failed", "output": big, "error": big},
    )
    assert complete.status_code == 200, complete.text

    db.expire_all()
    row = db.get(DeviceCommand, cmd_id)
    assert row is not None
    assert row.output is not None and len(row.output.encode("utf-8")) == 64 * 1024
    assert row.error is not None and len(row.error.encode("utf-8")) == 64 * 1024


def test_tenant_scoping_and_expiry(client: TestClient, db):
    # Tenant B
    tenant_b = Tenant(id=uuid.uuid4(), name="tenant-b", created_at=_utcnow(), is_active=True)
    db.add(tenant_b)
    db.add(
        AdminKey(
            tenant_id=tenant_b.id,
            key_hash=hash_admin_key("tenant-b-admin"),
            scope=AdminScope.tenant_admin,
            note="tenant-b",
        )
    )
    db.commit()

    token_a = "tenant-a"
    token_b = "tenant-b"
    _create_device(db, token=token_a, tenant_id=DEFAULT_TENANT_ID)
    device_b = _create_device(db, token=token_b, tenant_id=tenant_b.id)

    headers_b = {"X-Admin-Key": "tenant-b-admin", "X-Tenant-ID": str(tenant_b.id)}
    resp_b = client.post(
        f"/api/v1/admin/tenants/{tenant_b.id}/devices/{device_b.id}/commands",
        headers=headers_b,
        json={"type": "trigger_run", "payload": {}, "ttl_seconds": 1},
    )
    assert resp_b.status_code == 200, resp_b.text
    cmd_b_id = resp_b.json()["id"]

    # Device A cannot lease/complete Device B command.
    lease_cross = client.post(
        f"/api/v1/device/commands/{cmd_b_id}/lease",
        headers={"Authorization": f"Bearer {token_a}"},
        json={},
    )
    assert lease_cross.status_code == 404, lease_cross.text

    # Expire the command explicitly.
    cmd_row = db.scalar(select(DeviceCommand).where(DeviceCommand.id == uuid.UUID(cmd_b_id)))
    assert cmd_row is not None
    cmd_row.expires_at = _utcnow().replace(year=2000)
    db.add(cmd_row)
    db.commit()

    nxt_b = client.get(
        "/api/v1/device/commands/next",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert nxt_b.status_code == 204, nxt_b.text
