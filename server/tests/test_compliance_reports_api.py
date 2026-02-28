from __future__ import annotations

import uuid

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    ComplianceException,
    ComplianceExceptionStatus,
    ComplianceWaiverType,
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
        device_key=f"REP-{suffix}",
        hostname=f"rep-{suffix}",
        auth_token_hash=f"tok-{suffix}",
    )
    db.add(d)
    db.flush()
    return d


def _mk_run(db, *, device: Device, policy_id: uuid.UUID, compliant_after: bool | None) -> None:
    run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.partial if compliant_after is False else RunStatus.succeeded,
        kind=RunKind.apply,
        policy_snapshot={"policy_id": str(policy_id), "policy_name": "ReportPack"},
        summary={"items_total": 1},
    )
    db.add(run)
    db.flush()
    db.add(
        RunItem(
            tenant_id=DEFAULT_TENANT_ID,
            run_id=run.id,
            resource_type="winget.package",
            resource_id="notepad++.notepad++",
            name="Notepad++",
            ordinal=1,
            compliant_after=compliant_after,
            status_detect=StepStatus.ok,
            status_remediate=StepStatus.ok,
            status_validate=StepStatus.fail if compliant_after is False else StepStatus.ok,
            evidence={"ok": True},
            controls_json=[],
            error={},
        )
    )


def _mk_baseline_policy(db) -> Policy:
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="ReportPack",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "notepad++.notepad++",
                    "package_id": "Notepad++.Notepad++",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "4.1",
                            "title": "Secure configuration process",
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
    return policy


def test_compliance_reports_endpoints(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    d1 = _mk_device(db, "A")
    d2 = _mk_device(db, "B")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=True)
    _mk_run(db, device=d2, policy_id=policy.id, compliant_after=False)

    db.add(
        ComplianceException(
            tenant_id=DEFAULT_TENANT_ID,
            baseline_pack_id=policy.id,
            framework="CIS-Controls-v8",
            control_id="4.1",
            device_id=d2.id,
            all_devices=False,
            status=ComplianceExceptionStatus.approved,
            waiver_type=ComplianceWaiverType.temporary,
            reason="test waiver",
            attachments=[],
            created_by="operator",
        )
    )
    db.commit()

    scorecard = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/scorecard",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert scorecard.status_code == 200, scorecard.text
    assert scorecard.json()["controls_total"] == 1

    trend = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/device-posture-trend",
        params={"baseline_pack_id": str(policy.id), "window_days": 7},
        headers=admin_headers,
    )
    assert trend.status_code == 200, trend.text
    assert trend.json()["window_days"] == 7
    assert len(trend.json()["points"]) == 7

    waiver = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/waiver-aging",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert waiver.status_code == 200, waiver.text
    assert waiver.json()["active_total"] >= 1

    software_failures = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/software-failures",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert software_failures.status_code == 200, software_failures.text
    assert software_failures.json()["total"] >= 1

    software_details = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/software-failures/details",
        params={
            "resource_type": "winget.package",
            "resource_id": "notepad++.notepad++",
            "window_days": 30,
            "limit": 20,
            "offset": 0,
        },
        headers=admin_headers,
    )
    assert software_details.status_code == 200, software_details.text
    assert software_details.json()["total"] >= 1

    drift_hotspots = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/drift-hotspots",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert drift_hotspots.status_code == 200, drift_hotspots.text
    assert drift_hotspots.json()["total"] >= 1

    drift_trend = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/drift-hotspots/trend",
        params={
            "resource_type": "winget.package",
            "resource_id": "notepad++.notepad++",
            "window_days": 30,
        },
        headers=admin_headers,
    )
    assert drift_trend.status_code == 200, drift_trend.text
    assert len(drift_trend.json()["points"]) >= 1

    endpoint_instability = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert endpoint_instability.status_code == 200, endpoint_instability.text
    assert endpoint_instability.json()["total"] >= 1

    endpoint_timeline = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability/timeline",
        params={"device_id": str(d2.id), "window_days": 30, "bucket": "day"},
        headers=admin_headers,
    )
    assert endpoint_timeline.status_code == 200, endpoint_timeline.text
    assert endpoint_timeline.json()["device_id"] == str(d2.id)

    inventory_coverage = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/inventory/coverage",
        params={"window_days": 30},
        headers=admin_headers,
    )
    assert inventory_coverage.status_code == 200, inventory_coverage.text
    assert inventory_coverage.json()["managed_devices"] >= 2

    endpoints_with_issues = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/inventory/endpoints-with-issues",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert endpoints_with_issues.status_code == 200, endpoints_with_issues.text
    assert endpoints_with_issues.json()["total"] >= 1

    create_preset = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/presets",
        headers=admin_headers,
        json={
            "name": "Ops Triage",
            "report_slug": "software-failures",
            "filters_json": {"window_days": 30, "severity": "high"},
            "is_default": True,
        },
    )
    assert create_preset.status_code == 200, create_preset.text
    preset_id = create_preset.json()["preset_id"]

    list_presets = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/presets",
        headers=admin_headers,
    )
    assert list_presets.status_code == 200, list_presets.text
    assert list_presets.json()["total"] >= 1

    update_preset = client.patch(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/presets/{preset_id}",
        headers=admin_headers,
        json={"name": "Ops Triage v2", "is_default": True},
    )
    assert update_preset.status_code == 200, update_preset.text
    assert update_preset.json()["name"] == "Ops Triage v2"

    delete_preset = client.delete(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/presets/{preset_id}",
        headers=admin_headers,
    )
    assert delete_preset.status_code == 204, delete_preset.text

    create_export = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/exports",
        headers=admin_headers,
        json={
            "baseline_pack_id": str(policy.id),
            "window_days": 7,
            "report_slug": "compliance-posture",
            "filters_json": {"framework": "CIS-Controls-v8"},
        },
    )
    assert create_export.status_code == 200, create_export.text
    export_id = create_export.json()["export_id"]
    assert create_export.json()["filters_json"].get("framework") == "CIS-Controls-v8"

    export_status = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/exports/{export_id}",
        headers=admin_headers,
    )
    assert export_status.status_code == 200
    assert export_status.json()["filters_json"].get("framework") == "CIS-Controls-v8"

    export_list = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/exports",
        params={"baseline_pack_id": str(policy.id), "limit": 10, "offset": 0},
        headers=admin_headers,
    )
    assert export_list.status_code == 200, export_list.text
    payload = export_list.json()
    assert payload["total"] >= 1
    assert any(item["export_id"] == export_id for item in payload["items"])

    download = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/exports/{export_id}/download",
        headers=admin_headers,
    )
    assert download.status_code == 200
    assert download.headers.get("content-type") == "application/zip"
