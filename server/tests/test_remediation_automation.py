from __future__ import annotations

from datetime import datetime, timedelta, timezone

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
    Tenant,
)
from baseliner_server.services.remediation_automation import (
    _claim_active_playbook_run,
    _select_active_playbook_run_candidate,
    process_pending_playbook_runs,
)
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


def _create_tenant(db, *, name: str) -> Tenant:
    tenant = Tenant(
        name=name,
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(tenant)
    db.flush()
    return tenant


def _create_device_for_tenant(db, *, tenant_id, device_key: str) -> Device:
    device = Device(
        tenant_id=tenant_id,
        device_key=device_key,
        hostname=device_key,
        os="linux",
        os_version="1.0",
        arch="x64",
        agent_version="1.2.3",
        auth_token_hash=hash_token(f"{device_key}-token"),
    )
    db.add(device)
    db.flush()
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


def test_retry_run_accepts_apply_that_started_before_step_but_finished_after(db, monkeypatch):
    monkeypatch.setattr(settings, "remediation_worker_enabled", False)
    device = _create_device(db, token="inflight-apply-token")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    step_started = now
    apply_started = now - timedelta(minutes=1)
    apply_ended = now + timedelta(minutes=1)

    cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.trigger_run,
        payload={"source": "auto_playbook"},
        status=DeviceCommandStatus.succeeded,
        created_at=step_started,
        leased_at=step_started,
        completed_at=step_started,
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
        started_at=step_started,
    )
    db.add(step)
    db.flush()

    apply_run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=apply_started,
        ended_at=apply_ended,
        summary={},
    )
    db.add(apply_run)
    db.flush()
    db.add(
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
    assert step.run_id == apply_run.id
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


def test_process_pending_playbook_runs_round_robins_tenants_within_batch(db, monkeypatch):
    tenant_a = _create_tenant(db, name="remediation-batch-a")
    tenant_b = _create_tenant(db, name="remediation-batch-b")
    device_a = _create_device_for_tenant(db, tenant_id=tenant_a.id, device_key="rem-batch-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-batch-b")
    base = datetime.now(timezone.utc)

    run_a1 = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a1",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base,
    )
    run_a2 = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a2",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=1),
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=2),
    )
    db.add_all([run_a1, run_a2, run_b])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run_a1.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_a2.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_b.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
        ]
    )
    db.commit()

    processed_tenant_ids: list = []

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    def _process_step(db_session, *, playbook_run, step):
        processed_tenant_ids.append(playbook_run.tenant_id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )

    processed = process_pending_playbook_runs(db, max_runs=2)

    assert processed == 2
    assert processed_tenant_ids == [tenant_a.id, tenant_b.id]


def test_process_pending_playbook_runs_repeated_cycles_do_not_starve_quiet_tenants(db, monkeypatch):
    noisy_tenant = _create_tenant(db, name="remediation-noisy")
    tenant_b = _create_tenant(db, name="remediation-quiet-b")
    tenant_c = _create_tenant(db, name="remediation-quiet-c")
    noisy_device = _create_device_for_tenant(db, tenant_id=noisy_tenant.id, device_key="rem-noisy")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-quiet-b")
    device_c = _create_device_for_tenant(db, tenant_id=tenant_c.id, device_key="rem-quiet-c")
    base = datetime.now(timezone.utc)

    noisy_runs = [
        RemediationPlaybookRun(
            tenant_id=noisy_tenant.id,
            device_id=noisy_device.id,
            resource_type="winget.package",
            resource_id=f"vendor.app.noisy.{index}",
            trigger_reason="manual_retry",
            status="queued",
            created_at=base + timedelta(seconds=index),
            updated_at=(base + timedelta(seconds=index)).replace(tzinfo=None),
        )
        for index in range(4)
    ]
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=10),
        updated_at=(base + timedelta(seconds=10)).replace(tzinfo=None),
    )
    run_c = RemediationPlaybookRun(
        tenant_id=tenant_c.id,
        device_id=device_c.id,
        resource_type="winget.package",
        resource_id="vendor.app.c",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=11),
        updated_at=(base + timedelta(seconds=11)).replace(tzinfo=None),
    )
    db.add_all([*noisy_runs, run_b, run_c])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            )
            for run in [*noisy_runs, run_b, run_c]
        ]
    )
    db.commit()

    processed_tenant_ids: list = []

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    def _process_step(db_session, *, playbook_run, step):
        processed_tenant_ids.append(playbook_run.tenant_id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )

    for _ in range(4):
        processed = process_pending_playbook_runs(db, max_runs=1)
        assert processed == 1

    assert processed_tenant_ids == [
        noisy_tenant.id,
        tenant_b.id,
        tenant_c.id,
        noisy_tenant.id,
    ]


def test_process_pending_playbook_runs_falls_back_after_first_pass(db, monkeypatch):
    tenant_a = _create_tenant(db, name="remediation-fallback-a")
    tenant_b = _create_tenant(db, name="remediation-fallback-b")
    device_a = _create_device_for_tenant(db, tenant_id=tenant_a.id, device_key="rem-fallback-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-fallback-b")
    base = datetime.now(timezone.utc)

    run_a1 = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a1",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base,
    )
    run_a2 = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a2",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=1),
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=2),
    )
    db.add_all([run_a1, run_a2, run_b])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run_a1.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_a2.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_b.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
        ]
    )
    db.commit()

    processed_tenant_ids: list = []

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    def _process_step(db_session, *, playbook_run, step):
        processed_tenant_ids.append(playbook_run.tenant_id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )

    processed = process_pending_playbook_runs(db, max_runs=3)

    assert processed == 3
    assert processed_tenant_ids == [tenant_a.id, tenant_b.id, tenant_a.id]


def test_process_pending_playbook_runs_prioritizes_never_served_tenant(db, monkeypatch):
    tenant_a = _create_tenant(db, name="remediation-never-served-a")
    tenant_b = _create_tenant(db, name="remediation-never-served-b")
    device_a = _create_device_for_tenant(db, tenant_id=tenant_a.id, device_key="rem-never-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-never-b")
    base = datetime.now(timezone.utc).replace(tzinfo=None)

    run_a = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a",
        trigger_reason="manual_retry",
        status="running",
        created_at=base,
        started_at=base,
        last_transition_at=base,
        updated_at=base,
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=1),
        updated_at=base + timedelta(seconds=1),
    )
    db.add_all([run_a, run_b])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run_a.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_b.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
        ]
    )
    db.commit()

    processed_run_ids: list = []

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    def _process_step(db_session, *, playbook_run, step):
        processed_run_ids.append(playbook_run.id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )

    processed = process_pending_playbook_runs(db, max_runs=1)

    assert processed == 1
    assert processed_run_ids == [run_b.id]


def test_process_pending_playbook_runs_rotates_long_running_active_runs(db, monkeypatch):
    tenant_a = _create_tenant(db, name="remediation-rotate-a")
    tenant_b = _create_tenant(db, name="remediation-rotate-b")
    device_a = _create_device_for_tenant(db, tenant_id=tenant_a.id, device_key="rem-rotate-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-rotate-b")
    base = datetime.now(timezone.utc).replace(tzinfo=None)

    run_a = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a",
        trigger_reason="manual_retry",
        status="running",
        created_at=base,
        started_at=base,
        last_transition_at=base,
        updated_at=base,
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="running",
        created_at=base + timedelta(seconds=1),
        started_at=base + timedelta(seconds=1),
        last_transition_at=base + timedelta(seconds=1),
        updated_at=base + timedelta(seconds=1),
    )
    db.add_all([run_a, run_b])
    db.flush()

    command_a = DeviceCommand(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        type=DeviceCommandType.run_library_script,
        payload={"source": "auto_playbook"},
        status=DeviceCommandStatus.pending,
        created_at=base,
    )
    command_b = DeviceCommand(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        type=DeviceCommandType.run_library_script,
        payload={"source": "auto_playbook"},
        status=DeviceCommandStatus.pending,
        created_at=base + timedelta(seconds=1),
    )
    db.add_all([command_a, command_b])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run_a.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="running",
                command_id=command_a.id,
                started_at=base,
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_b.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="running",
                command_id=command_b.id,
                started_at=base + timedelta(seconds=1),
            ),
        ]
    )
    db.commit()

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    processed_first = process_pending_playbook_runs(db, max_runs=1)
    db.refresh(run_a)
    db.refresh(run_b)
    after_first_a = run_a.updated_at
    after_first_b = run_b.updated_at

    processed_second = process_pending_playbook_runs(db, max_runs=1)
    db.refresh(run_a)
    db.refresh(run_b)

    assert processed_first == 1
    assert processed_second == 1
    assert after_first_a > base
    assert after_first_b == base + timedelta(seconds=1)
    assert run_b.updated_at > after_first_a


def test_claim_active_playbook_run_rejects_stale_candidate(db):
    device = _create_device(db, token="remediation-claim-token")
    base = datetime.now(timezone.utc).replace(tzinfo=None)
    run = RemediationPlaybookRun(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        resource_type="winget.package",
        resource_id="vendor.app",
        trigger_reason="manual_retry",
        status="running",
        created_at=base,
        started_at=base,
        last_transition_at=base,
        updated_at=base,
    )
    db.add(run)
    db.commit()

    candidate = _select_active_playbook_run_candidate(db, excluded_tenant_ids=set())
    assert candidate is not None

    run.updated_at = base + timedelta(seconds=30)
    db.add(run)
    db.commit()

    claimed = _claim_active_playbook_run(
        db,
        candidate_id=candidate["id"],
        expected_updated_at=candidate["updated_at"],
    )

    assert claimed is None


def test_process_pending_playbook_runs_rotates_after_claim_conflict(db, monkeypatch):
    tenant_a = _create_tenant(db, name="remediation-claim-conflict-a")
    tenant_b = _create_tenant(db, name="remediation-claim-conflict-b")
    device_a = _create_device_for_tenant(db, tenant_id=tenant_a.id, device_key="rem-claim-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-claim-b")
    base = datetime.now(timezone.utc).replace(tzinfo=None)

    run_a = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base,
        updated_at=base,
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=1),
        updated_at=base + timedelta(seconds=1),
    )
    db.add_all([run_a, run_b])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run_a.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_b.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
        ]
    )
    db.commit()

    processed_tenant_ids: list = []

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    def _process_step(db_session, *, playbook_run, step):
        processed_tenant_ids.append(playbook_run.tenant_id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    original_claim = _claim_active_playbook_run
    failed_candidate_ids: set = set()

    def _claim_once_then_rotate(db_session, *, candidate_id, expected_updated_at):
        if candidate_id == run_a.id and candidate_id not in failed_candidate_ids:
            failed_candidate_ids.add(candidate_id)
            return None
        return original_claim(
            db_session,
            candidate_id=candidate_id,
            expected_updated_at=expected_updated_at,
        )

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._claim_active_playbook_run",
        _claim_once_then_rotate,
    )

    processed = process_pending_playbook_runs(db, max_runs=2)

    assert processed == 1
    assert processed_tenant_ids == [tenant_b.id]


def test_process_pending_playbook_runs_makes_progress_when_candidate_timestamp_is_missing(
    db, monkeypatch
):
    tenant_a = _create_tenant(db, name="remediation-null-updated-a")
    tenant_b = _create_tenant(db, name="remediation-null-updated-b")
    device_a = _create_device_for_tenant(db, tenant_id=tenant_a.id, device_key="rem-null-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant_b.id, device_key="rem-null-b")
    base = datetime.now(timezone.utc).replace(tzinfo=None)

    run_a = RemediationPlaybookRun(
        tenant_id=tenant_a.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base,
        updated_at=base,
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant_b.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=1),
        updated_at=base + timedelta(seconds=1),
    )
    db.add_all([run_a, run_b])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=run_a.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=run_b.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
        ]
    )
    db.commit()

    processed_tenant_ids: list = []

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        lambda *args, **kwargs: (False, {}),
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )

    original_select = _select_active_playbook_run_candidate

    def _select_candidate_with_missing_timestamp(db_session, *, excluded_tenant_ids):
        if tenant_a.id not in excluded_tenant_ids:
            return {
                "id": run_a.id,
                "tenant_id": tenant_a.id,
                "status": run_a.status,
                "created_at": run_a.created_at,
                "started_at": run_a.started_at,
                "last_transition_at": run_a.last_transition_at,
                "updated_at": None,
            }
        return original_select(db_session, excluded_tenant_ids=excluded_tenant_ids)

    def _process_step(db_session, *, playbook_run, step):
        processed_tenant_ids.append(playbook_run.tenant_id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._select_active_playbook_run_candidate",
        _select_candidate_with_missing_timestamp,
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )

    processed = process_pending_playbook_runs(db, max_runs=2)

    assert processed == 1
    assert processed_tenant_ids == [tenant_b.id]


def test_process_pending_playbook_runs_does_not_let_paused_head_block_runnable_work(
    db, monkeypatch
):
    tenant = _create_tenant(db, name="remediation-paused-head")
    paused_device = _create_device_for_tenant(db, tenant_id=tenant.id, device_key="rem-paused")
    queued_device = _create_device_for_tenant(db, tenant_id=tenant.id, device_key="rem-queued")
    base = datetime.now(timezone.utc).replace(tzinfo=None)

    paused_run = RemediationPlaybookRun(
        tenant_id=tenant.id,
        device_id=paused_device.id,
        resource_type="winget.package",
        resource_id="vendor.app.paused",
        trigger_reason="manual_retry",
        status="paused",
        created_at=base,
        started_at=base,
        last_transition_at=base,
        updated_at=base,
    )
    queued_run = RemediationPlaybookRun(
        tenant_id=tenant.id,
        device_id=queued_device.id,
        resource_type="winget.package",
        resource_id="vendor.app.queued",
        trigger_reason="manual_retry",
        status="queued",
        created_at=base + timedelta(seconds=1),
        updated_at=base + timedelta(seconds=1),
    )
    db.add_all([paused_run, queued_run])
    db.flush()
    db.add_all(
        [
            RemediationPlaybookStep(
                playbook_run_id=paused_run.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
            RemediationPlaybookStep(
                playbook_run_id=queued_run.id,
                step_ordinal=1,
                step_type="run_fix_script",
                status="pending",
            ),
        ]
    )
    db.commit()

    processed_run_ids: list = []

    def _has_active_window(db_session, *, tenant_id, device_id=None):
        if device_id == paused_device.id:
            return True, {"scope_type": "device"}
        return False, {}

    def _process_step(db_session, *, playbook_run, step):
        processed_run_ids.append(playbook_run.id)
        step.status = "succeeded"
        playbook_run.status = "succeeded"
        playbook_run.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db_session.add(step)
        db_session.add(playbook_run)

    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._has_active_window",
        _has_active_window,
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._ensure_playbook_steps",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "baseliner_server.services.remediation_automation._process_step",
        _process_step,
    )

    processed = process_pending_playbook_runs(db, max_runs=1)

    assert processed == 1
    assert processed_run_ids == [queued_run.id]


def test_select_active_playbook_run_candidate_rotates_within_tenant_after_claim(db):
    tenant = _create_tenant(db, name="remediation-head-rotation")
    device_a = _create_device_for_tenant(db, tenant_id=tenant.id, device_key="rem-head-a")
    device_b = _create_device_for_tenant(db, tenant_id=tenant.id, device_key="rem-head-b")
    base = datetime.now(timezone.utc).replace(tzinfo=None)

    run_a = RemediationPlaybookRun(
        tenant_id=tenant.id,
        device_id=device_a.id,
        resource_type="winget.package",
        resource_id="vendor.app.a",
        trigger_reason="manual_retry",
        status="running",
        created_at=base,
        started_at=base,
        last_transition_at=base,
        updated_at=base,
    )
    run_b = RemediationPlaybookRun(
        tenant_id=tenant.id,
        device_id=device_b.id,
        resource_type="winget.package",
        resource_id="vendor.app.b",
        trigger_reason="manual_retry",
        status="running",
        created_at=base + timedelta(seconds=1),
        started_at=base,
        last_transition_at=base,
        updated_at=base,
    )
    db.add_all([run_a, run_b])
    db.commit()

    first_candidate = _select_active_playbook_run_candidate(db, excluded_tenant_ids=set())
    assert first_candidate is not None
    assert first_candidate["id"] == run_a.id

    claimed = _claim_active_playbook_run(
        db,
        candidate_id=first_candidate["id"],
        expected_updated_at=first_candidate["updated_at"],
    )

    assert claimed is not None

    second_candidate = _select_active_playbook_run_candidate(db, excluded_tenant_ids=set())
    assert second_candidate is not None
    assert second_candidate["id"] == run_b.id
