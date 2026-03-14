from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi import Path as ApiPath
from sqlalchemy import desc, select
from starlette.responses import RedirectResponse

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    AdminScope,
    ComplianceException,
    ComplianceExceptionStatus,
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    ComplianceWaiverType,
    EvidenceExport,
    EvidenceExportStatus,
    Policy,
)
from baseliner_server.observability.metrics import record_report_request
from baseliner_server.schemas.compliance import (
    ComplianceExportJobCreateRequest,
    ComplianceJobListResponse,
    ComplianceJobResponse,
    ComplianceSnapshotJobCreateRequest,
    ComplianceSnapshotResponse,
    CreateExceptionRequest,
    ExceptionsListResponse,
    ExceptionSummary,
    ExportCreateRequest,
    ExportJobResponse,
)
from baseliner_server.schemas.compliance_reports import (
    ComplianceDevicePostureTrendResponse,
    ComplianceReportExportCreateRequest,
    ComplianceReportExportListResponse,
    ComplianceReportExportResponse,
    ComplianceScorecardResponse,
    ComplianceWaiverAgingResponse,
)
from baseliner_server.schemas.ops_reports import (
    EndpointIssueReportResponse,
    InventoryCoverageResponse,
    OpsDriftHotspotReportResponse,
    OpsDriftTrendResponse,
    OpsEndpointInstabilityReportResponse,
    OpsEndpointInstabilityTimelineResponse,
    OpsSoftwareFailureDetailResponse,
    OpsSoftwareFailureReportResponse,
)
from baseliner_server.schemas.proof_of_control import (
    ExposureWindowListResponse,
    ProofExportCreateRequest,
    ProofRecordDetail,
    ProofRecordListResponse,
)
from baseliner_server.schemas.report_presets import (
    ReportPresetCreateRequest,
    ReportPresetListResponse,
    ReportPresetResponse,
    ReportPresetUpdateRequest,
)
from baseliner_server.schemas.report_summary import (
    ReportRefreshAcceptedResponse,
    ReportRefreshRequest,
    ReportsDashboardSummaryResponse,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.compliance import (
    build_monthly_audit_pack,
    compute_compliance_snapshot,
)
from baseliner_server.services.compliance_jobs import (
    enqueue_monthly_export_job,
    enqueue_retry_job,
    enqueue_snapshot_job,
    ensure_baseline_pack_exists,
    list_compliance_jobs_stmt,
    serialize_compliance_job,
)
from baseliner_server.services.compliance_reports import (
    build_compliance_scorecard,
    build_device_posture_trend,
    build_waiver_aging,
    create_compliance_report_export,
    list_compliance_report_exports,
)
from baseliner_server.services.ops_reports import (
    build_drift_hotspot_trend_report,
    build_drift_hotspots_report,
    build_endpoint_instability_report,
    build_endpoint_instability_timeline_report,
    build_endpoints_with_issues_report,
    build_inventory_coverage_report,
    build_software_failure_details_report,
    build_software_failures_report,
)
from baseliner_server.services.proof_of_control import (
    create_proof_export,
    get_proof_record,
    list_exposure_windows,
    list_proof_exports,
    list_proof_records,
)
from baseliner_server.services.report_cache import (
    build_report_cache_key,
    get_cached_report,
    get_or_materialize_report,
)
from baseliner_server.services.report_export_storage import get_report_export_storage
from baseliner_server.services.report_materialization import (
    build_empty_report_placeholder,
    canonical_report_filters,
    materialize_report_family,
    materialize_report_family_in_new_session,
)
from baseliner_server.services.report_presets import (
    create_report_preset,
    delete_report_preset,
    list_report_presets,
    update_report_preset,
)

router = APIRouter(tags=["compliance"])


def _require_tenant_match(path_tenant_id: uuid.UUID, tenant: TenantContext) -> None:
    if path_tenant_id != tenant.id:
        raise HTTPException(status_code=403, detail="Tenant mismatch")


def _normalize_as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _finalize_report_response(
    response: Response, report: object, *, family: str, start: float
) -> None:
    snapshot_source = getattr(report, "snapshot_source", None) or "unknown"
    freshness_state = getattr(report, "freshness_state", None) or "unknown"
    data_as_of = getattr(report, "data_as_of", None)
    response.headers["X-Baseliner-Report-Source"] = str(snapshot_source)
    response.headers["X-Baseliner-Report-Freshness"] = str(freshness_state)
    if data_as_of is not None:
        normalized_as_of = _normalize_as_utc(data_as_of)
        if normalized_as_of is not None:
            response.headers["X-Baseliner-Data-As-Of"] = normalized_as_of.isoformat()
    record_report_request(
        family=family,
        source=str(snapshot_source),
        freshness_state=str(freshness_state),
        duration_seconds=time.perf_counter() - start,
        outcome="success",
    )


def _schedule_report_refresh(
    background_tasks: BackgroundTasks,
    *,
    db: TenantScopedSession | None,
    tenant_id: uuid.UUID,
    family: str,
    filters: dict,
) -> None:
    filters = canonical_report_filters(family=family, filters=filters)
    if settings.env.lower() in {"dev", "development", "test", "ci", "local"} and db is not None:
        materialize_report_family(db, tenant_id=tenant_id, family=family, filters=filters)
        return
    background_tasks.add_task(
        materialize_report_family_in_new_session,
        tenant_id=tenant_id,
        family=family,
        filters=filters,
    )


def _to_exception_summary(exc: ComplianceException) -> ExceptionSummary:
    return ExceptionSummary(
        exception_id=str(exc.id),
        tenant_id=str(exc.tenant_id),
        baseline_pack_id=str(exc.baseline_pack_id),
        framework=exc.framework,
        control_id=exc.control_id,
        device_id=str(exc.device_id) if exc.device_id else None,
        all_devices=bool(exc.all_devices),
        resource_type=exc.resource_type,
        resource_id=exc.resource_id,
        status=getattr(exc.status, "value", str(exc.status)),
        waiver_type=getattr(exc.waiver_type, "value", str(exc.waiver_type)),
        created_by=exc.created_by,
        approved_by=exc.approved_by,
        reason=exc.reason,
        attachments=[str(x) for x in (exc.attachments or [])],
        created_at=exc.created_at,
        approved_at=exc.approved_at,
        expires_at=exc.expires_at,
        revoked_at=exc.revoked_at,
    )


def _build_export_download_response(export: EvidenceExport, *, filename: str) -> Response:
    if export.status != EvidenceExportStatus.completed:
        raise HTTPException(status_code=409, detail="Export not ready")
    expires_at = _normalize_as_utc(export.expires_at)
    if expires_at is not None and expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Export artifact has expired")
    content_type = export.content_type or "application/zip"
    if export.object_key:
        try:
            signed_url = get_report_export_storage().download_url(
                object_key=export.object_key,
                filename=filename,
                content_type=content_type,
                ttl_seconds=settings.report_export_presign_ttl_seconds,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail=f"Unable to create export download URL: {exc}"
            ) from exc
        return RedirectResponse(url=signed_url, status_code=302)
    if export.file_path:
        path = Path(export.file_path)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Export bundle not found")
        headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
        return Response(content=path.read_bytes(), media_type=content_type, headers=headers)
    raise HTTPException(status_code=404, detail="Export bundle not found")


@router.get(
    "/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/compliance-snapshot",
    response_model=ComplianceSnapshotResponse,
    dependencies=[Depends(require_admin)],
)
def get_compliance_snapshot(
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    as_of: datetime | None = Query(default=None),
    framework: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    include_exceptions: bool = Query(default=True),
    device_group: str | None = Query(default=None),
    device_ids: str | None = Query(default=None),
    level: str = Query(default="both", pattern="^(control|device|both)$"),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=50, ge=1, le=500),
) -> ComplianceSnapshotResponse:
    _require_tenant_match(tenant_id, tenant)
    parsed_device_ids: list[uuid.UUID] | None = None
    if device_ids:
        parsed_device_ids = []
        for raw in device_ids.split(","):
            raw = raw.strip()
            if not raw:
                continue
            try:
                parsed_device_ids.append(uuid.UUID(raw))
            except Exception as exc:  # pragma: no cover - defensive
                raise HTTPException(
                    status_code=400, detail=f"Invalid device_ids value: {raw}"
                ) from exc
    parsed_group_id: uuid.UUID | None = None
    if device_group:
        try:
            parsed_group_id = uuid.UUID(device_group)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid device_group") from exc

    try:
        return compute_compliance_snapshot(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=baseline_pack_id,
            as_of=as_of,
            framework=framework,
            severity=severity,
            include_exceptions=include_exceptions,
            device_ids=parsed_device_ids,
            device_group_id=parsed_group_id,
            level=level,
            page=page,
            per_page=per_page,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions",
    response_model=ExceptionSummary,
)
def create_exception(
    request: Request,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    payload: CreateExceptionRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ExceptionSummary:
    _require_tenant_match(tenant_id, tenant)
    policy = db.scalar(
        select(Policy.id).where(Policy.id == baseline_pack_id, Policy.tenant_id == tenant.id)
    )
    if policy is None:
        raise HTTPException(status_code=404, detail="Baseline pack not found")

    if payload.all_devices and payload.device_id is not None:
        raise HTTPException(status_code=400, detail="device_id must be null when all_devices=true")

    exc = ComplianceException(
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        framework=payload.framework.strip(),
        control_id=payload.control_id.strip(),
        device_id=uuid.UUID(payload.device_id) if payload.device_id else None,
        all_devices=payload.all_devices,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        status=ComplianceExceptionStatus.pending,
        waiver_type=ComplianceWaiverType(payload.waiver_type),
        reason=payload.reason,
        attachments=[str(x) for x in payload.attachments],
        created_by=admin_actor,
        expires_at=payload.expires_at,
    )
    db.add(exc)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="exception.requested",
        target_type="compliance_exception",
        target_id=str(exc.id),
        data={
            "baseline_pack_id": str(baseline_pack_id),
            "framework": payload.framework,
            "control_id": payload.control_id,
        },
    )
    db.commit()
    db.refresh(exc)
    return _to_exception_summary(exc)


@router.get(
    "/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions",
    response_model=ExceptionsListResponse,
    dependencies=[Depends(require_admin)],
)
def list_exceptions(
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ExceptionsListResponse:
    _require_tenant_match(tenant_id, tenant)
    stmt = select(ComplianceException).where(
        ComplianceException.tenant_id == tenant.id,
        ComplianceException.baseline_pack_id == baseline_pack_id,
    )
    if status_filter:
        try:
            status_enum = ComplianceExceptionStatus(status_filter)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid status") from exc
        stmt = stmt.where(ComplianceException.status == status_enum)

    all_rows = list(db.scalars(stmt.order_by(desc(ComplianceException.created_at))).all())
    rows = all_rows[offset : offset + limit]
    return ExceptionsListResponse(
        items=[_to_exception_summary(x) for x in rows],
        total=len(all_rows),
        limit=limit,
        offset=offset,
    )


@router.post(
    "/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions/{exception_id}/approve",
    response_model=ExceptionSummary,
)
def approve_exception(
    request: Request,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    exception_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ExceptionSummary:
    _require_tenant_match(tenant_id, tenant)
    exc = db.scalar(
        select(ComplianceException).where(
            ComplianceException.id == exception_id,
            ComplianceException.tenant_id == tenant.id,
            ComplianceException.baseline_pack_id == baseline_pack_id,
        )
    )
    if exc is None:
        raise HTTPException(status_code=404, detail="Exception not found")
    exc.status = ComplianceExceptionStatus.approved
    exc.approved_by = admin_actor
    exc.approved_at = datetime.now(timezone.utc)
    db.add(exc)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="exception.approved",
        target_type="compliance_exception",
        target_id=str(exc.id),
        data={"baseline_pack_id": str(baseline_pack_id)},
    )
    db.commit()
    db.refresh(exc)
    return _to_exception_summary(exc)


@router.post(
    "/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exceptions/{exception_id}/revoke",
    response_model=ExceptionSummary,
)
def revoke_exception(
    request: Request,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    exception_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ExceptionSummary:
    _require_tenant_match(tenant_id, tenant)
    exc = db.scalar(
        select(ComplianceException).where(
            ComplianceException.id == exception_id,
            ComplianceException.tenant_id == tenant.id,
            ComplianceException.baseline_pack_id == baseline_pack_id,
        )
    )
    if exc is None:
        raise HTTPException(status_code=404, detail="Exception not found")
    exc.status = ComplianceExceptionStatus.revoked
    exc.revoked_at = datetime.now(timezone.utc)
    db.add(exc)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="exception.revoked",
        target_type="compliance_exception",
        target_id=str(exc.id),
        data={"baseline_pack_id": str(baseline_pack_id)},
    )
    db.commit()
    db.refresh(exc)
    return _to_exception_summary(exc)


@router.post(
    "/tenants/{tenant_id}/baseline-packs/{baseline_pack_id}/exports",
    response_model=ExportJobResponse,
)
def create_export(
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    payload: ExportCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ExportJobResponse:
    _require_tenant_match(tenant_id, tenant)
    policy = db.scalar(
        select(Policy.id).where(Policy.id == baseline_pack_id, Policy.tenant_id == tenant.id)
    )
    if policy is None:
        raise HTTPException(status_code=404, detail="Baseline pack not found")

    month = payload.month.astimezone(timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    export = EvidenceExport(
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        month_start=month,
        include_exceptions=payload.include_exceptions,
        status=EvidenceExportStatus.pending,
        requested_by=admin_actor,
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.report_export_retention_days),
    )
    db.add(export)
    db.commit()
    db.refresh(export)

    export.status = EvidenceExportStatus.running
    db.add(export)
    db.commit()
    try:
        bundle = build_monthly_audit_pack(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=baseline_pack_id,
            month_start=month,
            include_exceptions=payload.include_exceptions,
        )
        filename = f"monthly-audit-pack-{export.id}.zip"
        stored = get_report_export_storage().store_export(
            export_id=export.id,
            tenant_id=tenant.id,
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
        export.error = None
        db.add(export)
        db.commit()
    except Exception as exc:
        export.status = EvidenceExportStatus.failed
        export.error = str(exc)
        db.add(export)
        db.commit()
        raise

    return ExportJobResponse(
        export_id=str(export.id),
        status=getattr(export.status, "value", str(export.status)),
        download_url=f"/api/v1/exports/{export.id}/download",
        error=export.error,
    )


@router.post(
    "/tenants/{tenant_id}/compliance/jobs/snapshot",
    response_model=ComplianceJobResponse,
    status_code=202,
)
def create_snapshot_job(
    tenant_id: uuid.UUID,
    payload: ComplianceSnapshotJobCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ComplianceJobResponse:
    _require_tenant_match(tenant_id, tenant)
    baseline_pack_id = uuid.UUID(payload.baseline_pack_id)
    if not ensure_baseline_pack_exists(db, tenant_id=tenant.id, baseline_pack_id=baseline_pack_id):
        raise HTTPException(status_code=404, detail="Baseline pack not found")
    job = enqueue_snapshot_job(
        db,
        tenant_id=tenant.id,
        requested_by=admin_actor,
        payload={
            "baseline_pack_id": payload.baseline_pack_id,
            "as_of": payload.as_of.isoformat() if payload.as_of else None,
            "framework": payload.framework,
            "severity": payload.severity,
            "include_exceptions": payload.include_exceptions,
            "device_group": payload.device_group,
            "device_ids": payload.device_ids,
            "level": payload.level,
            "page": payload.page,
            "per_page": payload.per_page,
        },
    )
    return serialize_compliance_job(job)


@router.post(
    "/tenants/{tenant_id}/compliance/jobs/monthly-export",
    response_model=ComplianceJobResponse,
    status_code=202,
)
def create_monthly_export_job(
    tenant_id: uuid.UUID,
    payload: ComplianceExportJobCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ComplianceJobResponse:
    _require_tenant_match(tenant_id, tenant)
    baseline_pack_id = uuid.UUID(payload.baseline_pack_id)
    if not ensure_baseline_pack_exists(db, tenant_id=tenant.id, baseline_pack_id=baseline_pack_id):
        raise HTTPException(status_code=404, detail="Baseline pack not found")
    job = enqueue_monthly_export_job(
        db,
        tenant_id=tenant.id,
        requested_by=admin_actor,
        payload={
            "baseline_pack_id": payload.baseline_pack_id,
            "month": payload.month.isoformat(),
            "include_exceptions": payload.include_exceptions,
        },
    )
    return serialize_compliance_job(job)


@router.get(
    "/tenants/{tenant_id}/compliance/jobs",
    response_model=ComplianceJobListResponse,
    dependencies=[Depends(require_admin)],
)
def list_compliance_jobs(
    tenant_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    status_filter: str | None = Query(default=None, alias="status"),
    job_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ComplianceJobListResponse:
    _require_tenant_match(tenant_id, tenant)
    stmt = list_compliance_jobs_stmt(tenant_id=tenant.id)
    if status_filter:
        try:
            status_enum = ComplianceJobStatus(status_filter.strip().lower())
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid status") from exc
        stmt = stmt.where(ComplianceJob.status == status_enum)
    if job_type:
        try:
            type_enum = ComplianceJobType(job_type.strip().lower())
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid job_type") from exc
        stmt = stmt.where(ComplianceJob.job_type == type_enum)
    rows_all = list(db.scalars(stmt).all())
    rows = rows_all[offset : offset + limit]
    return ComplianceJobListResponse(
        items=[serialize_compliance_job(row) for row in rows],
        total=len(rows_all),
        limit=limit,
        offset=offset,
    )


@router.get(
    "/tenants/{tenant_id}/compliance/jobs/{job_id}",
    response_model=ComplianceJobResponse,
    dependencies=[Depends(require_admin)],
)
def get_compliance_job(
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ComplianceJobResponse:
    _require_tenant_match(tenant_id, tenant)
    job = db.scalar(
        select(ComplianceJob).where(
            ComplianceJob.id == job_id, ComplianceJob.tenant_id == tenant.id
        )
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Compliance job not found")
    return serialize_compliance_job(job)


@router.post(
    "/tenants/{tenant_id}/compliance/jobs/{job_id}/retry",
    response_model=ComplianceJobResponse,
    status_code=202,
)
def retry_compliance_job(
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ComplianceJobResponse:
    _require_tenant_match(tenant_id, tenant)
    job = db.scalar(
        select(ComplianceJob).where(
            ComplianceJob.id == job_id, ComplianceJob.tenant_id == tenant.id
        )
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Compliance job not found")
    if job.status not in {ComplianceJobStatus.failed, ComplianceJobStatus.completed}:
        raise HTTPException(status_code=409, detail="Compliance job is not retryable")
    retry_job = enqueue_retry_job(db, source_job=job)
    return serialize_compliance_job(retry_job)


@router.get(
    "/tenants/{tenant_id}/reports/compliance/scorecard",
    response_model=ComplianceScorecardResponse,
    dependencies=[Depends(require_admin)],
)
def get_compliance_scorecard(
    tenant_id: uuid.UUID,
    response: Response,
    baseline_pack_id: uuid.UUID = Query(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    framework: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    include_exceptions: bool = Query(default=True),
) -> ComplianceScorecardResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    try:
        report = build_compliance_scorecard(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=baseline_pack_id,
            framework=framework,
            severity=severity,
            include_exceptions=include_exceptions,
        )
        _finalize_report_response(response, report, family="compliance_scorecard", start=start)
        return report
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/tenants/{tenant_id}/reports/compliance/device-posture-trend",
    response_model=ComplianceDevicePostureTrendResponse,
    dependencies=[Depends(require_admin)],
)
def get_compliance_device_posture_trend(
    tenant_id: uuid.UUID,
    response: Response,
    baseline_pack_id: uuid.UUID = Query(...),
    window_days: int = Query(default=30, ge=1, le=365),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    framework: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    include_exceptions: bool = Query(default=True),
) -> ComplianceDevicePostureTrendResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    try:
        report = build_device_posture_trend(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=baseline_pack_id,
            window_days=window_days,
            framework=framework,
            severity=severity,
            include_exceptions=include_exceptions,
        )
        _finalize_report_response(
            response, report, family="compliance_device_posture_trend", start=start
        )
        return report
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/tenants/{tenant_id}/reports/compliance/waiver-aging",
    response_model=ComplianceWaiverAgingResponse,
    dependencies=[Depends(require_admin)],
)
def get_compliance_waiver_aging(
    tenant_id: uuid.UUID,
    response: Response,
    baseline_pack_id: uuid.UUID = Query(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ComplianceWaiverAgingResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    try:
        report = build_waiver_aging(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=baseline_pack_id,
        )
        _finalize_report_response(response, report, family="compliance_waiver_aging", start=start)
        return report
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/tenants/{tenant_id}/reports/ops/software-failures",
    response_model=OpsSoftwareFailureReportResponse,
    dependencies=[Depends(require_admin)],
)
def get_ops_software_failures_report(
    tenant_id: uuid.UUID,
    response: Response,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> OpsSoftwareFailureReportResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = build_software_failures_report(
        db,
        tenant_id=tenant.id,
        window_days=window_days,
        limit=limit,
        offset=offset,
    )
    _finalize_report_response(response, report, family="ops_software_failures", start=start)
    return report


@router.get(
    "/tenants/{tenant_id}/reports/ops/drift-hotspots",
    response_model=OpsDriftHotspotReportResponse,
    dependencies=[Depends(require_admin)],
)
def get_ops_drift_hotspots_report(
    tenant_id: uuid.UUID,
    response: Response,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> OpsDriftHotspotReportResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = build_drift_hotspots_report(
        db,
        tenant_id=tenant.id,
        window_days=window_days,
        limit=limit,
        offset=offset,
    )
    _finalize_report_response(response, report, family="ops_drift_hotspots", start=start)
    return report


@router.get(
    "/tenants/{tenant_id}/reports/ops/endpoint-instability",
    response_model=OpsEndpointInstabilityReportResponse,
    dependencies=[Depends(require_admin)],
)
def get_ops_endpoint_instability_report(
    tenant_id: uuid.UUID,
    response: Response,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> OpsEndpointInstabilityReportResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = get_or_materialize_report(
        db,
        tenant_id=tenant.id,
        family="ops_endpoint_instability",
        filters={"window_days": window_days, "limit": limit, "offset": offset},
        response_model=OpsEndpointInstabilityReportResponse,
        build=lambda: build_endpoint_instability_report(
            db,
            tenant_id=tenant.id,
            window_days=window_days,
            limit=limit,
            offset=offset,
        ),
    )
    _finalize_report_response(response, report, family="ops_endpoint_instability", start=start)
    return report


@router.get(
    "/tenants/{tenant_id}/reports/ops/software-failures/details",
    response_model=OpsSoftwareFailureDetailResponse,
    dependencies=[Depends(require_admin)],
)
def get_ops_software_failure_details_report(
    tenant_id: uuid.UUID,
    response: Response,
    resource_type: str = Query(..., min_length=1, max_length=120),
    resource_id: str = Query(..., min_length=1, max_length=255),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> OpsSoftwareFailureDetailResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = get_or_materialize_report(
        db,
        tenant_id=tenant.id,
        family="ops_software_failure_details",
        filters={
            "resource_type": resource_type,
            "resource_id": resource_id,
            "window_days": window_days,
            "limit": limit,
            "offset": offset,
        },
        response_model=OpsSoftwareFailureDetailResponse,
        build=lambda: build_software_failure_details_report(
            db,
            tenant_id=tenant.id,
            resource_type=resource_type,
            resource_id=resource_id,
            window_days=window_days,
            limit=limit,
            offset=offset,
        ),
    )
    _finalize_report_response(response, report, family="ops_software_failure_details", start=start)
    return report


@router.get(
    "/tenants/{tenant_id}/reports/ops/drift-hotspots/trend",
    response_model=OpsDriftTrendResponse,
    dependencies=[Depends(require_admin)],
)
def get_ops_drift_hotspot_trend_report(
    tenant_id: uuid.UUID,
    response: Response,
    resource_type: str = Query(..., min_length=1, max_length=120),
    resource_id: str = Query(..., min_length=1, max_length=255),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
) -> OpsDriftTrendResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = get_or_materialize_report(
        db,
        tenant_id=tenant.id,
        family="ops_drift_hotspot_trend",
        filters={
            "resource_type": resource_type,
            "resource_id": resource_id,
            "window_days": window_days,
        },
        response_model=OpsDriftTrendResponse,
        build=lambda: build_drift_hotspot_trend_report(
            db,
            tenant_id=tenant.id,
            resource_type=resource_type,
            resource_id=resource_id,
            window_days=window_days,
        ),
    )
    _finalize_report_response(response, report, family="ops_drift_hotspot_trend", start=start)
    return report


@router.get(
    "/tenants/{tenant_id}/reports/ops/endpoint-instability/timeline",
    response_model=OpsEndpointInstabilityTimelineResponse,
    dependencies=[Depends(require_admin)],
)
def get_ops_endpoint_instability_timeline_report(
    tenant_id: uuid.UUID,
    response: Response,
    device_id: uuid.UUID = Query(...),
    bucket: str = Query(default="day", pattern="^(day|week)$"),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
) -> OpsEndpointInstabilityTimelineResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = get_or_materialize_report(
        db,
        tenant_id=tenant.id,
        family="ops_endpoint_instability_timeline",
        filters={"device_id": str(device_id), "window_days": window_days, "bucket": bucket},
        response_model=OpsEndpointInstabilityTimelineResponse,
        build=lambda: build_endpoint_instability_timeline_report(
            db,
            tenant_id=tenant.id,
            device_id=device_id,
            window_days=window_days,
            bucket=bucket,
        ),
    )
    _finalize_report_response(
        response, report, family="ops_endpoint_instability_timeline", start=start
    )
    return report


@router.get(
    "/tenants/{tenant_id}/reports/inventory/coverage",
    response_model=InventoryCoverageResponse,
    dependencies=[Depends(require_admin)],
)
def get_inventory_coverage_report(
    tenant_id: uuid.UUID,
    response: Response,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
) -> InventoryCoverageResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = build_inventory_coverage_report(
        db,
        tenant_id=tenant.id,
        window_days=window_days,
    )
    _finalize_report_response(response, report, family="inventory_coverage", start=start)
    return report


@router.get(
    "/tenants/{tenant_id}/reports/inventory/endpoints-with-issues",
    response_model=EndpointIssueReportResponse,
    dependencies=[Depends(require_admin)],
)
def get_endpoints_with_issues_report(
    tenant_id: uuid.UUID,
    response: Response,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> EndpointIssueReportResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()
    report = get_or_materialize_report(
        db,
        tenant_id=tenant.id,
        family="inventory_endpoints_with_issues",
        filters={"window_days": window_days, "limit": limit, "offset": offset},
        response_model=EndpointIssueReportResponse,
        build=lambda: build_endpoints_with_issues_report(
            db,
            tenant_id=tenant.id,
            window_days=window_days,
            limit=limit,
            offset=offset,
        ),
    )
    _finalize_report_response(
        response, report, family="inventory_endpoints_with_issues", start=start
    )
    return report


@router.post(
    "/tenants/{tenant_id}/reports/cache/refresh",
    response_model=ReportRefreshAcceptedResponse,
    status_code=202,
)
def refresh_report_cache(
    tenant_id: uuid.UUID,
    payload: ReportRefreshRequest,
    background_tasks: BackgroundTasks,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _db: TenantScopedSession = Depends(get_scoped_session),
    _admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ReportRefreshAcceptedResponse:
    _require_tenant_match(tenant_id, tenant)
    scheduled: list[str] = []
    for family in payload.families:
        filters = {
            "window_days": payload.window_days,
            "baseline_pack_id": payload.baseline_pack_id,
            "framework": payload.framework,
            "severity": payload.severity,
            "include_exceptions": payload.include_exceptions,
            "limit": payload.limit,
            "offset": payload.offset,
            "resource_type": payload.resource_type,
            "resource_id": payload.resource_id,
            "device_id": payload.device_id,
            "bucket": payload.bucket,
        }
        _schedule_report_refresh(
            background_tasks,
            db=_db,
            tenant_id=tenant.id,
            family=family,
            filters=filters,
        )
        scheduled.append(family)
    return ReportRefreshAcceptedResponse(scheduled_families=scheduled)


@router.get(
    "/tenants/{tenant_id}/reports/summary",
    response_model=ReportsDashboardSummaryResponse,
    dependencies=[Depends(require_admin)],
)
def get_reports_dashboard_summary(
    tenant_id: uuid.UUID,
    response: Response,
    background_tasks: BackgroundTasks,
    baseline_pack_id: uuid.UUID | None = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    framework: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    include_exceptions: bool = Query(default=True),
) -> ReportsDashboardSummaryResponse:
    _require_tenant_match(tenant_id, tenant)
    start = time.perf_counter()

    software_failures = build_software_failures_report(
        db,
        tenant_id=tenant.id,
        window_days=window_days,
        limit=10,
        offset=0,
    )
    drift_hotspots = build_drift_hotspots_report(
        db,
        tenant_id=tenant.id,
        window_days=window_days,
        limit=10,
        offset=0,
    )
    inventory_coverage = build_inventory_coverage_report(
        db,
        tenant_id=tenant.id,
        window_days=window_days,
    )

    endpoint_filters = {"window_days": window_days, "limit": 10, "offset": 0}
    endpoint_instability = get_cached_report(
        db,
        tenant_id=tenant.id,
        family="ops_endpoint_instability",
        report_key=build_report_cache_key(
            family="ops_endpoint_instability", filters=endpoint_filters
        ),
        response_model=OpsEndpointInstabilityReportResponse,
    )
    if endpoint_instability is None:
        _schedule_report_refresh(
            background_tasks,
            db=db,
            tenant_id=tenant.id,
            family="ops_endpoint_instability",
            filters=endpoint_filters,
        )
        endpoint_instability = build_empty_report_placeholder(
            family="ops_endpoint_instability", filters=endpoint_filters
        )

    issue_filters = {"window_days": window_days, "limit": 10, "offset": 0}
    endpoints_with_issues = get_cached_report(
        db,
        tenant_id=tenant.id,
        family="inventory_endpoints_with_issues",
        report_key=build_report_cache_key(
            family="inventory_endpoints_with_issues", filters=issue_filters
        ),
        response_model=EndpointIssueReportResponse,
    )
    if endpoints_with_issues is None:
        _schedule_report_refresh(
            background_tasks,
            db=db,
            tenant_id=tenant.id,
            family="inventory_endpoints_with_issues",
            filters=issue_filters,
        )
        endpoints_with_issues = build_empty_report_placeholder(
            family="inventory_endpoints_with_issues", filters=issue_filters
        )

    scorecard = None
    trend = None
    waiver_aging = None
    if baseline_pack_id is not None:
        compliance_filters = {
            "baseline_pack_id": str(baseline_pack_id),
            "window_days": window_days,
            "framework": framework,
            "severity": severity,
            "include_exceptions": include_exceptions,
        }
        scorecard = get_cached_report(
            db,
            tenant_id=tenant.id,
            family="compliance_scorecard",
            report_key=build_report_cache_key(
                family="compliance_scorecard", filters=compliance_filters
            ),
            response_model=ComplianceScorecardResponse,
        )
        if scorecard is None:
            _schedule_report_refresh(
                background_tasks,
                db=db,
                tenant_id=tenant.id,
                family="compliance_scorecard",
                filters=compliance_filters,
            )
            scorecard = build_empty_report_placeholder(
                family="compliance_scorecard", filters=compliance_filters
            )

        trend = get_cached_report(
            db,
            tenant_id=tenant.id,
            family="compliance_device_posture_trend",
            report_key=build_report_cache_key(
                family="compliance_device_posture_trend", filters=compliance_filters
            ),
            response_model=ComplianceDevicePostureTrendResponse,
        )
        if trend is None:
            _schedule_report_refresh(
                background_tasks,
                db=db,
                tenant_id=tenant.id,
                family="compliance_device_posture_trend",
                filters=compliance_filters,
            )
            trend = build_empty_report_placeholder(
                family="compliance_device_posture_trend", filters=compliance_filters
            )

        waiver_aging = build_waiver_aging(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=baseline_pack_id,
        )

    latest_export = None
    export_list = list_compliance_report_exports(
        db,
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        limit=1,
        offset=0,
    )
    if export_list.items:
        latest_export = export_list.items[0]

    summary = ReportsDashboardSummaryResponse(
        generated_at=datetime.now(timezone.utc),
        data_as_of=datetime.now(timezone.utc),
        freshness_state=(
            "building"
            if (
                getattr(endpoint_instability, "freshness_state", "fresh") == "building"
                or getattr(endpoints_with_issues, "freshness_state", "fresh") == "building"
                or getattr(scorecard, "freshness_state", "fresh") == "building"
                or getattr(trend, "freshness_state", "fresh") == "building"
            )
            else "fresh"
        ),
        snapshot_source="live_fallback",
        window_days=window_days,
        software_failures=software_failures,
        drift_hotspots=drift_hotspots,
        endpoint_instability=endpoint_instability,
        inventory_coverage=inventory_coverage,
        endpoints_with_issues=endpoints_with_issues,
        scorecard=scorecard,
        device_posture_trend=trend,
        waiver_aging=waiver_aging,
        latest_export=latest_export,
    )
    _finalize_report_response(response, summary, family="reports_summary", start=start)
    return summary


@router.get(
    "/tenants/{tenant_id}/proof-of-control/records",
    response_model=ProofRecordListResponse,
    dependencies=[Depends(require_admin)],
)
def get_proof_of_control_records(
    tenant_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    baseline_pack_id: uuid.UUID | None = Query(default=None),
    framework: str | None = Query(default=None),
    device_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    materialize: bool = Query(default=False),
) -> ProofRecordListResponse:
    _require_tenant_match(tenant_id, tenant)
    return list_proof_records(
        db,
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        device_id=device_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
        materialize=materialize,
    )


@router.get(
    "/tenants/{tenant_id}/proof-of-control/windows",
    response_model=ExposureWindowListResponse,
    dependencies=[Depends(require_admin)],
)
def get_proof_of_control_windows(
    tenant_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    baseline_pack_id: uuid.UUID | None = Query(default=None),
    framework: str | None = Query(default=None),
    device_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    materialize: bool = Query(default=False),
) -> ExposureWindowListResponse:
    _require_tenant_match(tenant_id, tenant)
    return list_exposure_windows(
        db,
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        device_id=device_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
        materialize=materialize,
    )


@router.get(
    "/tenants/{tenant_id}/proof-of-control/records/{proof_record_id}",
    response_model=ProofRecordDetail,
    dependencies=[Depends(require_admin)],
)
def get_proof_of_control_record(
    tenant_id: uuid.UUID,
    proof_record_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ProofRecordDetail:
    _require_tenant_match(tenant_id, tenant)
    record = get_proof_record(db, tenant_id=tenant.id, proof_record_id=proof_record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Proof record not found")
    return record


@router.post(
    "/tenants/{tenant_id}/proof-of-control/exports",
    response_model=ComplianceReportExportResponse,
)
def create_proof_of_control_export(
    tenant_id: uuid.UUID,
    payload: ProofExportCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ComplianceReportExportResponse:
    _require_tenant_match(tenant_id, tenant)
    return create_proof_export(
        db,
        tenant_id=tenant.id,
        baseline_pack_id=uuid.UUID(payload.baseline_pack_id),
        start_date=payload.start_date,
        end_date=payload.end_date,
        framework=payload.framework,
        device_id=uuid.UUID(payload.device_id) if payload.device_id else None,
        status=payload.status,
    )


@router.get(
    "/tenants/{tenant_id}/proof-of-control/exports",
    response_model=ComplianceReportExportListResponse,
    dependencies=[Depends(require_admin)],
)
def list_proof_of_control_exports(
    tenant_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    baseline_pack_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ComplianceReportExportListResponse:
    _require_tenant_match(tenant_id, tenant)
    return list_proof_exports(
        db,
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/tenants/{tenant_id}/proof-of-control/exports/{export_id}",
    response_model=ComplianceReportExportResponse,
    dependencies=[Depends(require_admin)],
)
def get_proof_of_control_export(
    tenant_id: uuid.UUID,
    export_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ComplianceReportExportResponse:
    _require_tenant_match(tenant_id, tenant)
    export = db.scalar(
        select(EvidenceExport).where(
            EvidenceExport.id == export_id,
            EvidenceExport.tenant_id == tenant.id,
            EvidenceExport.requested_by == "proof_of_control",
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return ComplianceReportExportResponse(
        export_id=str(export.id),
        status=getattr(export.status, "value", str(export.status)),
        download_url=f"/api/v1/tenants/{tenant_id}/proof-of-control/exports/{export.id}/download",
        content_type=export.content_type,
        file_size_bytes=export.file_size_bytes,
        checksum_sha256=export.checksum_sha256,
        expires_at=export.expires_at,
        filters_json=dict(export.filters_json or {}),
    )


@router.get(
    "/tenants/{tenant_id}/proof-of-control/exports/{export_id}/download",
    dependencies=[Depends(require_admin)],
)
def download_proof_of_control_export(
    tenant_id: uuid.UUID,
    export_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    _require_tenant_match(tenant_id, tenant)
    export = db.scalar(
        select(EvidenceExport).where(
            EvidenceExport.id == export_id,
            EvidenceExport.tenant_id == tenant.id,
            EvidenceExport.requested_by == "proof_of_control",
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return _build_export_download_response(export, filename=f"proof-of-control-{export.id}.zip")


@router.post(
    "/tenants/{tenant_id}/reports/compliance/exports",
    response_model=ComplianceReportExportResponse,
)
def create_compliance_reports_export(
    tenant_id: uuid.UUID,
    payload: ComplianceReportExportCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ComplianceReportExportResponse:
    _require_tenant_match(tenant_id, tenant)
    try:
        return create_compliance_report_export(
            db,
            tenant_id=tenant.id,
            baseline_pack_id=uuid.UUID(payload.baseline_pack_id),
            window_days=payload.window_days,
            report_slug=payload.report_slug,
            framework=payload.framework,
            severity=payload.severity,
            include_exceptions=payload.include_exceptions,
            filters_json=payload.filters_json,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/tenants/{tenant_id}/reports/compliance/exports",
    response_model=ComplianceReportExportListResponse,
    dependencies=[Depends(require_admin)],
)
def list_compliance_reports_exports(
    tenant_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    baseline_pack_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ComplianceReportExportListResponse:
    _require_tenant_match(tenant_id, tenant)
    return list_compliance_report_exports(
        db,
        tenant_id=tenant.id,
        baseline_pack_id=baseline_pack_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/tenants/{tenant_id}/reports/compliance/exports/{export_id}",
    response_model=ComplianceReportExportResponse,
    dependencies=[Depends(require_admin)],
)
def get_compliance_reports_export(
    tenant_id: uuid.UUID,
    export_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ComplianceReportExportResponse:
    _require_tenant_match(tenant_id, tenant)
    export = db.scalar(
        select(EvidenceExport).where(
            EvidenceExport.id == export_id, EvidenceExport.tenant_id == tenant.id
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    status_value = getattr(export.status, "value", str(export.status))
    return ComplianceReportExportResponse(
        export_id=str(export.id),
        status=status_value,
        download_url=f"/api/v1/tenants/{tenant_id}/reports/compliance/exports/{export.id}/download",
        content_type=export.content_type,
        file_size_bytes=export.file_size_bytes,
        checksum_sha256=export.checksum_sha256,
        expires_at=export.expires_at,
        filters_json=dict(export.filters_json or {}),
    )


@router.get(
    "/tenants/{tenant_id}/reports/presets",
    response_model=ReportPresetListResponse,
    dependencies=[Depends(require_admin)],
)
def list_reports_presets(
    tenant_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ReportPresetListResponse:
    _require_tenant_match(tenant_id, tenant)
    return list_report_presets(db, tenant_id=tenant.id)


@router.post(
    "/tenants/{tenant_id}/reports/presets",
    response_model=ReportPresetResponse,
)
def create_reports_preset(
    tenant_id: uuid.UUID,
    payload: ReportPresetCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ReportPresetResponse:
    _require_tenant_match(tenant_id, tenant)
    try:
        return create_report_preset(
            db,
            tenant_id=tenant.id,
            actor=admin_actor,
            payload=payload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Unable to create preset: {exc}") from exc


@router.patch(
    "/tenants/{tenant_id}/reports/presets/{preset_id}",
    response_model=ReportPresetResponse,
)
def patch_reports_preset(
    tenant_id: uuid.UUID,
    preset_id: uuid.UUID,
    payload: ReportPresetUpdateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> ReportPresetResponse:
    _require_tenant_match(tenant_id, tenant)
    try:
        return update_report_preset(
            db,
            tenant_id=tenant.id,
            preset_id=preset_id,
            actor=admin_actor,
            payload=payload,
        )
    except ValueError as exc:
        detail = str(exc)
        status = 404 if "not found" in detail else 400
        raise HTTPException(status_code=status, detail=detail) from exc
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Unable to update preset: {exc}") from exc


@router.delete(
    "/tenants/{tenant_id}/reports/presets/{preset_id}",
    status_code=204,
)
def remove_reports_preset(
    tenant_id: uuid.UUID,
    preset_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_actor: str = Depends(require_admin_actor),
    _scope=Depends(require_admin_scope(AdminScope.tenant_admin)),
) -> Response:
    _require_tenant_match(tenant_id, tenant)
    try:
        delete_report_preset(
            db,
            tenant_id=tenant.id,
            preset_id=preset_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.get(
    "/tenants/{tenant_id}/reports/compliance/exports/{export_id}/download",
    dependencies=[Depends(require_admin)],
)
def download_compliance_reports_export(
    tenant_id: uuid.UUID,
    export_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    _require_tenant_match(tenant_id, tenant)
    export = db.scalar(
        select(EvidenceExport).where(
            EvidenceExport.id == export_id, EvidenceExport.tenant_id == tenant.id
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return _build_export_download_response(export, filename=f"compliance-report-{export.id}.zip")


@router.get(
    "/exports/{export_id}",
    response_model=ExportJobResponse,
    dependencies=[Depends(require_admin)],
)
def get_export_status(
    export_id: uuid.UUID = ApiPath(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ExportJobResponse:
    export = db.scalar(
        select(EvidenceExport).where(
            EvidenceExport.id == export_id, EvidenceExport.tenant_id == tenant.id
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return ExportJobResponse(
        export_id=str(export.id),
        status=getattr(export.status, "value", str(export.status)),
        download_url=f"/api/v1/exports/{export.id}/download"
        if export.status == EvidenceExportStatus.completed
        else None,
        error=export.error,
    )


@router.get(
    "/exports/{export_id}/download",
    dependencies=[Depends(require_admin)],
)
def download_export(
    export_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    export = db.scalar(
        select(EvidenceExport).where(
            EvidenceExport.id == export_id, EvidenceExport.tenant_id == tenant.id
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return _build_export_download_response(export, filename=f"monthly-audit-pack-{export.id}.zip")
