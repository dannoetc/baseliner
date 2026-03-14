from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Select, asc, case, desc, func, select, update
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    EvidenceExport,
    EvidenceExportStatus,
    Policy,
    Tenant,
)
from baseliner_server.schemas.compliance import ComplianceJobResponse
from baseliner_server.services.compliance import (
    build_monthly_audit_pack,
    compute_compliance_snapshot,
)
from baseliner_server.services.report_export_storage import get_report_export_storage

REPORTING_SNAPSHOT_REQUESTED_BY = "system:compliance-reports"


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


def _pending_job_heads_subquery(
    *,
    excluded_tenant_ids: set[uuid.UUID],
):
    tenant_ids = tuple(excluded_tenant_ids)
    pending_rows = select(
        ComplianceJob.id.label("id"),
        ComplianceJob.tenant_id.label("tenant_id"),
        ComplianceJob.created_at.label("created_at"),
        func.row_number()
        .over(
            partition_by=ComplianceJob.tenant_id,
            order_by=(ComplianceJob.created_at.asc(), ComplianceJob.id.asc()),
        )
        .label("tenant_rank"),
    ).where(ComplianceJob.status == ComplianceJobStatus.pending)
    if tenant_ids:
        pending_rows = pending_rows.where(ComplianceJob.tenant_id.not_in(tenant_ids))
    pending_rows = pending_rows.subquery()
    return (
        select(
            pending_rows.c.id,
            pending_rows.c.tenant_id,
            pending_rows.c.created_at,
        )
        .where(pending_rows.c.tenant_rank == 1)
        .subquery()
    )


def _tenant_last_served_subquery():
    return (
        select(
            ComplianceJob.tenant_id.label("tenant_id"),
            func.max(
                func.coalesce(
                    ComplianceJob.completed_at,
                    ComplianceJob.started_at,
                    ComplianceJob.created_at,
                )
            ).label("last_served_at"),
        )
        .where(ComplianceJob.status != ComplianceJobStatus.pending)
        .group_by(ComplianceJob.tenant_id)
        .subquery()
    )


def _running_job_tenants_subquery():
    return (
        select(ComplianceJob.tenant_id.label("tenant_id"))
        .where(ComplianceJob.status == ComplianceJobStatus.running)
        .distinct()
        .subquery()
    )


def _pending_job_candidate_stmt(
    *,
    excluded_tenant_ids: set[uuid.UUID],
    require_no_running_tenant: bool,
) -> Select[tuple[uuid.UUID]]:
    pending_head = _pending_job_heads_subquery(excluded_tenant_ids=excluded_tenant_ids)
    tenant_last_served = _tenant_last_served_subquery()
    stmt = (
        select(pending_head.c.id)
        .select_from(
            pending_head.outerjoin(
                tenant_last_served,
                tenant_last_served.c.tenant_id == pending_head.c.tenant_id,
            )
        )
        .order_by(
            case((tenant_last_served.c.last_served_at.is_(None), 0), else_=1),
            asc(tenant_last_served.c.last_served_at),
            asc(pending_head.c.created_at),
            asc(pending_head.c.id),
        )
        .limit(1)
    )
    if require_no_running_tenant:
        running_tenants = _running_job_tenants_subquery()
        stmt = stmt.outerjoin(
            running_tenants,
            running_tenants.c.tenant_id == pending_head.c.tenant_id,
        ).where(running_tenants.c.tenant_id.is_(None))
    return stmt


def _select_pending_job_candidate_id(
    db: Session,
    *,
    excluded_tenant_ids: set[uuid.UUID],
) -> uuid.UUID | None:
    for require_no_running_tenant in (True, False):
        candidate_id = db.scalar(
            _pending_job_candidate_stmt(
                excluded_tenant_ids=excluded_tenant_ids,
                require_no_running_tenant=require_no_running_tenant,
            )
        )
        if candidate_id is not None:
            return candidate_id
    return None


def claim_next_pending_job(
    db: Session,
    *,
    excluded_tenant_ids: set[uuid.UUID] | None = None,
) -> ComplianceJob | None:
    candidate_id = _select_pending_job_candidate_id(
        db,
        excluded_tenant_ids=excluded_tenant_ids or set(),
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
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.report_export_retention_days),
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
    filename = f"monthly-audit-pack-{export.id}.zip"
    stored = get_report_export_storage().store_export(
        export_id=export.id,
        tenant_id=job.tenant_id,
        report_type="monthly-audit",
        payload=bundle,
        filename=filename,
        content_type="application/zip",
    )
    export.storage_backend = stored.storage_backend
    export.object_key = stored.object_key
    export.file_path = stored.file_path
    export.content_type = stored.content_type
    export.file_size_bytes = stored.file_size_bytes
    export.checksum_sha256 = stored.checksum_sha256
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
    claimed_tenant_ids: set[uuid.UUID] = set()
    for _ in range(max(1, int(max_jobs))):
        job = claim_next_pending_job(db, excluded_tenant_ids=claimed_tenant_ids)
        if job is None and claimed_tenant_ids:
            claimed_tenant_ids.clear()
            job = claim_next_pending_job(db)
        if job is None:
            break
        claimed_tenant_ids.add(job.tenant_id)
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


def _is_baseline_pack_document(document: dict[str, Any] | None) -> bool:
    if not isinstance(document, dict):
        return False
    resources = document.get("resources")
    if not isinstance(resources, list):
        return False
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        controls = resource.get("controls")
        if isinstance(controls, list) and len(controls) > 0:
            return True
    return False


def _snapshot_day_as_of(snapshot_day: datetime) -> datetime:
    return snapshot_day.replace(hour=23, minute=59, second=59, microsecond=0, tzinfo=UTC)


def _snapshot_date_key(day: datetime) -> str:
    return day.date().isoformat()


def enqueue_reporting_snapshot_jobs_for_days(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    days: list[datetime],
    max_enqueues: int,
) -> int:
    if max_enqueues <= 0 or not days:
        return 0

    existing_jobs = db.scalars(
        select(ComplianceJob).where(
            ComplianceJob.tenant_id == tenant_id,
            ComplianceJob.job_type == ComplianceJobType.snapshot,
            ComplianceJob.requested_by == REPORTING_SNAPSHOT_REQUESTED_BY,
            ComplianceJob.status.in_(
                [
                    ComplianceJobStatus.pending,
                    ComplianceJobStatus.running,
                    ComplianceJobStatus.completed,
                ]
            ),
        )
    ).all()
    existing_keys: set[tuple[str, str]] = set()
    for job in existing_jobs:
        payload = dict(job.request_payload or {})
        baseline_id = str(payload.get("baseline_pack_id") or "").strip()
        snapshot_date = str(payload.get("reporting_snapshot_date") or "").strip()
        if baseline_id and snapshot_date:
            existing_keys.add((baseline_id, snapshot_date))

    enqueued = 0
    ordered_days = sorted({_snapshot_date_key(day): day for day in days}.values(), reverse=True)
    for day in ordered_days:
        day_key = _snapshot_date_key(day)
        key = (str(baseline_pack_id), day_key)
        if key in existing_keys:
            continue
        db.add(
            ComplianceJob(
                tenant_id=tenant_id,
                job_type=ComplianceJobType.snapshot,
                status=ComplianceJobStatus.pending,
                requested_by=REPORTING_SNAPSHOT_REQUESTED_BY,
                request_payload={
                    "baseline_pack_id": str(baseline_pack_id),
                    "as_of": _snapshot_day_as_of(day).isoformat(),
                    "include_exceptions": True,
                    "level": "both",
                    "page": 1,
                    "per_page": 100000,
                    "reporting_snapshot_date": day_key,
                },
            )
        )
        existing_keys.add(key)
        enqueued += 1
        if enqueued >= max_enqueues:
            break
    if enqueued > 0:
        db.commit()
    return enqueued


def enqueue_reporting_daily_snapshots(
    db: Session,
    *,
    backfill_days: int = 30,
    max_enqueues_per_cycle: int = 4,
) -> int:
    if max_enqueues_per_cycle <= 0:
        return 0
    today = datetime.now(tz=UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    days = max(1, min(int(backfill_days), 365))
    day_candidates = [today - timedelta(days=offset) for offset in range(days)]

    baseline_policies = [
        policy
        for policy in db.scalars(select(Policy).where(Policy.is_active.is_(True))).all()
        if _is_baseline_pack_document(policy.document)
    ]
    if not baseline_policies:
        return 0

    tenant_ids = {policy.tenant_id for policy in baseline_policies}
    known_tenants = {
        tenant.id for tenant in db.scalars(select(Tenant).where(Tenant.id.in_(tenant_ids))).all()
    }
    baseline_policies = [
        policy for policy in baseline_policies if policy.tenant_id in known_tenants
    ]

    existing_jobs = db.scalars(
        select(ComplianceJob).where(
            ComplianceJob.job_type == ComplianceJobType.snapshot,
            ComplianceJob.requested_by == REPORTING_SNAPSHOT_REQUESTED_BY,
            ComplianceJob.status.in_(
                [
                    ComplianceJobStatus.pending,
                    ComplianceJobStatus.running,
                    ComplianceJobStatus.completed,
                ]
            ),
        )
    ).all()
    existing_keys: set[tuple[uuid.UUID, str, str]] = set()
    for job in existing_jobs:
        payload = dict(job.request_payload or {})
        baseline_pack_id = str(payload.get("baseline_pack_id") or "").strip()
        snapshot_date = str(payload.get("reporting_snapshot_date") or "").strip()
        if baseline_pack_id and snapshot_date:
            existing_keys.add((job.tenant_id, baseline_pack_id, snapshot_date))

    enqueued = 0
    for day in day_candidates:
        day_key = _snapshot_date_key(day)
        for policy in baseline_policies:
            key = (policy.tenant_id, str(policy.id), day_key)
            if key in existing_keys:
                continue
            job = ComplianceJob(
                tenant_id=policy.tenant_id,
                job_type=ComplianceJobType.snapshot,
                status=ComplianceJobStatus.pending,
                requested_by=REPORTING_SNAPSHOT_REQUESTED_BY,
                request_payload={
                    "baseline_pack_id": str(policy.id),
                    "as_of": _snapshot_day_as_of(day).isoformat(),
                    "include_exceptions": True,
                    "level": "both",
                    "page": 1,
                    "per_page": 100000,
                    "reporting_snapshot_date": day_key,
                },
            )
            db.add(job)
            existing_keys.add(key)
            enqueued += 1
            if enqueued >= max_enqueues_per_cycle:
                db.commit()
                return enqueued
    if enqueued > 0:
        db.commit()
    return enqueued
