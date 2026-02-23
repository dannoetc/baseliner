from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import desc, func, select
from starlette.requests import Request

from baseliner_server.api.deps import get_admin_tenant_context, get_scoped_session, require_admin
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import LogEvent, Run, RunItem
from baseliner_server.schemas.admin_list import RunsListResponse, RunSummary
from baseliner_server.schemas.evidence import EvidencePayload
from baseliner_server.schemas.run_detail import LogEventDetail, RunDetailResponse, RunItemDetail
from baseliner_server.services.evidence import build_evidence_payload, render_evidence_text

from ._common import _status

router = APIRouter(tags=["admin"])


@router.get("/admin/runs", response_model=RunsListResponse, dependencies=[Depends(require_admin)])
def list_runs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    device_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None),
    kind: str | None = Query(None),
    start_ts: datetime | None = Query(None),
    end_ts: datetime | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> RunsListResponse:
    base = select(Run).where(Run.tenant_id == tenant.id)
    if device_id:
        base = base.where(Run.device_id == device_id)
    if status:
        base = base.where(Run.status == status.strip().lower())
    if kind:
        base = base.where(Run.kind == kind.strip().lower())
    if start_ts:
        base = base.where(Run.started_at >= start_ts)
    if end_ts:
        base = base.where(Run.started_at <= end_ts)

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    stmt = base.order_by(desc(Run.started_at)).offset(offset).limit(limit)
    runs = list(db.scalars(stmt).all())

    run_ids = [r.id for r in runs]
    logs_count_by_run_id: dict[uuid.UUID, int] = {}
    if run_ids:
        for run_id, logs_count in db.execute(
            select(LogEvent.run_id, func.count().label("logs_count"))
            .where(LogEvent.tenant_id == tenant.id, LogEvent.run_id.in_(run_ids))
            .group_by(LogEvent.run_id)
        ).all():
            logs_count_by_run_id[run_id] = int(logs_count or 0)

    return RunsListResponse(
        items=[
            RunSummary(
                id=str(r.id),
                device_id=str(r.device_id),
                kind=_status(r.kind),
                correlation_id=r.correlation_id,
                started_at=r.started_at,
                ended_at=r.ended_at,
                status=_status(r.status),
                agent_version=r.agent_version,
                summary=r.summary or {},
                policy_snapshot=r.policy_snapshot or {},
                logs_count=logs_count_by_run_id.get(r.id),
            )
            for r in runs
        ],
        limit=limit,
        offset=offset,
        total=int(total),
    )


@router.get(
    "/admin/runs/{run_id}",
    response_model=RunDetailResponse,
    dependencies=[Depends(require_admin)],
)
def get_run_detail(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RunDetailResponse:
    run = db.scalar(select(Run).where(Run.id == run_id, Run.tenant_id == tenant.id))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    items = list(
        db.scalars(
            select(RunItem)
            .where(RunItem.run_id == run.id, RunItem.tenant_id == tenant.id)
            .order_by(RunItem.ordinal.asc())
        ).all()
    )
    logs = list(
        db.scalars(
            select(LogEvent)
            .where(LogEvent.run_id == run.id, LogEvent.tenant_id == tenant.id)
            .order_by(LogEvent.ts.asc())
        ).all()
    )

    return RunDetailResponse(
        id=str(run.id),
        device_id=str(run.device_id),
        kind=_status(run.kind),
        correlation_id=run.correlation_id,
        started_at=run.started_at,
        ended_at=run.ended_at,
        status=_status(run.status) or "unknown",
        agent_version=run.agent_version,
        summary=run.summary or {},
        policy_snapshot=run.policy_snapshot or {},
        items=[
            RunItemDetail(
                id=str(i.id),
                ordinal=i.ordinal,
                resource_type=i.resource_type,
                resource_id=i.resource_id,
                name=i.name,
                compliant_before=i.compliant_before,
                compliant_after=i.compliant_after,
                changed=i.changed,
                reboot_required=i.reboot_required,
                status_detect=_status(i.status_detect) or "unknown",
                status_remediate=_status(i.status_remediate) or "unknown",
                status_validate=_status(i.status_validate) or "unknown",
                started_at=i.started_at,
                ended_at=i.ended_at,
                evidence=i.evidence or {},
                controls=i.controls_json or [],
                error=i.error or {},
            )
            for i in items
        ],
        logs=[
            LogEventDetail(
                id=str(log_event.id),
                ts=log_event.ts,
                level=_status(log_event.level) or "info",
                message=log_event.message,
                data=log_event.data or {},
                run_item_id=str(log_event.run_item_id) if log_event.run_item_id else None,
            )
            for log_event in logs
        ],
    )


@router.get(
    "/admin/runs/{run_id}/evidence.json",
    response_model=EvidencePayload,
    dependencies=[Depends(require_admin)],
)
def get_run_evidence_json(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> EvidencePayload:
    run = db.scalar(select(Run.id).where(Run.id == run_id, Run.tenant_id == tenant.id))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    base_url = str(request.base_url).rstrip("/") if request is not None else None
    payload = build_evidence_payload(db, run_id=str(run_id), base_url=base_url)
    return EvidencePayload.model_validate(payload)


@router.get(
    "/admin/runs/{run_id}/evidence.txt",
    dependencies=[Depends(require_admin)],
)
def get_run_evidence_text(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> Response:
    run = db.scalar(select(Run.id).where(Run.id == run_id, Run.tenant_id == tenant.id))
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    base_url = str(request.base_url).rstrip("/") if request is not None else None
    payload = build_evidence_payload(db, run_id=str(run_id), base_url=base_url)
    text = render_evidence_text(payload)
    return Response(content=text, media_type="text/plain")
