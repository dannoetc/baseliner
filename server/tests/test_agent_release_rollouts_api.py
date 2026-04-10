from __future__ import annotations

import uuid

from baseliner_server.api.deps import hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AgentRelease,
    Device,
    DeviceCommand,
    DeviceCommandEvent,
    DeviceCommandType,
)
from baseliner_server.services.agent_rollouts import process_agent_rollout_batch
from sqlalchemy import select


def _create_device(db, *, token: str) -> Device:
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=f"device-{uuid.uuid4().hex[:8]}",
        hostname="host",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="1.0.0",
        auth_token_hash=hash_token(token),
        tags={},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_create_release_and_rollout(client, db, admin_headers):
    device = _create_device(db, token="tok-rollout")

    release_resp = client.post(
        "/api/v1/admin/agent-releases",
        headers=admin_headers,
        json={
            "version": "1.2.3",
            "channel": "stable",
            "artifact_storage_key": "https://feed.example.com/agent/releases/1.2.3/Update-BaselinerAgent.ps1",
            "sha256": "a" * 64,
            "installer_kind": "powershell_installer",
            "metadata": {
                "notes": "test",
                "server_url": "https://api.example.com",
            },
        },
    )
    assert release_resp.status_code == 200, release_resp.text
    release_id = release_resp.json()["release"]["id"]

    rollout_resp = client.post(
        "/api/v1/admin/agent-rollouts",
        headers=admin_headers,
        json={
            "release_id": release_id,
            "device_ids": [str(device.id)],
            "max_parallel": 5,
            "max_attempts": 2,
        },
    )
    assert rollout_resp.status_code == 200, rollout_resp.text
    rollout = rollout_resp.json()["rollout"]
    assert rollout["status"] == "pending"

    detail_resp = client.get(
        f"/api/v1/admin/agent-rollouts/{rollout['id']}",
        headers=admin_headers,
    )
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["rollout"]["id"] == rollout["id"]
    assert len(detail["targets"]) == 1


def test_pause_resume_cancel_rollout(client, db, admin_headers):
    device = _create_device(db, token="tok-rollout-2")

    release_resp = client.post(
        "/api/v1/admin/agent-releases",
        headers=admin_headers,
        json={
            "version": "1.2.4",
            "channel": "stable",
            "artifact_storage_key": "https://feed.example.com/agent/releases/1.2.4/Update-BaselinerAgent.ps1",
            "sha256": "b" * 64,
            "installer_kind": "powershell_installer",
            "metadata": {
                "server_url": "https://api.example.com",
            },
        },
    )
    assert release_resp.status_code == 200, release_resp.text
    release_id = release_resp.json()["release"]["id"]

    rollout_resp = client.post(
        "/api/v1/admin/agent-rollouts",
        headers=admin_headers,
        json={"release_id": release_id, "device_ids": [str(device.id)]},
    )
    assert rollout_resp.status_code == 200, rollout_resp.text
    rollout_id = rollout_resp.json()["rollout"]["id"]

    pause = client.post(
        f"/api/v1/admin/agent-rollouts/{rollout_id}/pause",
        headers=admin_headers,
    )
    assert pause.status_code == 200, pause.text
    assert pause.json()["rollout"]["status"] == "paused"

    resume = client.post(
        f"/api/v1/admin/agent-rollouts/{rollout_id}/resume",
        headers=admin_headers,
    )
    assert resume.status_code == 200, resume.text
    assert resume.json()["rollout"]["status"] in {"running", "pending"}

    cancel = client.post(
        f"/api/v1/admin/agent-rollouts/{rollout_id}/cancel",
        headers=admin_headers,
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["rollout"]["status"] == "canceled"


def test_rollout_batch_creates_agent_update_command_history(client, db, admin_headers):
    device = _create_device(db, token="tok-rollout-history")

    release_resp = client.post(
        "/api/v1/admin/agent-releases",
        headers=admin_headers,
        json={
            "version": "1.2.5",
            "channel": "stable",
            "artifact_storage_key": "https://feed.example.com/agent/releases/1.2.5/Update-BaselinerAgent.ps1",
            "sha256": "c" * 64,
            "installer_kind": "powershell_installer",
            "metadata": {
                "server_url": "https://api.example.com",
                "versioned_payload_base_url": "https://example.com/releases/1.2.5",
                "versioned_manifest_url": "https://example.com/releases/1.2.5/manifest.txt",
                "versioned_hash_manifest_url": "https://example.com/releases/1.2.5/manifest.sha256",
            },
        },
    )
    assert release_resp.status_code == 200, release_resp.text
    release_id = release_resp.json()["release"]["id"]

    rollout_resp = client.post(
        "/api/v1/admin/agent-rollouts",
        headers=admin_headers,
        json={"release_id": release_id, "device_ids": [str(device.id)], "max_parallel": 1},
    )
    assert rollout_resp.status_code == 200, rollout_resp.text
    rollout_id = rollout_resp.json()["rollout"]["id"]

    assert process_agent_rollout_batch(db, max_rollouts=5) == 1

    command = db.execute(
        select(DeviceCommand).where(
            DeviceCommand.device_id == device.id,
            DeviceCommand.type == DeviceCommandType.agent_update,
        )
    ).scalar_one()
    assert command.payload["source"] == "agent_rollout"
    assert command.payload["rollout_id"] == rollout_id
    assert command.payload["release_id"] == release_id
    assert command.payload["server_url"] == "https://api.example.com"
    assert command.payload["payload_base_url"] == "https://example.com/releases/1.2.5"
    assert command.payload["manifest_url"] == "https://example.com/releases/1.2.5/manifest.txt"
    assert command.payload["install_args"] == [
        "-ServerUrl",
        "https://api.example.com",
        "-SkipEnroll",
        "-PayloadBaseUrl",
        "https://example.com/releases/1.2.5",
        "-ManifestUrl",
        "https://example.com/releases/1.2.5/manifest.txt",
        "-HashManifestUrl",
        "https://example.com/releases/1.2.5/manifest.sha256",
    ]

    events = (
        db.execute(
            select(DeviceCommandEvent)
            .where(DeviceCommandEvent.command_id == command.id)
            .order_by(DeviceCommandEvent.sequence.asc())
        )
        .scalars()
        .all()
    )
    assert len(events) == 1
    assert events[0].phase == "enqueue"
    assert events[0].data["source"] == "agent_rollout"
    assert events[0].data["rollout_id"] == rollout_id
    assert events[0].data["release_id"] == release_id


def test_create_active_release_deactivates_prior_active_same_channel(client, db, admin_headers):
    first = client.post(
        "/api/v1/admin/agent-releases",
        headers=admin_headers,
        json={
            "version": "1.2.6",
            "channel": "stable",
            "artifact_storage_key": "https://feed.example.com/agent/releases/1.2.6/Update-BaselinerAgent.ps1",
            "sha256": "d" * 64,
            "installer_kind": "powershell_installer",
            "metadata": {
                "server_url": "https://api.example.com",
            },
            "active": True,
        },
    )
    assert first.status_code == 200, first.text

    second = client.post(
        "/api/v1/admin/agent-releases",
        headers=admin_headers,
        json={
            "version": "1.2.7",
            "channel": "stable",
            "artifact_storage_key": "https://feed.example.com/agent/releases/1.2.7/Update-BaselinerAgent.ps1",
            "sha256": "e" * 64,
            "installer_kind": "powershell_installer",
            "metadata": {
                "server_url": "https://api.example.com",
            },
            "active": True,
        },
    )
    assert second.status_code == 200, second.text

    rows = db.scalars(select(AgentRelease).order_by(AgentRelease.created_at.asc())).all()
    assert [row.version for row in rows] == ["1.2.6", "1.2.7"]
    assert rows[0].active is False
    assert rows[1].active is True
    assert (
        rows[1].metadata_json["payload_base_url"] == "https://feed.example.com/agent/releases/1.2.7"
    )


def test_rollout_rejects_powershell_release_without_server_url(
    client, db, admin_headers, monkeypatch
):
    device = _create_device(db, token="tok-rollout-reject")
    monkeypatch.setattr(settings, "public_base_url", None)

    release_resp = client.post(
        "/api/v1/admin/agent-releases",
        headers=admin_headers,
        json={
            "version": "1.2.8",
            "channel": "stable",
            "artifact_storage_key": "https://feed.example.com/agent/releases/1.2.8/Update-BaselinerAgent.ps1",
            "sha256": "f" * 64,
            "installer_kind": "powershell_installer",
        },
    )
    assert release_resp.status_code == 200, release_resp.text
    release_id = release_resp.json()["release"]["id"]

    rollout_resp = client.post(
        "/api/v1/admin/agent-rollouts",
        headers=admin_headers,
        json={"release_id": release_id, "device_ids": [str(device.id)]},
    )
    assert rollout_resp.status_code == 409, rollout_resp.text
    assert "server_url" in rollout_resp.json()["detail"]
