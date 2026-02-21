from __future__ import annotations

import json
import uuid
import zipfile
from datetime import datetime, timezone
from io import BytesIO

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    Device,
    Policy,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    StepStatus,
)
from baseliner_server.services.compliance_controls import sync_policy_resource_controls


def _mk_device(db, suffix: str) -> Device:
    d = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=f"DEV-{suffix}",
        hostname=f"device-{suffix}",
        auth_token_hash=f"tok-{suffix}",
    )
    db.add(d)
    db.flush()
    return d


def _mk_run(db, *, device: Device, policy_id: uuid.UUID, compliant_after: bool | None) -> None:
    run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=datetime(2026, 2, 20, 12, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 2, 20, 12, 1, tzinfo=timezone.utc),
        policy_snapshot={"policy_id": str(policy_id), "policy_name": "Pack"},
        summary={"items_total": 1},
    )
    db.add(run)
    db.flush()
    db.add(
        RunItem(
            tenant_id=DEFAULT_TENANT_ID,
            run_id=run.id,
            resource_type="script.powershell",
            resource_id="check.password",
            name="Password length",
            ordinal=1,
            compliant_after=compliant_after,
            status_detect=StepStatus.ok,
            status_remediate=StepStatus.not_run,
            status_validate=StepStatus.ok,
            evidence={"observed": "x"},
            controls_json=[],
            error={},
        )
    )


def test_compliance_snapshot_and_exceptions_flow(client, db, admin_headers):
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="Pack",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "script.powershell",
                    "id": "check.password",
                    "detect": "exit 0",
                    "controls": [
                        {
                            "framework": "NIST-800-53",
                            "control_id": "IA-5",
                            "title": "Authenticator Management",
                            "severity": "high",
                        }
                    ],
                }
            ]
        },
    )
    db.add(policy)
    db.flush()
    sync_policy_resource_controls(
        db, tenant_id=DEFAULT_TENANT_ID, policy_id=policy.id, document=policy.document
    )
    d1 = _mk_device(db, "A")
    d2 = _mk_device(db, "B")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=True)
    _mk_run(db, device=d2, policy_id=policy.id, compliant_after=False)
    db.commit()

    snap = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/baseline-packs/{policy.id}/compliance-snapshot",
        headers=admin_headers,
    )
    assert snap.status_code == 200
    body = snap.json()
    assert body["control_summary"][0]["compliant"] == 1
    assert body["control_summary"][0]["noncompliant"] == 1

    create_exc = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/baseline-packs/{policy.id}/exceptions",
        headers=admin_headers,
        json={
            "framework": "NIST-800-53",
            "control_id": "IA-5",
            "device_id": str(d2.id),
            "all_devices": False,
            "reason": "Temporary waiver for staging host",
            "waiver_type": "temporary",
        },
    )
    assert create_exc.status_code == 200
    exc_id = create_exc.json()["exception_id"]

    approve = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/baseline-packs/{policy.id}/exceptions/{exc_id}/approve",
        headers=admin_headers,
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "approved"

    snap_after = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/baseline-packs/{policy.id}/compliance-snapshot",
        headers=admin_headers,
    )
    assert snap_after.status_code == 200
    control_row = snap_after.json()["control_summary"][0]
    assert control_row["exceptions"] == 1
    assert control_row["noncompliant"] == 0


def test_monthly_export_contains_schema_v2_controls(client, db, admin_headers):
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="ExportPack",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "script.powershell",
                    "id": "check.password",
                    "detect": "exit 0",
                    "controls": [
                        {
                            "framework": "NIST-800-53",
                            "control_id": "IA-5",
                            "title": "Authenticator Management",
                            "severity": "high",
                        }
                    ],
                }
            ]
        },
    )
    db.add(policy)
    db.flush()
    sync_policy_resource_controls(
        db, tenant_id=DEFAULT_TENANT_ID, policy_id=policy.id, document=policy.document
    )
    d1 = _mk_device(db, "X")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=False)
    db.commit()

    create_export = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/baseline-packs/{policy.id}/exports",
        headers=admin_headers,
        json={"month": "2026-02-01T00:00:00Z", "include_exceptions": True},
    )
    assert create_export.status_code == 200
    payload = create_export.json()
    assert payload["status"] == "completed"
    export_id = payload["export_id"]

    download = client.get(f"/api/v1/exports/{export_id}/download", headers=admin_headers)
    assert download.status_code == 200
    zf = zipfile.ZipFile(BytesIO(download.content))
    evidence = json.loads(zf.read("evidence.json").decode("utf-8"))
    assert evidence["schema_version"] == 2
    assert evidence["evidence"][0]["controls"][0]["control_id"] == "IA-5"
