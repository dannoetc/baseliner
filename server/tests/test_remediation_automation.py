from __future__ import annotations

from datetime import datetime, timezone

from baseliner_server.api.deps import hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    RemediationPlaybook,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    StepStatus,
)
from baseliner_server.services.remediation_automation import process_pending_playbook_runs
from baseliner_server.services.script_library import script_sha256
from fastapi.testclient import TestClient
from sqlalchemy import select


def _create_device(db, token: str = "token") -> Device:
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key="remediation-device",
        hostname="remediation-host",
        os="linux",
        os_version="1.0",
        arch="x64",
        agent_version="1.2.3",
        auth_token_hash=hash_token(token),
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def _post_failed_report(client: TestClient, token: str) -> str:
    payload = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "failed",
        "items": [
            {
                "resource_type": "winget.package",
                "resource_id": "vendor.app",
                "ordinal": 0,
                "compliant_before": False,
                "compliant_after": False,
                "changed": False,
                "status_detect": "ok",
                "status_remediate": "fail",
                "status_validate": "fail",
                "evidence": {},
                "error": {"type": "remediation_failed"},
            }
        ],
        "summary": {},
    }
    resp = client.post(
        "/api/v1/device/reports",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["run_id"]


def test_repeated_failures_enqueue_playbook(client: TestClient, db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    monkeypatch.setattr(settings, "remediation_heuristic_failure_threshold", 3)
    monkeypatch.setattr(settings, "remediation_heuristic_window_hours", 24)
    token = "playbook-token"
    device = _create_device(db, token=token)

    for _ in range(3):
        _post_failed_report(client, token)

    rows = list(
        db.scalars(
            select(RemediationPlaybookRun).where(
                RemediationPlaybookRun.tenant_id == DEFAULT_TENANT_ID,
                RemediationPlaybookRun.device_id == device.id,
                RemediationPlaybookRun.resource_type == "winget.package",
                RemediationPlaybookRun.resource_id == "vendor.app",
            )
        )
    )
    assert len(rows) == 1
    assert rows[0].status in {"queued", "paused", "running"}
    steps = list(
        db.scalars(
            select(RemediationPlaybookStep).where(
                RemediationPlaybookStep.playbook_run_id == rows[0].id
            )
        )
    )
    assert len(steps) == 5


def test_run_detail_includes_remediation_timeline(client: TestClient, db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    token = "timeline-token"
    _create_device(db, token=token)
    run_id = _post_failed_report(client, token)

    # trigger heuristic
    _post_failed_report(client, token)
    _post_failed_report(client, token)

    resp = client.get(
        f"/api/v1/admin/runs/{run_id}", headers={"X-Admin-Key": settings.baseliner_admin_key}
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert "remediation_timeline" in payload
    assert isinstance(payload["remediation_timeline"], list)
    assert "automation_suppressed" in payload
    if payload["remediation_timeline"]:
        first = payload["remediation_timeline"][0]
        assert "terminal_reason" in first
        assert "human_action_required" in first


def test_run_fix_script_enqueues_sha256_and_version_id(db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    token = "fix-script-token"
    device = _create_device(db, token=token)

    script_body = "Write-Output 'fix'"
    script_hash = script_sha256(script_body)
    item = ScriptLibraryItem(
        tenant_id=DEFAULT_TENANT_ID,
        scope=ScriptLibraryScope.local,
        name="Fix script",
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
        content=script_body,
        content_sha256=script_hash,
        status=ScriptVersionStatus.published,
        created_by="test",
    )
    db.add(version)
    db.flush()
    item.latest_published_version_id = version.id
    db.add(item)

    playbook = RemediationPlaybook(
        tenant_id=DEFAULT_TENANT_ID,
        resource_type="winget.package",
        resource_id="vendor.app",
        fix_script_id=item.id,
        fix_params_json={"force": True},
        enabled=True,
        created_by="test",
    )
    db.add(playbook)
    db.flush()

    run = RemediationPlaybookRun(
        tenant_id=DEFAULT_TENANT_ID,
        playbook_id=playbook.id,
        device_id=device.id,
        resource_type="winget.package",
        resource_id="vendor.app",
        trigger_reason="manual_retry",
        status="running",
    )
    db.add(run)
    db.flush()
    db.add(
        RemediationPlaybookStep(
            playbook_run_id=run.id,
            step_ordinal=1,
            step_type="run_fix_script",
            status="pending",
        )
    )
    db.commit()

    processed = process_pending_playbook_runs(db, max_runs=1)
    db.commit()
    assert processed == 1

    cmd = db.scalar(
        select(DeviceCommand)
        .where(
            DeviceCommand.tenant_id == DEFAULT_TENANT_ID,
            DeviceCommand.device_id == device.id,
            DeviceCommand.type == DeviceCommandType.run_library_script,
        )
        .order_by(DeviceCommand.created_at.desc())
        .limit(1)
    )
    assert cmd is not None
    assert cmd.payload["script_id"] == str(item.id)
    assert cmd.payload["script_sha256"] == script_hash
    assert cmd.payload["script_version_id"] == str(version.id)


def test_retry_run_uses_apply_only_evidence(db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    device = _create_device(db, token="apply-only-token")
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={"source": "auto_playbook"},
        status=DeviceCommandStatus.succeeded,
        created_at=now,
        leased_at=now,
        completed_at=now,
    )
    db.add(cmd)
    db.flush()

    run = RemediationPlaybookRun(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        resource_type="winget.package",
        resource_id="vendor.app",
        trigger_reason="heuristic_repeated_failures",
        status="running",
    )
    db.add(run)
    db.flush()
    step = RemediationPlaybookStep(
        playbook_run_id=run.id,
        step_ordinal=1,
        step_type="retry_run",
        status="running",
        command_id=cmd.id,
        started_at=now,
    )
    db.add(step)
    db.flush()

    heartbeat = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.heartbeat,
        started_at=now,
        ended_at=now,
        summary={},
    )
    db.add(heartbeat)
    db.commit()

    processed = process_pending_playbook_runs(db, max_runs=1)
    db.commit()
    assert processed == 1
    db.refresh(step)
    db.refresh(run)
    assert step.status == "running"
    assert run.terminal_reason is None
    assert run.status == "running"

    apply_run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=now,
        ended_at=now,
        summary={},
    )
    db.add(apply_run)
    db.flush()
    db.add(
        # Successful apply result for the tracked resource.
        # No error + compliant_after=True marks resource healthy in this run.
        RunItem(
            run_id=apply_run.id,
            ordinal=0,
            resource_type="winget.package",
            resource_id="vendor.app",
            status_detect=StepStatus.ok,
            status_remediate=StepStatus.ok,
            status_validate=StepStatus.ok,
            compliant_before=False,
            compliant_after=True,
            changed=False,
            evidence={},
            error={},
        )
    )
    db.commit()

    processed = process_pending_playbook_runs(db, max_runs=1)
    db.commit()
    assert processed == 1
    db.refresh(step)
    db.refresh(run)
    assert step.status == "succeeded"
    assert run.terminal_reason == "resource_recovered_after_retry"
    assert run.status == "succeeded"


def test_terminal_reason_forces_consistent_failed_status(db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    device = _create_device(db, token="terminal-consistency-token")
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.run_library_script,
        payload={"source": "auto_playbook"},
        status=DeviceCommandStatus.failed,
        created_at=now,
        leased_at=now,
        completed_at=now,
    )
    db.add(cmd)
    db.flush()

    run = RemediationPlaybookRun(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        resource_type="winget.package",
        resource_id="vendor.app",
        trigger_reason="heuristic_repeated_failures",
        status="running",
    )
    db.add(run)
    db.flush()
    step = RemediationPlaybookStep(
        playbook_run_id=run.id,
        step_ordinal=2,
        step_type="run_fix_script",
        status="running",
        command_id=cmd.id,
        started_at=now,
    )
    db.add(step)
    db.commit()

    processed = process_pending_playbook_runs(db, max_runs=1)
    db.commit()
    assert processed == 1
    db.refresh(run)
    db.refresh(step)
    assert step.status == "failed"
    assert run.terminal_reason == "fix_script_failed"
    assert run.status == "failed"


def test_execute_command_action_agent_update_enqueues_device_command(db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    device = _create_device(db, token="agent-update-action-token")

    playbook = RemediationPlaybook(
        tenant_id=DEFAULT_TENANT_ID,
        resource_type="device.health",
        resource_id="stale-agent",
        enabled=True,
        created_by="test",
        fix_params_json={
            "action_graph_version": 1,
            "actions": [
                {
                    "action_id": "agent-update-1",
                    "action_type": "command",
                    "title": "Upgrade agent",
                    "enabled": True,
                    "command_type": "agent_update",
                    "command_payload": {
                        "version": "1.2.3",
                        "download_url": "https://example.com/agent-1.2.3.ps1",
                        "sha256": "a" * 64,
                        "installer_kind": "powershell_installer",
                        "install_args": ["-Quiet"],
                        "timeout_seconds": 900,
                    },
                }
            ],
            "legacy_fix_params": {},
        },
    )
    db.add(playbook)
    db.flush()

    run = RemediationPlaybookRun(
        tenant_id=DEFAULT_TENANT_ID,
        playbook_id=playbook.id,
        device_id=device.id,
        resource_type="device.health",
        resource_id="stale-agent",
        trigger_reason="manual_retry",
        status="running",
    )
    db.add(run)
    db.flush()
    db.add(
        RemediationPlaybookStep(
            playbook_run_id=run.id,
            step_ordinal=1,
            step_type="execute_action:1",
            status="pending",
        )
    )
    db.commit()

    processed = process_pending_playbook_runs(db, max_runs=1)
    db.commit()
    assert processed == 1

    cmd = db.scalar(
        select(DeviceCommand)
        .where(
            DeviceCommand.tenant_id == DEFAULT_TENANT_ID,
            DeviceCommand.device_id == device.id,
            DeviceCommand.type == DeviceCommandType.agent_update,
        )
        .order_by(DeviceCommand.created_at.desc())
        .limit(1)
    )
    assert cmd is not None
    assert cmd.payload["version"] == "1.2.3"
    assert cmd.payload["sha256"] == "a" * 64
    assert cmd.payload["source"] == "auto_playbook"
