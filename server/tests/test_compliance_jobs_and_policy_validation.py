from __future__ import annotations

import uuid
from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    Device,
    Policy,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    StepStatus,
    Tenant,
)
from baseliner_server.services import compliance_jobs
from baseliner_server.services.compliance_controls import sync_policy_resource_controls
from baseliner_server.services.compliance_jobs import claim_next_pending_job, process_pending_jobs


def _mk_tenant(db, *, name: str) -> Tenant:
    tenant = Tenant(name=name, is_active=True, created_at=utcnow())
    db.add(tenant)
    db.flush()
    return tenant


def _mk_compliance_job(
    db,
    *,
    tenant_id: uuid.UUID,
    status: ComplianceJobStatus,
    created_at: datetime,
    started_at: datetime | None = None,
) -> ComplianceJob:
    job = ComplianceJob(
        tenant_id=tenant_id,
        job_type=ComplianceJobType.snapshot,
        status=status,
        requested_by="test",
        request_payload={"baseline_pack_id": str(uuid.uuid4())},
        created_at=created_at,
        started_at=started_at,
    )
    db.add(job)
    db.flush()
    return job


def _mk_device(db, suffix: str) -> Device:
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=f"COMP-JOB-{suffix}",
        hostname=f"comp-job-{suffix}",
        auth_token_hash=f"tok-{suffix}",
    )
    db.add(device)
    db.flush()
    return device


def _mk_run(db, *, device: Device, policy_id: uuid.UUID, compliant_after: bool | None) -> None:
    run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        status=RunStatus.succeeded,
        kind=RunKind.apply,
        started_at=datetime(2026, 2, 22, 12, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 2, 22, 12, 1, tzinfo=timezone.utc),
        policy_snapshot={"policy_id": str(policy_id), "policy_name": "BaselinePack"},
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


def _mk_baseline_policy(db) -> Policy:
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="BaselinePack",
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
    return policy


def test_policy_compliance_validate_endpoint_reports_coverage(client, admin_headers):
    payload = {
        "name": "coverage-pack-dev",
        "description": "coverage",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "winget.package",
                    "id": "google.chrome",
                    "package_id": "Google.Chrome",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "4.1",
                            "title": "Secure configuration process",
                            "severity": "high",
                        }
                    ],
                },
                {
                    "type": "winget.package",
                    "id": "notepad++.notepad++",
                    "package_id": "Notepad++.Notepad++",
                },
            ]
        },
    }
    upsert = client.post("/api/v1/admin/policies", headers=admin_headers, json=payload)
    assert upsert.status_code == 200, upsert.text
    policy_id = upsert.json()["policy_id"]
    assert upsert.json()["compliance_warnings"]

    validated = client.post(
        f"/api/v1/admin/policies/{policy_id}/compliance-validate",
        headers=admin_headers,
    )
    assert validated.status_code == 200, validated.text
    body = validated.json()
    assert body["is_baseline_pack"] is True
    assert body["baseline_pack_coverage"]["unmapped_resources"] == 1
    assert body["warnings"]
    assert body["errors"] == []


def test_policy_compliance_blocks_prod_activation(client, admin_headers, monkeypatch):
    from baseliner_server.core.config import settings

    monkeypatch.setattr(settings, "env", "production")
    payload = {
        "name": "coverage-pack-prod",
        "description": "coverage",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "winget.package",
                    "id": "google.chrome",
                    "package_id": "Google.Chrome",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "4.1",
                            "title": "Secure configuration process",
                            "severity": "high",
                        }
                    ],
                },
                {
                    "type": "winget.package",
                    "id": "notepad++.notepad++",
                    "package_id": "Notepad++.Notepad++",
                },
            ]
        },
    }
    upsert = client.post("/api/v1/admin/policies", headers=admin_headers, json=payload)
    assert upsert.status_code == 409, upsert.text


def test_compliance_snapshot_job_endpoint(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "A")
    _mk_run(db, device=device, policy_id=policy.id, compliant_after=True)
    db.commit()

    create = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/compliance/jobs/snapshot",
        headers=admin_headers,
        json={"baseline_pack_id": str(policy.id), "per_page": 200},
    )
    assert create.status_code == 202, create.text
    body = create.json()
    assert body["status"] == "pending"
    process_pending_jobs(db, max_jobs=1)

    job = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/compliance/jobs/{body['job_id']}",
        headers=admin_headers,
    )
    assert job.status_code == 200, job.text
    job_body = job.json()
    assert job_body["status"] == "completed"
    snapshot = job_body["result_payload"]["snapshot"]
    assert snapshot["totals"]["devices_scanned"] == 1
    assert snapshot["control_summary"]

    listed = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/compliance/jobs",
        headers=admin_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["items"]


def test_compliance_monthly_export_job_endpoint(client, db, admin_headers):
    policy = _mk_baseline_policy(db)
    device = _mk_device(db, "B")
    _mk_run(db, device=device, policy_id=policy.id, compliant_after=False)
    db.commit()

    create = client.post(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/compliance/jobs/monthly-export",
        headers=admin_headers,
        json={
            "baseline_pack_id": str(policy.id),
            "month": "2026-02-01T00:00:00Z",
            "include_exceptions": True,
        },
    )
    assert create.status_code == 202, create.text
    body = create.json()
    assert body["status"] == "pending"
    process_pending_jobs(db, max_jobs=1)

    job = client.get(
        f"/api/v1/tenants/{DEFAULT_TENANT_ID}/compliance/jobs/{body['job_id']}",
        headers=admin_headers,
    )
    assert job.status_code == 200, job.text
    job_body = job.json()
    assert job_body["status"] == "completed"
    export_id = job_body["result_payload"]["export_id"]

    download = client.get(f"/api/v1/exports/{export_id}/download", headers=admin_headers)
    assert download.status_code == 200, download.text


def test_claim_next_pending_job_prefers_tenant_without_running_job(db) -> None:
    base = datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc)
    tenant_a = _mk_tenant(db, name="compliance-fairness-a")
    tenant_b = _mk_tenant(db, name="compliance-fairness-b")

    _mk_compliance_job(
        db,
        tenant_id=tenant_a.id,
        status=ComplianceJobStatus.running,
        created_at=base,
        started_at=base,
    )
    pending_a = _mk_compliance_job(
        db,
        tenant_id=tenant_a.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=1),
    )
    pending_b = _mk_compliance_job(
        db,
        tenant_id=tenant_b.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=2),
    )
    db.commit()

    claimed = claim_next_pending_job(db)

    assert claimed is not None
    assert claimed.id == pending_b.id
    db.refresh(pending_a)
    assert pending_a.status == ComplianceJobStatus.pending


def test_process_pending_jobs_round_robins_tenants_within_batch(db, monkeypatch) -> None:
    base = datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc)
    tenant_a = _mk_tenant(db, name="compliance-batch-a")
    tenant_b = _mk_tenant(db, name="compliance-batch-b")

    _mk_compliance_job(
        db,
        tenant_id=tenant_a.id,
        status=ComplianceJobStatus.pending,
        created_at=base,
    )
    _mk_compliance_job(
        db,
        tenant_id=tenant_a.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=1),
    )
    _mk_compliance_job(
        db,
        tenant_id=tenant_b.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=2),
    )
    db.commit()

    processed_tenant_ids: list[uuid.UUID] = []

    def _complete_job(db_session, job):
        processed_tenant_ids.append(job.tenant_id)
        job.status = ComplianceJobStatus.completed
        job.completed_at = utcnow()
        db_session.add(job)
        db_session.commit()
        db_session.refresh(job)
        return job

    monkeypatch.setattr(compliance_jobs, "process_claimed_job", _complete_job)

    processed = process_pending_jobs(db, max_jobs=2)

    assert processed == 2
    assert processed_tenant_ids == [tenant_a.id, tenant_b.id]


def test_process_pending_jobs_repeated_cycles_do_not_starve_quiet_tenants(db, monkeypatch) -> None:
    base = datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc)
    noisy_tenant = _mk_tenant(db, name="compliance-noisy")
    tenant_b = _mk_tenant(db, name="compliance-quiet-b")
    tenant_c = _mk_tenant(db, name="compliance-quiet-c")

    for minute in range(4):
        _mk_compliance_job(
            db,
            tenant_id=noisy_tenant.id,
            status=ComplianceJobStatus.pending,
            created_at=base.replace(minute=minute),
        )
    _mk_compliance_job(
        db,
        tenant_id=tenant_b.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=4),
    )
    _mk_compliance_job(
        db,
        tenant_id=tenant_c.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=5),
    )
    db.commit()

    processed_tenant_ids: list[uuid.UUID] = []

    def _complete_job(db_session, job):
        processed_tenant_ids.append(job.tenant_id)
        job.status = ComplianceJobStatus.completed
        job.completed_at = utcnow()
        db_session.add(job)
        db_session.commit()
        db_session.refresh(job)
        return job

    monkeypatch.setattr(compliance_jobs, "process_claimed_job", _complete_job)

    for _ in range(4):
        processed = process_pending_jobs(db, max_jobs=1)
        assert processed == 1

    assert processed_tenant_ids == [
        noisy_tenant.id,
        tenant_b.id,
        tenant_c.id,
        noisy_tenant.id,
    ]


def test_process_pending_jobs_falls_back_after_first_pass(db, monkeypatch) -> None:
    base = datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc)
    tenant_a = _mk_tenant(db, name="compliance-fallback-a")
    tenant_b = _mk_tenant(db, name="compliance-fallback-b")

    _mk_compliance_job(
        db,
        tenant_id=tenant_a.id,
        status=ComplianceJobStatus.pending,
        created_at=base,
    )
    _mk_compliance_job(
        db,
        tenant_id=tenant_a.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=1),
    )
    _mk_compliance_job(
        db,
        tenant_id=tenant_b.id,
        status=ComplianceJobStatus.pending,
        created_at=base.replace(minute=2),
    )
    db.commit()

    processed_tenant_ids: list[uuid.UUID] = []

    def _complete_job(db_session, job):
        processed_tenant_ids.append(job.tenant_id)
        job.status = ComplianceJobStatus.completed
        job.completed_at = utcnow()
        db_session.add(job)
        db_session.commit()
        db_session.refresh(job)
        return job

    monkeypatch.setattr(compliance_jobs, "process_claimed_job", _complete_job)

    processed = process_pending_jobs(db, max_jobs=3)

    assert processed == 3
    assert processed_tenant_ids == [tenant_a.id, tenant_b.id, tenant_a.id]
