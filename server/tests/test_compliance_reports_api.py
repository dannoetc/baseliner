from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.api.deps import hash_token
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    ComplianceException,
    ComplianceExceptionStatus,
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    ComplianceWaiverType,
    Device,
    Policy,
    ProofRecord,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    StepStatus,
)
from baseliner_server.services import proof_of_control as proof_of_control_service
from baseliner_server.services.compliance_controls import sync_policy_resource_controls
from sqlalchemy import func, select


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


def _mk_run(db, *, device: Device, policy_id: uuid.UUID, compliant_after: bool | None) -> Run:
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
    return run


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
    assert scorecard.json()["controls_total"] == 0
    assert scorecard.json()["freshness_state"] == "building"
    assert scorecard.json()["snapshot_source"] is None
    assert scorecard.headers.get("x-baseliner-report-source") == "unknown"

    trend = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/device-posture-trend",
        params={"baseline_pack_id": str(policy.id), "window_days": 7},
        headers=admin_headers,
    )
    assert trend.status_code == 200, trend.text
    assert trend.json()["window_days"] == 7
    assert len(trend.json()["points"]) == 7
    assert trend.json()["snapshot_source"] is None
    assert trend.json()["freshness_state"] == "building"

    waiver = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/waiver-aging",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert waiver.status_code == 200, waiver.text
    assert waiver.json()["active_total"] >= 1
    assert waiver.json()["snapshot_source"] == "live_fallback"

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
    assert endpoints_with_issues.json()["freshness_state"] == "fresh"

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


def test_compliance_scorecard_prefers_precomputed_snapshot(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    d1 = _mk_device(db, "C")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=True)

    completed_at = datetime.now(timezone.utc)
    db.add(
        ComplianceJob(
            tenant_id=DEFAULT_TENANT_ID,
            job_type=ComplianceJobType.snapshot,
            status=ComplianceJobStatus.completed,
            requested_by="system:compliance-reports",
            request_payload={
                "baseline_pack_id": str(policy.id),
                "as_of": completed_at.isoformat(),
                "include_exceptions": True,
                "level": "both",
                "page": 1,
                "per_page": 100000,
                "reporting_snapshot_date": completed_at.date().isoformat(),
            },
            result_payload={
                "snapshot": {
                    "control_summary": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "4.1",
                            "noncompliant": 0,
                            "unknown": 0,
                            "exceptions": 0,
                        }
                    ],
                    "device_summary": [
                        {
                            "device_id": str(d1.id),
                            "controls": [{"status": "compliant"}],
                        }
                    ],
                }
            },
            completed_at=completed_at,
        )
    )
    db.commit()

    scorecard = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/scorecard",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert scorecard.status_code == 200, scorecard.text
    assert scorecard.json()["snapshot_source"] == "precomputed"
    assert scorecard.headers.get("x-baseliner-report-source") == "precomputed"


def test_proof_of_control_endpoints_and_run_detail(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "PROOF")
    control = {
        "framework": "CIS-Controls-v8",
        "control_id": "4.1",
        "title": "Secure configuration process",
        "severity": "high",
    }
    base_ts = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)

    failed_run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.partial,
        kind=RunKind.apply,
        started_at=base_ts,
        ended_at=base_ts,
        policy_snapshot={"policy_id": str(policy.id), "policy_name": "ReportPack"},
        summary={"items_total": 1},
    )
    db.add(failed_run)
    db.flush()
    db.add(
        RunItem(
            tenant_id=DEFAULT_TENANT_ID,
            run_id=failed_run.id,
            resource_type="winget.package",
            resource_id="notepad++.notepad++",
            name="Notepad++",
            ordinal=1,
            compliant_before=False,
            compliant_after=False,
            changed=False,
            status_detect=StepStatus.ok,
            status_remediate=StepStatus.fail,
            status_validate=StepStatus.fail,
            evidence={"observed": "disabled", "desired": "enabled"},
            controls_json=[control],
            error={"type": "drift"},
        )
    )

    fixed_ts = datetime(2026, 3, 8, 12, 12, tzinfo=timezone.utc)
    fixed_run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=fixed_ts,
        ended_at=fixed_ts,
        policy_snapshot={"policy_id": str(policy.id), "policy_name": "ReportPack"},
        summary={"items_total": 1, "items_changed": 1},
    )
    db.add(fixed_run)
    db.flush()
    db.add(
        RunItem(
            tenant_id=DEFAULT_TENANT_ID,
            run_id=fixed_run.id,
            resource_type="winget.package",
            resource_id="notepad++.notepad++",
            name="Notepad++",
            ordinal=1,
            compliant_before=False,
            compliant_after=True,
            changed=True,
            status_detect=StepStatus.ok,
            status_remediate=StepStatus.ok,
            status_validate=StepStatus.ok,
            evidence={"observed": "disabled", "desired": "enabled"},
            controls_json=[control],
            error={},
        )
    )
    db.commit()

    windows = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id), "materialize": "true"},
        headers=admin_headers,
    )
    assert windows.status_code == 200, windows.text
    window_payload = windows.json()
    assert window_payload["total"] >= 1
    assert window_payload["items"][0]["status"] == "remediated"
    assert window_payload["items"][0]["exposure_duration_seconds"] == 720

    records = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/records",
        params={"baseline_pack_id": str(policy.id), "materialize": "true"},
        headers=admin_headers,
    )
    assert records.status_code == 200, records.text
    record_payload = records.json()
    assert record_payload["total"] >= 2
    latest_record_id = record_payload["items"][0]["proof_record_id"]

    windows_again = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert windows_again.status_code == 200, windows_again.text
    assert windows_again.json()["total"] == window_payload["total"]

    detail = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/records/{latest_record_id}",
        headers=admin_headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["framework"] == "CIS-Controls-v8"

    run_detail = client.get(
        f"/api/v1/admin/runs/{fixed_run.id}",
        headers=admin_headers,
    )
    assert run_detail.status_code == 200, run_detail.text
    assert len(run_detail.json()["proof_records"]) >= 1

    export = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/exports",
        headers=admin_headers,
        json={
            "baseline_pack_id": str(policy.id),
            "start_date": "2026-03-01T00:00:00Z",
            "end_date": "2026-03-31T23:59:59Z",
        },
    )
    assert export.status_code == 200, export.text
    export_id = export.json()["export_id"]

    download = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/exports/{export_id}/download",
        headers=admin_headers,
    )
    assert download.status_code == 200, download.text
    assert download.headers.get("content-type") == "application/zip"


def test_same_run_remediation_materializes_closed_exposure_window(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "PROOF-SAME-RUN")
    started_at = datetime(2026, 4, 1, 10, 0, tzinfo=timezone.utc)
    ended_at = datetime(2026, 4, 1, 10, 6, tzinfo=timezone.utc)

    run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=started_at,
        ended_at=ended_at,
        policy_snapshot={"policy_id": str(policy.id), "policy_name": "ReportPack"},
        summary={"items_total": 1, "items_changed": 1},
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
            compliant_before=False,
            compliant_after=True,
            changed=True,
            status_detect=StepStatus.fail,
            status_remediate=StepStatus.ok,
            status_validate=StepStatus.ok,
            evidence={"observed": "disabled", "desired": "enabled"},
            controls_json=[
                {
                    "framework": "CIS-Controls-v8",
                    "control_id": "4.1",
                    "title": "Secure configuration process",
                    "severity": "high",
                }
            ],
            error={},
            started_at=started_at,
            ended_at=ended_at,
        )
    )
    db.commit()

    windows = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id), "materialize": "true"},
        headers=admin_headers,
    )
    assert windows.status_code == 200, windows.text
    payload = windows.json()
    assert payload["total"] == 1
    assert payload["items"][0]["status"] == "remediated"
    assert payload["items"][0]["exposure_duration_seconds"] == 360


def test_materialize_backfills_missing_same_run_window_from_existing_proof_record(
    client, db, admin_headers
):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "PROOF-BACKFILL")
    run_started_at = datetime(2026, 4, 2, 9, 0, tzinfo=timezone.utc)
    event_at = datetime(2026, 4, 2, 9, 4, tzinfo=timezone.utc)

    db.add(
        ProofRecord(
            tenant_id=DEFAULT_TENANT_ID,
            source_run_id=uuid.uuid4(),
            source_run_item_id=uuid.uuid4(),
            device_id=device.id,
            device_key=device.device_key,
            hostname=device.hostname,
            baseline_pack_id=policy.id,
            baseline_pack_name="ReportPack",
            policy_id=policy.id,
            policy_name="ReportPack",
            framework="CIS-Controls-v8",
            control_id="4.1",
            control_title="Secure configuration process",
            severity="high",
            resource_type="winget.package",
            resource_id="notepad++.notepad++",
            status="remediated",
            event_at=event_at,
            source_run_started_at=run_started_at,
            source_run_ended_at=event_at,
            pre_state_json={"compliant": False, "status_detect": "fail"},
            post_state_json={"compliant": True, "status_validate": "ok"},
            remediation_json={"changed": True, "status_remediate": "ok"},
            validation_json={"status_validate": "ok", "compliant_after": True},
            source_evidence_json={"observed": "disabled", "desired": "enabled"},
            links_json={},
        )
    )
    db.commit()

    windows = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id), "materialize": "true"},
        headers=admin_headers,
    )
    assert windows.status_code == 200, windows.text
    payload = windows.json()
    assert payload["total"] == 1
    assert payload["items"][0]["status"] == "remediated"
    assert payload["items"][0]["exposure_duration_seconds"] == 240
    assert payload["items"][0]["latest_proof_record_id"] is not None


def test_materialize_incrementally_scans_only_new_run_items_for_baseline_pack(
    client, db, admin_headers, monkeypatch
):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "PROOF-INCREMENTAL")

    first_started_at = datetime(2026, 4, 3, 9, 0, tzinfo=timezone.utc)
    first_ended_at = datetime(2026, 4, 3, 9, 3, tzinfo=timezone.utc)
    first_run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=first_started_at,
        ended_at=first_ended_at,
        policy_snapshot={"policy_id": str(policy.id), "policy_name": "ReportPack"},
        summary={"items_total": 1, "items_changed": 1},
    )
    db.add(first_run)
    db.flush()
    first_item = RunItem(
        tenant_id=DEFAULT_TENANT_ID,
        run_id=first_run.id,
        resource_type="winget.package",
        resource_id="notepad++.notepad++",
        name="Notepad++",
        ordinal=1,
        compliant_before=False,
        compliant_after=True,
        changed=True,
        status_detect=StepStatus.fail,
        status_remediate=StepStatus.ok,
        status_validate=StepStatus.ok,
        evidence={"observed": "disabled", "desired": "enabled"},
        controls_json=[
            {
                "framework": "CIS-Controls-v8",
                "control_id": "4.1",
                "title": "Secure configuration process",
                "severity": "high",
            }
        ],
        error={},
        started_at=first_started_at,
        ended_at=first_ended_at,
    )
    db.add(first_item)
    db.commit()

    first_windows = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id), "materialize": "true"},
        headers=admin_headers,
    )
    assert first_windows.status_code == 200, first_windows.text
    assert first_windows.json()["total"] == 1

    second_started_at = datetime(2026, 4, 3, 10, 0, tzinfo=timezone.utc)
    second_ended_at = datetime(2026, 4, 3, 10, 4, tzinfo=timezone.utc)
    second_run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=second_started_at,
        ended_at=second_ended_at,
        policy_snapshot={"policy_id": str(policy.id), "policy_name": "ReportPack"},
        summary={"items_total": 1, "items_changed": 1},
    )
    db.add(second_run)
    db.flush()
    second_item = RunItem(
        tenant_id=DEFAULT_TENANT_ID,
        run_id=second_run.id,
        resource_type="winget.package",
        resource_id="notepad++.notepad++",
        name="Notepad++",
        ordinal=1,
        compliant_before=False,
        compliant_after=True,
        changed=True,
        status_detect=StepStatus.fail,
        status_remediate=StepStatus.ok,
        status_validate=StepStatus.ok,
        evidence={"observed": "disabled", "desired": "enabled"},
        controls_json=[
            {
                "framework": "CIS-Controls-v8",
                "control_id": "4.1",
                "title": "Secure configuration process",
                "severity": "high",
            }
        ],
        error={},
        started_at=second_started_at,
        ended_at=second_ended_at,
    )
    db.add(second_item)
    db.commit()

    seen_run_item_ids: list[uuid.UUID] = []
    original_control_payload = proof_of_control_service._control_payload

    def _tracking_control_payload(db_session, *, run, item):
        seen_run_item_ids.append(item.id)
        return original_control_payload(db_session, run=run, item=item)

    monkeypatch.setattr(proof_of_control_service, "_control_payload", _tracking_control_payload)

    second_windows = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id), "materialize": "true"},
        headers=admin_headers,
    )
    assert second_windows.status_code == 200, second_windows.text
    assert second_windows.json()["total"] == 2
    assert seen_run_item_ids == [second_item.id]


def test_run_detail_does_not_materialize_proof_records(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "RUN-DETAIL")
    run = _mk_run(db, device=device, policy_id=policy.id, compliant_after=False)
    db.commit()

    before = db.scalar(
        select(func.count())
        .select_from(ProofRecord)
        .where(ProofRecord.tenant_id == DEFAULT_TENANT_ID)
    )
    assert int(before or 0) == 0

    run_detail = client.get(
        f"/api/v1/admin/runs/{run.id}",
        headers=admin_headers,
    )
    assert run_detail.status_code == 200, run_detail.text
    assert run_detail.json()["proof_records"] == []

    after = db.scalar(
        select(func.count())
        .select_from(ProofRecord)
        .where(ProofRecord.tenant_id == DEFAULT_TENANT_ID)
    )
    assert int(after or 0) == 0


def test_proof_list_endpoints_do_not_materialize_by_default(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "PROOF-PASSIVE")
    _mk_run(db, device=device, policy_id=policy.id, compliant_after=False)
    db.commit()

    before = db.scalar(
        select(func.count())
        .select_from(ProofRecord)
        .where(ProofRecord.tenant_id == DEFAULT_TENANT_ID)
    )
    assert int(before or 0) == 0

    windows = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/windows",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert windows.status_code == 200, windows.text
    assert windows.json()["total"] == 0

    records = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/proof-of-control/records",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert records.status_code == 200, records.text
    assert records.json()["total"] == 0

    after = db.scalar(
        select(func.count())
        .select_from(ProofRecord)
        .where(ProofRecord.tenant_id == DEFAULT_TENANT_ID)
    )
    assert int(after or 0) == 0


def test_ops_endpoint_instability_is_materialized_in_report_cache(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    d1 = _mk_device(db, "D")
    d2 = _mk_device(db, "E")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=False)
    _mk_run(db, device=d2, policy_id=policy.id, compliant_after=False)
    db.commit()

    first = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert first.status_code == 200, first.text
    assert first.json()["total"] >= 1
    assert first.headers.get("x-baseliner-report-source") == "live_fallback"

    second = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert second.status_code == 200, second.text
    assert second.json()["total"] == first.json()["total"]
    assert second.json()["snapshot_source"] == "cached"
    assert second.headers.get("x-baseliner-report-source") == "cached"


def test_reports_summary_endpoint_returns_combined_payload(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    d1 = _mk_device(db, "SUM-A")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=False)
    db.commit()

    resp = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/summary",
        params={"baseline_pack_id": str(policy.id), "window_days": 30},
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["window_days"] == 30
    assert "software_failures" in body
    assert "drift_hotspots" in body
    assert "inventory_coverage" in body
    assert "endpoint_instability" in body
    assert "scorecard" in body
    assert resp.headers.get("x-baseliner-report-source") in {"live_fallback", "unknown"}


def test_report_refresh_endpoint_warms_cache(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    d1 = _mk_device(db, "RF-A")
    _mk_run(db, device=d1, policy_id=policy.id, compliant_after=False)
    db.commit()

    refresh = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/cache/refresh",
        headers=admin_headers,
        json={
            "families": ["ops_endpoint_instability"],
            "window_days": 30,
            "limit": 20,
            "offset": 0,
        },
    )
    assert refresh.status_code == 202, refresh.text
    assert refresh.json()["scheduled_families"] == ["ops_endpoint_instability"]

    report = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert report.status_code == 200, report.text
    assert report.json()["snapshot_source"] == "cached"


def test_device_report_invalidates_materialized_ops_cache(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device_token = "invalidate-token"
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key="invalidate-device",
        hostname="invalidate-host",
        auth_token_hash=hash_token(device_token),
        agent_version="1.0.0",
    )
    db.add(device)
    db.flush()
    _mk_run(db, device=device, policy_id=policy.id, compliant_after=False)
    db.commit()

    first = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert first.status_code == 200, first.text

    second = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert second.status_code == 200, second.text
    assert second.json()["snapshot_source"] == "cached"

    submit = client.post(
        "/api/v1/device/reports",
        headers={"Authorization": f"Bearer {device_token}"},
        json={
            "started_at": datetime.now(timezone.utc).isoformat(),
            "status": "failed",
            "policy_snapshot": {"policy_id": str(policy.id), "policy_name": "ReportPack"},
            "items": [
                {
                    "resource_type": "winget.package",
                    "resource_id": "notepad++.notepad++",
                    "ordinal": 0,
                    "compliant_before": False,
                    "compliant_after": False,
                    "changed": False,
                    "status_detect": "ok",
                    "status_remediate": "ok",
                    "status_validate": "fail",
                    "evidence": {},
                    "error": {},
                }
            ],
            "summary": {},
        },
    )
    assert submit.status_code == 200, submit.text

    third = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/ops/endpoint-instability",
        params={"window_days": 30, "limit": 20, "offset": 0},
        headers=admin_headers,
    )
    assert third.status_code == 200, third.text
    assert third.json()["snapshot_source"] == "live_fallback"


def test_compliance_reports_do_not_live_recompute_on_prod_like_read_paths(
    client, db, admin_headers, monkeypatch
):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "PROD-READ")
    _mk_run(db, device=device, policy_id=policy.id, compliant_after=False)
    db.commit()

    monkeypatch.setattr("baseliner_server.services.compliance_reports.settings.env", "production")

    def _fail_live_snapshot(*args, **kwargs):
        raise AssertionError("live compliance snapshot should not run on report reads")

    monkeypatch.setattr(
        "baseliner_server.services.compliance.compute_compliance_snapshot",
        _fail_live_snapshot,
    )

    scorecard = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/scorecard",
        params={"baseline_pack_id": str(policy.id)},
        headers=admin_headers,
    )
    assert scorecard.status_code == 200, scorecard.text
    assert scorecard.json()["freshness_state"] == "building"
    assert scorecard.json()["snapshot_source"] is None
    assert scorecard.headers.get("x-baseliner-report-source") == "unknown"

    trend = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/reports/compliance/device-posture-trend",
        params={"baseline_pack_id": str(policy.id), "window_days": 7},
        headers=admin_headers,
    )
    assert trend.status_code == 200, trend.text
    assert trend.json()["freshness_state"] == "building"
    assert trend.json()["snapshot_source"] is None
    assert len(trend.json()["points"]) == 7

    jobs = list(
        db.scalars(
            select(ComplianceJob).where(
                ComplianceJob.tenant_id == DEFAULT_TENANT_ID,
                ComplianceJob.job_type == ComplianceJobType.snapshot,
            )
        )
    )
    assert jobs
