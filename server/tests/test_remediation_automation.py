from __future__ import annotations

from datetime import datetime, timezone

from baseliner_server.api.deps import hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, RemediationPlaybookRun, RemediationPlaybookStep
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

    resp = client.get(f"/api/v1/admin/runs/{run_id}", headers={"X-Admin-Key": settings.baseliner_admin_key})
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert "remediation_timeline" in payload
    assert isinstance(payload["remediation_timeline"], list)
    assert "automation_suppressed" in payload
    if payload["remediation_timeline"]:
        first = payload["remediation_timeline"][0]
        assert "terminal_reason" in first
        assert "human_action_required" in first
