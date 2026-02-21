from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.db.models import (
    Device,
    LogEvent,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    StepStatus,
)
from baseliner_server.services.evidence import build_evidence_payload


def test_build_evidence_payload(db):
    device = Device(
        tenant_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        device_key="HOST-ABC",
        hostname="host-abc",
        agent_version="1.2.3",
        auth_token_hash="token",
        last_seen_at=datetime(2026, 2, 10, 11, 59, tzinfo=timezone.utc),
    )
    db.add(device)
    db.flush()

    run = Run(
        tenant_id=device.tenant_id,
        device_id=device.id,
        started_at=datetime(2026, 2, 10, 11, 58, tzinfo=timezone.utc),
        ended_at=datetime(2026, 2, 10, 11, 59, tzinfo=timezone.utc),
        status=RunStatus.failed,
        kind=RunKind.apply,
        effective_policy_hash="hash123",
        policy_snapshot={"policy_id": "policy-1", "policy_name": "Baseline"},
        summary={"items_total": 1, "items_failed": 1, "items_changed": 1},
    )
    db.add(run)
    db.flush()

    item = RunItem(
        tenant_id=device.tenant_id,
        run_id=run.id,
        resource_type="file",
        resource_id="/etc/hosts",
        name="Ensure hosts file",
        ordinal=1,
        compliant_before=False,
        compliant_after=False,
        changed=True,
        reboot_required=False,
        status_detect=StepStatus.ok,
        status_remediate=StepStatus.fail,
        status_validate=StepStatus.fail,
        evidence={"observed": "bad", "desired": "good"},
        controls_json=[
            {
                "framework": "NIST-800-53",
                "control_id": "AC-2",
                "title": "Account Management",
                "severity": "high",
            }
        ],
        error={"type": "remediation_failed"},
    )
    db.add(item)

    log = LogEvent(
        tenant_id=device.tenant_id,
        run_id=run.id,
        ts=datetime(2026, 2, 10, 11, 58, 30, tzinfo=timezone.utc),
        level="info",
        message="Remediation attempted",
        data={},
    )
    db.add(log)
    db.commit()

    payload = build_evidence_payload(
        db,
        run_id=str(run.id),
        base_url="https://baseliner.example.com",
        now=datetime(2026, 2, 10, 12, 0, tzinfo=timezone.utc),
    )

    assert payload["schema_version"] == 2
    assert payload["policy"]["hash"] == "hash123"
    assert payload["device"]["device_key"] == "HOST-ABC"
    assert payload["summary"]["items_failed"] == 1
    assert payload["items"][0]["observed"] == "bad"
    assert payload["items"][0]["desired"] == "good"
    assert payload["items"][0]["controls"][0]["control_id"] == "AC-2"
    assert payload["links"]["evidence_json"].endswith(f"/api/v1/admin/runs/{run.id}/evidence.json")
