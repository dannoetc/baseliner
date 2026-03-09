from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import desc, func, or_, select
from starlette.requests import Request

from baseliner_server.api.deps import get_admin_tenant_context, get_scoped_session, require_admin
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    LogEvent,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
    Run,
    RunItem,
)
from baseliner_server.schemas.admin_list import RunsListResponse, RunSummary
from baseliner_server.schemas.evidence import EvidencePayload
from baseliner_server.schemas.run_detail import (
    LogEventDetail,
    RunDetailResponse,
    RunItemDetail,
    RunItemPageResponse,
    RunLogPageResponse,
)
from baseliner_server.services.evidence import build_evidence_payload, render_evidence_text
from baseliner_server.services.proof_of_control import list_run_proof_records
from baseliner_server.services.remediation_automation import is_automation_suppressed

from ._common import _status

router = APIRouter(tags=["admin"])


def _summary_bool(summary: dict[str, Any] | None, *keys: str) -> bool | None:
    if not isinstance(summary, dict):
        return None
    for key in keys:
        if key not in summary:
            continue
        value = summary.get(key)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes"}:
                return True
            if normalized in {"false", "0", "no"}:
                return False
    return None


def _summary_str(summary: dict[str, Any] | None, *keys: str) -> str | None:
    if not isinstance(summary, dict):
        return None
    for key in keys:
        value = summary.get(key)
        if value is None:
            continue
        if isinstance(value, str):
            text = value.strip()
            if text:
                return text
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _summary_datetime(summary: dict[str, Any] | None, *keys: str) -> datetime | None:
    raw = _summary_str(summary, *keys)
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None


def _validation_mode(summary: dict[str, Any] | None) -> str | None:
    return _summary_str(summary, "validation_mode", "validationMode")


def _drift_suspected(summary: dict[str, Any] | None) -> bool | None:
    return _summary_bool(summary, "drift_suspected", "driftSuspected")


def _last_full_sweep_at(summary: dict[str, Any] | None) -> datetime | None:
    return _summary_datetime(summary, "last_full_sweep_at", "lastFullSweepAt")


def _last_observed_state_hash(summary: dict[str, Any] | None) -> str | None:
    return _summary_str(
        summary,
        "last_observed_state_hash",
        "lastObservedStateHash",
        "observed_state_hash",
        "observedStateHash",
    )


def _get_run_or_404(db: TenantScopedSession, *, tenant_id: uuid.UUID, run_id: uuid.UUID) -> Run:
    run = db.scalar(select(Run).where(Run.id == run_id, Run.tenant_id == tenant_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


def _serialize_run_item(item: RunItem) -> RunItemDetail:
    return RunItemDetail(
        id=str(item.id),
        ordinal=item.ordinal,
        resource_type=item.resource_type,
        resource_id=item.resource_id,
        name=item.name,
        compliant_before=item.compliant_before,
        compliant_after=item.compliant_after,
        changed=item.changed,
        reboot_required=item.reboot_required,
        status_detect=_status(item.status_detect) or "unknown",
        status_remediate=_status(item.status_remediate) or "unknown",
        status_validate=_status(item.status_validate) or "unknown",
        started_at=item.started_at,
        ended_at=item.ended_at,
        evidence=item.evidence or {},
        controls=item.controls_json or [],
        error=item.error or {},
    )


def _serialize_log_event(log_event: LogEvent) -> LogEventDetail:
    return LogEventDetail(
        id=str(log_event.id),
        ts=log_event.ts,
        level=_status(log_event.level) or "info",
        message=log_event.message,
        data=log_event.data or {},
        run_item_id=str(log_event.run_item_id) if log_event.run_item_id else None,
    )


def _build_remediation_timeline(
    db: TenantScopedSession, *, tenant_id: uuid.UUID, run_id: uuid.UUID
) -> list[dict[str, object]]:
    playbook_runs = list(
        db.scalars(
            select(RemediationPlaybookRun)
            .where(
                RemediationPlaybookRun.tenant_id == tenant_id,
                or_(
                    RemediationPlaybookRun.trigger_run_id == run_id,
                    RemediationPlaybookRun.evidence_run_id == run_id,
                ),
            )
            .order_by(RemediationPlaybookRun.created_at.asc())
        ).all()
    )
    remediation_timeline: list[dict[str, object]] = []
    for pb_run in playbook_runs:
        steps = list(
            db.scalars(
                select(RemediationPlaybookStep)
                .where(RemediationPlaybookStep.playbook_run_id == pb_run.id)
                .order_by(RemediationPlaybookStep.step_ordinal.asc())
            ).all()
        )
        remediation_timeline.append(
            {
                "id": str(pb_run.id),
                "status": pb_run.status,
                "trigger_reason": pb_run.trigger_reason,
                "terminal_reason": pb_run.terminal_reason,
                "human_action_required": bool(pb_run.human_action_required),
                "human_action_hint": pb_run.human_action_hint,
                "resource_type": pb_run.resource_type,
                "resource_id": pb_run.resource_id,
                "started_at": pb_run.started_at,
                "ended_at": pb_run.ended_at,
                "evidence_run_id": str(pb_run.evidence_run_id) if pb_run.evidence_run_id else None,
                "diagnostic_command_id": str(pb_run.diagnostic_command_id)
                if pb_run.diagnostic_command_id
                else None,
                "diagnostic_meta": pb_run.diagnostic_meta_json or {},
                "steps": [
                    {
                        "id": str(step.id),
                        "step_ordinal": step.step_ordinal,
                        "step_type": step.step_type,
                        "status": step.status,
                        "command_id": str(step.command_id) if step.command_id else None,
                        "run_id": str(step.run_id) if step.run_id else None,
                        "started_at": step.started_at,
                        "ended_at": step.ended_at,
                        "result": step.result_json or {},
                        "error": step.error_json or {},
                    }
                    for step in steps
                ],
            }
        )
    return remediation_timeline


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
                validation_mode=_validation_mode(r.summary or {}),
                drift_suspected=_drift_suspected(r.summary or {}),
                last_full_sweep_at=_last_full_sweep_at(r.summary or {}),
                last_observed_state_hash=_last_observed_state_hash(r.summary or {}),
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
    run = _get_run_or_404(db, tenant_id=tenant.id, run_id=run_id)

    items_total = int(
        db.scalar(
            select(func.count())
            .select_from(RunItem)
            .where(
                RunItem.run_id == run.id,
                RunItem.tenant_id == tenant.id,
            )
        )
        or 0
    )
    logs_total = int(
        db.scalar(
            select(func.count())
            .select_from(LogEvent)
            .where(
                LogEvent.run_id == run.id,
                LogEvent.tenant_id == tenant.id,
            )
        )
        or 0
    )
    items_limit = max(1, int(settings.run_detail_preview_items_limit))
    logs_limit = max(1, int(settings.run_detail_preview_logs_limit))

    items = list(
        db.scalars(
            select(RunItem)
            .where(RunItem.run_id == run.id, RunItem.tenant_id == tenant.id)
            .order_by(RunItem.ordinal.asc())
            .limit(items_limit)
        ).all()
    )
    logs = list(
        db.scalars(
            select(LogEvent)
            .where(LogEvent.run_id == run.id, LogEvent.tenant_id == tenant.id)
            .order_by(LogEvent.ts.asc(), LogEvent.id.asc())
            .limit(logs_limit)
        ).all()
    )
    remediation_timeline = _build_remediation_timeline(db, tenant_id=tenant.id, run_id=run.id)
    suppressed, _suppression_meta = is_automation_suppressed(
        db, tenant_id=tenant.id, device_id=run.device_id
    )
    proof_records = list_run_proof_records(db, tenant_id=tenant.id, run_id=run.id)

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
        validation_mode=_validation_mode(run.summary or {}),
        drift_suspected=_drift_suspected(run.summary or {}),
        last_full_sweep_at=_last_full_sweep_at(run.summary or {}),
        last_observed_state_hash=_last_observed_state_hash(run.summary or {}),
        items=[_serialize_run_item(i) for i in items],
        logs=[_serialize_log_event(log_event) for log_event in logs],
        items_total=items_total,
        logs_total=logs_total,
        items_limit=items_limit,
        logs_limit=logs_limit,
        items_truncated=items_total > len(items),
        logs_truncated=logs_total > len(logs),
        remediation_timeline=remediation_timeline,
        automation_suppressed=suppressed,
        proof_records=proof_records,
        proof_summary={
            "records": len(proof_records),
            "noncompliant": sum(1 for row in proof_records if row.status == "noncompliant"),
            "closed": sum(1 for row in proof_records if row.status != "noncompliant"),
        },
    )


@router.get(
    "/admin/runs/{run_id}/items",
    response_model=RunItemPageResponse,
    dependencies=[Depends(require_admin)],
)
def list_run_items(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1),
    offset: int = Query(0, ge=0),
) -> RunItemPageResponse:
    run = _get_run_or_404(db, tenant_id=tenant.id, run_id=run_id)
    page_limit = min(max(1, int(limit)), int(settings.run_detail_items_page_limit_max))
    total = int(
        db.scalar(
            select(func.count())
            .select_from(RunItem)
            .where(
                RunItem.run_id == run.id,
                RunItem.tenant_id == tenant.id,
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(RunItem)
            .where(RunItem.run_id == run.id, RunItem.tenant_id == tenant.id)
            .order_by(RunItem.ordinal.asc())
            .offset(offset)
            .limit(page_limit)
        ).all()
    )
    return RunItemPageResponse(
        items=[_serialize_run_item(row) for row in rows],
        total=total,
        limit=page_limit,
        offset=offset,
        truncated=offset + len(rows) < total,
    )


@router.get(
    "/admin/runs/{run_id}/logs",
    response_model=RunLogPageResponse,
    dependencies=[Depends(require_admin)],
)
def list_run_logs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    run_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    level: str | None = Query(None),
    q: str | None = Query(None),
    limit: int = Query(100, ge=1),
    offset: int = Query(0, ge=0),
) -> RunLogPageResponse:
    run = _get_run_or_404(db, tenant_id=tenant.id, run_id=run_id)
    page_limit = min(max(1, int(limit)), int(settings.run_detail_logs_page_limit_max))
    stmt = select(LogEvent).where(LogEvent.run_id == run.id, LogEvent.tenant_id == tenant.id)
    if level:
        stmt = stmt.where(LogEvent.level == level.strip().lower())
    if q:
        stmt = stmt.where(LogEvent.message.ilike(f"%{q.strip()}%"))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(LogEvent.ts.asc(), LogEvent.id.asc()).offset(offset).limit(page_limit)
        ).all()
    )
    return RunLogPageResponse(
        items=[_serialize_log_event(row) for row in rows],
        total=total,
        limit=page_limit,
        offset=offset,
        truncated=offset + len(rows) < total,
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
