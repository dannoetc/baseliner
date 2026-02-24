from __future__ import annotations

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import ComplianceJob, ComplianceJobType, Policy
from baseliner_server.services.compliance_jobs import (
    REPORTING_SNAPSHOT_REQUESTED_BY,
    enqueue_reporting_daily_snapshots,
)


def test_reporting_snapshot_scheduler_enqueues_and_deduplicates(db):
    baseline = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="Baseline Policy",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "notepad++.notepad++",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "4.1",
                            "title": "Secure config",
                            "severity": "high",
                        }
                    ],
                }
            ]
        },
    )
    non_baseline = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="Regular Policy",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "google.chrome",
                }
            ]
        },
    )
    db.add(baseline)
    db.add(non_baseline)
    db.commit()

    first = enqueue_reporting_daily_snapshots(db, backfill_days=3, max_enqueues_per_cycle=20)
    assert first == 3

    jobs = (
        db.query(ComplianceJob).filter(ComplianceJob.job_type == ComplianceJobType.snapshot).all()
    )
    assert len(jobs) == 3
    assert all(job.requested_by == REPORTING_SNAPSHOT_REQUESTED_BY for job in jobs)
    assert all(job.request_payload.get("baseline_pack_id") == str(baseline.id) for job in jobs)
    assert all("reporting_snapshot_date" in (job.request_payload or {}) for job in jobs)

    second = enqueue_reporting_daily_snapshots(db, backfill_days=3, max_enqueues_per_cycle=20)
    assert second == 0


def test_reporting_snapshot_scheduler_respects_max_enqueues(db):
    baseline = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="Baseline Policy 2",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "notepad++.notepad++",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "4.2",
                            "title": "Secure config 2",
                            "severity": "medium",
                        }
                    ],
                }
            ]
        },
    )
    db.add(baseline)
    db.commit()

    enqueued = enqueue_reporting_daily_snapshots(db, backfill_days=10, max_enqueues_per_cycle=2)
    assert enqueued == 2
