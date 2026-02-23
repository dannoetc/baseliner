from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Select, desc, select, update
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    EvidenceExport,
    EvidenceExportStatus,
    Policy,
)
from baseliner_server.schemas.compliance import ComplianceJobResponse
from baseliner_server.services.compliance import (
    build_monthly_audit_pack,
    compute_compliance_snapshot,
    write_export_bundle,
)


def serialize_compliance_job(job: ComplianceJob) -> ComplianceJobResponse:
    return ComplianceJobResponse(
        job_id=str(job.id),
        tenant_id=str(job.tenant_id),
        job_type=getattr(job.job_type, "value", str(job.job_type)),
        status=getattr(job.status, "value", str(job.status)),
        requested_by=job.requested_by,
        request_payload=job.request_payload or {},
        result_payload=job.result_payload or {},
        error=job.error,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


def list_compliance_jobs_stmt(*, tenant_id: uuid.UUID) -> Select[tuple[ComplianceJob]]:
    return (
        select(ComplianceJob)
        .where(ComplianceJob.tenant_id == tenant_id)
        .order_by(desc(ComplianceJob.created_at))
    )


def enqueue_snapshot_job(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    requested_by: str,
    payload: dict[str, Any],
) -> ComplianceJob:
    job = ComplianceJob(
        tenant_id=tenant_id,
        job_type=ComplianceJobType.snapshot,
        status=ComplianceJobStatus.pending,
        requested_by=requested_by,
        request_payload=payload,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def enqueue_monthly_export_job(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    requested_by: str,
    payload: dict[str, Any],
) -> ComplianceJob:
    job = ComplianceJob(
        tenant_id=tenant_id,
        job_type=ComplianceJobType.monthly_export,
        status=ComplianceJobStatus.pending,
        requested_by=requested_by,
        request_payload=payload,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def enqueue_retry_job(db: Session, *, source_job: ComplianceJob) -> ComplianceJob:
    retry = ComplianceJob(
        tenant_id=source_job.tenant_id,
        job_type=source_job.job_type,
        status=ComplianceJobStatus.pending,
        requested_by=source_job.requested_by,
        request_payload=source_job.request_payload or {},
    )
    db.add(retry)
    db.commit()
    db.refresh(retry)
    return retry


def claim_next_pending_job(db: Session) -> ComplianceJob | None:
    candidate_id = db.scalar(
        select(ComplianceJob.id)
        .where(ComplianceJob.status == ComplianceJobStatus.pending)
        .order_by(ComplianceJob.created_at.asc())
        .limit(1)
    )
    if candidate_id is None:
        return None

    now = datetime.now(timezone.utc)
    claim_result = db.execute(
        update(ComplianceJob)
        .where(
            ComplianceJob.id == candidate_id,
            ComplianceJob.status == ComplianceJobStatus.pending,
        )
        .values(
            status=ComplianceJobStatus.running,
            started_at=now,
            completed_at=None,
            error=None,
        )
    )
    if int(claim_result.rowcount or 0) == 0:
        db.rollback()
        return None
    db.commit()
    return db.get(ComplianceJob, candidate_id)


def _run_snapshot_job(db: Session, job: ComplianceJob) -> None:
    payload = dict(job.request_payload or {})
    baseline_pack_id = uuid.UUID(str(payload["baseline_pack_id"]))
    as_of = payload.get("as_of")
    as_of_dt = datetime.fromisoformat(as_of) if isinstance(as_of, str) and as_of else None
    framework = payload.get("framework")
    severity = payload.get("severity")
    include_exceptions = bool(payload.get("include_exceptions", True))
    device_group = payload.get("device_group")
    parsed_group: uuid.UUID | None = None
    if isinstance(device_group, str) and device_group.strip():
        parsed_group = uuid.UUID(device_group.strip())
    device_ids_raw = payload.get("device_ids")
    parsed_device_ids: list[uuid.UUID] = []
    if isinstance(device_ids_raw, list):
        for item in device_ids_raw:
            if isinstance(item, str) and item.strip():
                parsed_device_ids.append(uuid.UUID(item.strip()))
    level = str(payload.get("level", "both"))
    page = int(payload.get("page", 1))
    per_page = int(payload.get("per_page", 50))

    snapshot = compute_compliance_snapshot(
        db,
        tenant_id=job.tenant_id,
        baseline_pack_id=baseline_pack_id,
        as_of=as_of_dt,
        framework=framework if isinstance(framework, str) and framework.strip() else None,
        severity=severity if isinstance(severity, str) and severity.strip() else None,
        include_exceptions=include_exceptions,
        device_ids=parsed_device_ids or None,
        device_group_id=parsed_group,
        level=level,
        page=page,
        per_page=per_page,
    )
    job.result_payload = {"snapshot": snapshot.model_dump(mode="json")}


def _run_export_job(db: Session, job: ComplianceJob) -> None:
    payload = dict(job.request_payload or {})
    baseline_pack_id = uuid.UUID(str(payload["baseline_pack_id"]))
    month = datetime.fromisoformat(str(payload["month"]))
    include_exceptions = bool(payload.get("include_exceptions", True))

    export = EvidenceExport(
        tenant_id=job.tenant_id,
        baseline_pack_id=baseline_pack_id,
        month_start=month.astimezone(timezone.utc).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        ),
        include_exceptions=include_exceptions,
        status=EvidenceExportStatus.running,
        requested_by=job.requested_by,
    )
    db.add(export)
    db.flush()
    bundle = build_monthly_audit_pack(
        db,
        tenant_id=job.tenant_id,
        baseline_pack_id=baseline_pack_id,
        month_start=month,
        include_exceptions=include_exceptions,
    )
    export.file_path = write_export_bundle(export_id=export.id, payload=bundle)
    export.status = EvidenceExportStatus.completed
    export.completed_at = datetime.now(timezone.utc)
    db.add(export)
    job.result_payload = {
        "export_id": str(export.id),
        "download_url": f"/api/v1/exports/{export.id}/download",
    }


def process_claimed_job(db: Session, job: ComplianceJob) -> ComplianceJob:
    try:
        if job.job_type == ComplianceJobType.snapshot:
            _run_snapshot_job(db, job)
        elif job.job_type == ComplianceJobType.monthly_export:
            _run_export_job(db, job)
        else:  # pragma: no cover - defensive
            raise RuntimeError(f"unsupported compliance job type: {job.job_type}")

        job.status = ComplianceJobStatus.completed
        job.completed_at = datetime.now(timezone.utc)
        job.error = None
        db.add(job)
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        job.status = ComplianceJobStatus.failed
        job.error = str(exc)
        job.completed_at = datetime.now(timezone.utc)
        db.add(job)
        db.commit()
        db.refresh(job)
        return job


def process_pending_jobs(db: Session, *, max_jobs: int = 1) -> int:
    processed = 0
    for _ in range(max(1, int(max_jobs))):
        job = claim_next_pending_job(db)
        if job is None:
            break
        process_claimed_job(db, job)
        processed += 1
    return processed


def ensure_baseline_pack_exists(
    db: Session, *, tenant_id: uuid.UUID, baseline_pack_id: uuid.UUID
) -> bool:
    policy = db.scalar(
        select(Policy.id).where(Policy.id == baseline_pack_id, Policy.tenant_id == tenant_id)
    )
    return policy is not None
