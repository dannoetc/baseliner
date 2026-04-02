from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from baseliner_server.api.deps import hash_admin_key, hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    DeviceAuthToken,
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    Tenant,
)
from baseliner_server.services.device_command_worker import (
    process_stale_leased_commands_batch_with_session_factory,
)
from baseliner_server.services.script_library import script_sha256
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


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


def test_list_device_commands(client: TestClient, db, admin_headers):
    device = _create_device(db, token="tok")
    other_device = _create_device(db, token="tok2")

    older = _utcnow() - timedelta(minutes=5)
    newer = _utcnow()

    cmd1 = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        status=DeviceCommandStatus.pending,
        created_at=older,
    )
    cmd2 = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={},
        status=DeviceCommandStatus.failed,
        created_at=newer,
    )
    cmd_other = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=other_device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        status=DeviceCommandStatus.pending,
        created_at=newer,
    )
    db.add_all([cmd1, cmd2, cmd_other])
    db.commit()

    resp = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total"] == 2
    assert [item["id"] for item in data["items"]] == [str(cmd2.id), str(cmd1.id)]

    resp_failed = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands?status=failed",
        headers=admin_headers,
    )
    assert resp_failed.status_code == 200, resp_failed.text
    items = resp_failed.json().get("items") or []
    assert len(items) == 1 and items[0]["id"] == str(cmd2.id)


def test_list_device_commands_coerces_legacy_non_object_payload(
    client: TestClient, db, admin_headers
):
    device = _create_device(db, token="tok-legacy-list")
    cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload="legacy-payload",
        status=DeviceCommandStatus.failed,
        created_at=_utcnow(),
    )
    db.add(cmd)
    db.commit()

    resp = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    item = (resp.json().get("items") or [])[0]
    assert item["id"] == str(cmd.id)
    assert item["payload"] == {}


def test_get_device_command_detail_coerces_legacy_non_object_payload(
    client: TestClient, db, admin_headers
):
    device = _create_device(db, token="tok-legacy-detail")
    cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload=["legacy", "payload"],
        status=DeviceCommandStatus.succeeded,
        created_at=_utcnow(),
    )
    db.add(cmd)
    db.commit()

    resp = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-commands/{cmd.id}",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == str(cmd.id)
    assert body["payload"] == {}


def test_admin_command_views_redact_rotate_token_payload(client: TestClient, db, admin_headers):
    device = _create_device(db, token="tok-redact")
    cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.rotate_token,
        payload={
            "new_token": "super-secret-token",
            "new_token_id": str(uuid.uuid4()),
            "old_token_id": str(uuid.uuid4()),
        },
        status=DeviceCommandStatus.pending,
        created_at=_utcnow(),
    )
    db.add(cmd)
    db.commit()

    listing = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=admin_headers,
    )
    assert listing.status_code == 200, listing.text
    listed_payload = (listing.json().get("items") or [])[0]["payload"]
    assert listed_payload["new_token"] == "[redacted]"

    detail = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-commands/{cmd.id}",
        headers=admin_headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["payload"]["new_token"] == "[redacted]"


def test_cancel_device_command_pending_and_leased(client: TestClient, db, admin_headers):
    device = _create_device(db, token="tok")

    pending_cmd = DeviceCommand(
        tenant_id=device.tenant_id,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        status=DeviceCommandStatus.pending,
        created_at=_utcnow(),
    )
    leased_cmd = DeviceCommand(
        tenant_id=device.tenant_id,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        status=DeviceCommandStatus.leased,
        leased_at=_utcnow(),
        lease_expires_at=_utcnow() + timedelta(minutes=10),
        created_at=_utcnow(),
    )
    db.add_all([pending_cmd, leased_cmd])
    db.commit()

    resp_pending = client.post(
        f"/api/v1/admin/tenants/{device.tenant_id}/device-commands/{pending_cmd.id}/cancel",
        headers=admin_headers,
        json={},
    )
    assert resp_pending.status_code == 200, resp_pending.text
    assert resp_pending.json()["status"] == DeviceCommandStatus.canceled.value

    resp_leased = client.post(
        f"/api/v1/admin/tenants/{device.tenant_id}/device-commands/{leased_cmd.id}/cancel",
        headers=admin_headers,
        json={},
    )
    assert resp_leased.status_code == 200, resp_leased.text
    assert resp_leased.json()["status"] == DeviceCommandStatus.canceled.value

    # idempotent second cancel
    resp_again = client.post(
        f"/api/v1/admin/tenants/{device.tenant_id}/device-commands/{leased_cmd.id}/cancel",
        headers=admin_headers,
        json={},
    )
    assert resp_again.status_code == 200


def test_retry_failed_device_command(client: TestClient, db, admin_headers):
    device = _create_device(db, token="tok")
    created_at = _utcnow() - timedelta(minutes=1)
    expires_at = created_at + timedelta(minutes=5)

    failed_cmd = DeviceCommand(
        tenant_id=device.tenant_id,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={"op": "collect_diagnostics"},
        status=DeviceCommandStatus.failed,
        created_at=created_at,
        expires_at=expires_at,
    )
    db.add(failed_cmd)
    db.commit()

    resp = client.post(
        f"/api/v1/admin/tenants/{device.tenant_id}/device-commands/{failed_cmd.id}/retry",
        headers=admin_headers,
        json={},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == DeviceCommandStatus.pending.value
    assert data["type"] == "one_off"
    assert data["device_id"] == str(device.id)
    assert data.get("expires_at") is not None

    # original remains unchanged
    db.expire_all()
    original = db.get(DeviceCommand, failed_cmd.id)
    assert original.status == DeviceCommandStatus.failed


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


def test_next_command_prefers_priority_then_created_at(client: TestClient, db):
    token = "cmd-priority-token"
    device = _create_device(db, token=token)
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}

    first = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={"type": "trigger_run", "payload": {"reason": "first"}, "priority": 200},
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={"type": "trigger_run", "payload": {"reason": "second"}, "priority": 10},
    )
    assert second.status_code == 200, second.text

    nxt = client.get(
        "/api/v1/device/commands/next",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert nxt.status_code == 200, nxt.text
    assert nxt.json()["id"] == second.json()["id"]
    assert nxt.json()["priority"] == 10


def test_queue_telemetry_reports_depth_and_lease_latency(client: TestClient, db, admin_headers):
    token = "cmd-telemetry-token"
    device = _create_device(db, token=token)
    now = _utcnow()
    pending = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        priority=80,
        status=DeviceCommandStatus.pending,
        created_at=now - timedelta(seconds=60),
    )
    leased = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        priority=40,
        status=DeviceCommandStatus.leased,
        created_at=now - timedelta(seconds=40),
        leased_at=now - timedelta(seconds=20),
        lease_expires_at=now + timedelta(minutes=5),
        leased_by_device_id=device.id,
    )
    db.add_all([pending, leased])
    db.commit()

    resp = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/queue/device-commands/telemetry",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["pending_count"] >= 1
    assert body["leased_count"] >= 1
    assert body["oldest_pending_age_seconds"] >= 50
    assert body["average_lease_latency_seconds"] >= 19.0


def test_enqueue_run_library_script_populates_hash_and_version(client: TestClient, db):
    token = "cmd-token-script"
    device = _create_device(db, token=token)

    body = "Write-Output 'hello'"
    body_sha = script_sha256(body)
    item = ScriptLibraryItem(
        tenant_id=device.tenant_id,
        scope=ScriptLibraryScope.local,
        name="Test Script",
        body="Write-Output 'fallback'",
        sha256=script_sha256("Write-Output 'fallback'"),
        language="powershell",
        active=True,
        created_by_actor_type="admin_key",
        created_by_actor_id="test",
    )
    db.add(item)
    db.flush()

    version = ScriptLibraryVersion(
        script_item_id=item.id,
        content=body,
        content_sha256=body_sha,
        status=ScriptVersionStatus.published,
        created_by="test",
    )
    db.add(version)
    db.flush()
    item.latest_published_version_id = version.id
    db.add(item)
    db.commit()

    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    resp = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={
            "type": "run_library_script",
            "payload": {"script_id": str(item.id), "params": {"x": 1}},
        },
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()["payload"]
    assert payload["script_id"] == str(item.id)
    assert payload["script_sha256"] == body_sha
    assert payload["script_version_id"] == str(version.id)


def test_enqueue_agent_update_validates_payload(client: TestClient, db):
    token = "cmd-token-update"
    device = _create_device(db, token=token)
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}

    bad = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={
            "type": "agent_update",
            "payload": {
                "version": "1.2.3",
                "download_url": "http://example.com/agent.ps1",
                "sha256": "deadbeef",
            },
        },
    )
    assert bad.status_code == 400, bad.text
    assert "download_url must be https" in bad.text or "sha256" in bad.text

    good = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={
            "type": "agent_update",
            "payload": {
                "version": "1.2.3",
                "download_url": "https://example.com/agent.ps1",
                "sha256": "a" * 64,
                "installer_kind": "powershell_installer",
                "install_args": ["-Quiet"],
                "timeout_seconds": 1200,
            },
        },
    )
    assert good.status_code == 200, good.text
    payload = good.json()["payload"]
    assert payload["version"] == "1.2.3"
    assert payload["installer_kind"] == "powershell_installer"
    assert payload["timeout_seconds"] == 1200


def test_enqueue_force_full_sweep_accepts_optional_metadata(client: TestClient, db):
    token = "cmd-token-force-sweep"
    device = _create_device(db, token=token)
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}

    resp = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=headers,
        json={
            "type": "force_full_sweep",
            "payload": {
                "source": "device_detail.manual",
                "reason": "Operator requested deep validation sweep.",
            },
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["type"] == "force_full_sweep"
    assert body["payload"]["source"] == "device_detail.manual"
    assert body["payload"]["reason"] == "Operator requested deep validation sweep."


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


def test_command_progress_endpoint_and_event_feed(client: TestClient, db, admin_headers):
    token = "progress-token"
    device = _create_device(db, token=token)
    create = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/devices/{device.id}/commands",
        headers=admin_headers,
        json={"type": "trigger_run", "payload": {"source": "test"}},
    )
    assert create.status_code == 200, create.text
    cmd_id = create.json()["id"]

    lease = client.post(
        f"/api/v1/device/commands/{cmd_id}/lease",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert lease.status_code == 200, lease.text

    progress = client.post(
        f"/api/v1/device/commands/{cmd_id}/progress",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "phase": "execute",
            "level": "info",
            "message": "Running trigger_run command",
            "data": {"step": "run_once"},
        },
    )
    assert progress.status_code == 200, progress.text
    progress_body = progress.json()
    assert progress_body["phase"] == "execute"
    assert progress_body["message"] == "Running trigger_run command"

    events = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-commands/{cmd_id}/events",
        headers=admin_headers,
    )
    assert events.status_code == 200, events.text
    items = events.json()["items"]
    assert len(items) >= 3
    assert [item["phase"] for item in items[:3]] == ["enqueue", "lease", "execute"]
    assert items[1]["message"] == "Command leased by endpoint."
    assert items[2]["message"] == "Running trigger_run command"

    detail = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-commands/{cmd_id}",
        headers=admin_headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["last_progress_message"] == "Running trigger_run command"
    assert detail.json()["progress_state"] in {"executing", "stalled", "pending"}


def test_device_command_worker_expires_stale_leased_commands(db):
    token = "worker-token"
    device = _create_device(db, token=token)
    cmd = DeviceCommand(
        tenant_id=device.tenant_id,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={},
        status=DeviceCommandStatus.leased,
        created_at=_utcnow() - timedelta(minutes=20),
        leased_at=_utcnow() - timedelta(minutes=19),
        lease_expires_at=_utcnow() - timedelta(minutes=5),
        leased_by_device_id=device.id,
    )
    db.add(cmd)
    db.commit()

    test_session_factory = sessionmaker(
        bind=db.get_bind(),
        autoflush=False,
        autocommit=False,
        future=True,
    )
    processed = process_stale_leased_commands_batch_with_session_factory(
        test_session_factory, batch_size=10
    )
    assert processed >= 1

    db.expire_all()
    row = db.get(DeviceCommand, cmd.id)
    assert row is not None
    assert row.status == DeviceCommandStatus.expired
    assert row.error and "Lease expired before completion acknowledgment" in row.error


def test_device_command_worker_revokes_new_token_for_expired_rotate_token_commands(db):
    token = "worker-rotate-token"
    device = _create_device(db, token=token)
    new_tok = DeviceAuthToken(
        tenant_id=device.tenant_id,
        device_id=device.id,
        token_hash=hash_token("new-rotate-token"),
        created_at=_utcnow() - timedelta(minutes=10),
    )
    db.add(new_tok)
    db.flush()

    pending_cmd = DeviceCommand(
        tenant_id=device.tenant_id,
        device_id=device.id,
        type=DeviceCommandType.rotate_token,
        payload={
            "new_token": "new-rotate-token",
            "new_token_id": str(new_tok.id),
            "old_token_id": None,
        },
        status=DeviceCommandStatus.pending,
        created_at=_utcnow() - timedelta(hours=2),
        expires_at=_utcnow() - timedelta(minutes=5),
    )
    db.add(pending_cmd)
    db.commit()

    test_session_factory = sessionmaker(
        bind=db.get_bind(),
        autoflush=False,
        autocommit=False,
        future=True,
    )
    processed = process_stale_leased_commands_batch_with_session_factory(
        test_session_factory, batch_size=10
    )
    assert processed >= 1

    db.expire_all()
    row = db.get(DeviceCommand, pending_cmd.id)
    assert row is not None
    assert row.status == DeviceCommandStatus.expired
    assert isinstance(row.payload, dict)
    assert row.payload["new_token"] == "[redacted]"
    assert row.error and "expired before the device leased it" in row.error

    refreshed_tok = db.get(DeviceAuthToken, new_tok.id)
    assert refreshed_tok is not None
    assert refreshed_tok.revoked_at is not None
