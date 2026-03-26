from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_db,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.principals import AdminPrincipal
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession, get_tenant_context
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    AuditLog,
    LogEvent,
    Run,
    RunItem,
    Tenant,
)
from baseliner_server.schemas.audit import AuditEvent, AuditListResponse
from baseliner_server.schemas.feed import FeedFreezeRequest, FeedSyncRunResponse, FeedSyncStatus
from baseliner_server.schemas.maintenance import PruneCounts, PruneRequest, PruneResponse
from baseliner_server.schemas.operator_response import (
    OperatorNotification,
    OperatorNotificationListResponse,
)
from baseliner_server.schemas.tenancy_admin import WhoAmIResponse
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.feed_sync import get_feed_sync_state, sync_feed_once
from baseliner_server.services.incidents import list_incidents
from baseliner_server.services.operator_assignments import (
    annotate_workflow_assignee,
    list_tenant_member_identities,
)

router = APIRouter(tags=["admin"])


def _notification_level_from_severity(value: str) -> str:
    normalized = (value or "").strip().lower()
    if normalized == "critical":
        return "error"
    if normalized == "warning":
        return "warning"
    return "info"


@router.get(
    "/admin/notifications",
    response_model=OperatorNotificationListResponse,
    dependencies=[Depends(require_admin)],
)
def list_operator_notifications(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    limit: int = Query(20, ge=1, le=100),
) -> OperatorNotificationListResponse:
    items: list[OperatorNotification] = []

    incidents_payload = list_incidents(
        db,
        tenant_id=tenant.id,
        window="24h",
        status="active",
        severity="all",
        assignee="all",
        silenced="all",
        search="",
        sort="event_desc",
        limit=min(limit, 20),
        offset=0,
        current_actor=admin_actor,
    )
    incident_items = list(incidents_payload.get("items") or [])
    assignee_ids = {
        str((item.get("workflow") or {}).get("assignee") or "").strip()
        for item in incident_items
        if str((item.get("workflow") or {}).get("assignee") or "").strip()
    }
    identities = list_tenant_member_identities(
        db, tenant_id=tenant.id, user_ids=assignee_ids or None
    )
    for item in incident_items:
        workflow = annotate_workflow_assignee(
            dict(item.get("workflow") or {}), identities=identities
        )
        incident_id = str(item.get("incident_id") or item.get("incident_key") or "")
        items.append(
            OperatorNotification(
                notification_id=f"incident:{incident_id}",
                event_type="incident.created",
                title=str(item.get("title") or "New incident"),
                message=str(item.get("detail") or ""),
                level=_notification_level_from_severity(str(item.get("severity") or "Info")),  # type: ignore[arg-type]
                route=f"/incident-center?incidentId={incident_id}",
                actor=workflow.get("assignee_display_name") or workflow.get("assignee_email"),
                created_at=(item.get("evidence") or {}).get("event_ts") or utcnow(),
                data={
                    "incident_id": incident_id,
                    "severity": item.get("severity"),
                    "status": workflow.get("status"),
                    "device_id": (item.get("entity") or {}).get("device_id"),
                },
            )
        )

    audit_rows = list(
        db.scalars(
            select(AuditLog)
            .where(
                AuditLog.tenant_id == tenant.id,
                AuditLog.action.in_(
                    [
                        "incident_center.action",
                        "integration.finding.remediate",
                        "integration.insight.remediate",
                    ]
                ),
            )
            .order_by(desc(AuditLog.ts), desc(AuditLog.id))
            .limit(limit * 2)
        )
    )
    for row in audit_rows:
        data = dict(row.data or {})
        action_type = str(data.get("action_type") or "").strip().lower()
        if row.action == "incident_center.action" and action_type == "assign":
            items.append(
                OperatorNotification(
                    notification_id=f"audit:{row.id}",
                    event_type="incident.assigned",
                    title="Incident assigned",
                    message=data.get("assignee_display_name")
                    or data.get("assignee_email")
                    or "Incident ownership changed.",
                    level="info",
                    route=f"/incident-center?incidentId={row.target_id}",
                    actor=row.actor_id,
                    created_at=row.ts,
                    data=data,
                )
            )
        elif row.action == "incident_center.action" and action_type == "execute_remediation":
            items.append(
                OperatorNotification(
                    notification_id=f"audit:{row.id}",
                    event_type="incident.remediation_queued",
                    title="Incident remediation queued",
                    message="A remediation run was queued from Incident Center.",
                    level="warning",
                    route=f"/incident-center?incidentId={row.target_id}",
                    actor=row.actor_id,
                    created_at=row.ts,
                    data=data,
                )
            )
        elif row.action in {"integration.finding.remediate", "integration.insight.remediate"}:
            items.append(
                OperatorNotification(
                    notification_id=f"audit:{row.id}",
                    event_type="incident.remediation_queued",
                    title="Policy remediation queued",
                    message=str(data.get("policy_name") or "Policy remediation queued."),
                    level="warning",
                    route="/incident-center",
                    actor=row.actor_id,
                    created_at=row.ts,
                    data=data,
                )
            )

    items.sort(key=lambda item: item.created_at, reverse=True)
    deduped: list[OperatorNotification] = []
    seen_ids: set[str] = set()
    for item in items:
        if item.notification_id in seen_ids:
            continue
        seen_ids.add(item.notification_id)
        deduped.append(item)
        if len(deduped) >= limit:
            break
    return OperatorNotificationListResponse(items=deduped, limit=limit)


@router.get(
    "/admin/audit",
    response_model=AuditListResponse,
    dependencies=[Depends(require_admin)],
)
def list_audit_events(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = Query(None, description="Pagination cursor from a previous response"),
    start_ts: datetime | None = Query(None),
    end_ts: datetime | None = Query(None),
    actor_type: str | None = Query(None, description="Filter by actor_type"),
    actor_id: str | None = Query(None, description="Filter by actor_id"),
    action: str | None = Query(None, description="Filter by action"),
    target_type: str | None = Query(None, description="Filter by target_type"),
    target_id: str | None = Query(None, description="Filter by target_id"),
    q: str | None = Query(
        None, description="Free-text search across action, target_id, request_path"
    ),
) -> AuditListResponse:
    """List audit events (admin actions), newest first."""

    def _parse_cursor(value: str) -> tuple[datetime, uuid.UUID]:
        try:
            ts_s, id_s = value.split("|", 1)
            # fromisoformat does not accept 'Z' directly
            ts = datetime.fromisoformat(ts_s.replace("Z", "+00:00"))
            if ts.tzinfo is not None:
                ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
            return ts, uuid.UUID(id_s)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid cursor")

    stmt = select(AuditLog).where(AuditLog.tenant_id == tenant.id)

    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_type:
        stmt = stmt.where(AuditLog.actor_type == actor_type)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)
    if target_id:
        stmt = stmt.where(AuditLog.target_id == target_id)
    if start_ts:
        stmt = stmt.where(AuditLog.ts >= start_ts)
    if end_ts:
        stmt = stmt.where(AuditLog.ts <= end_ts)
    if q:
        stmt = stmt.where(
            or_(
                AuditLog.action.ilike(f"%{q}%"),
                AuditLog.target_id.ilike(f"%{q}%"),
                AuditLog.request_path.ilike(f"%{q}%"),
                AuditLog.actor_id.ilike(f"%{q}%"),
            )
        )

    if cursor:
        cur_ts, cur_id = _parse_cursor(cursor)
        stmt = stmt.where(
            or_(AuditLog.ts < cur_ts, and_(AuditLog.ts == cur_ts, AuditLog.id < cur_id))
        )

    stmt = stmt.order_by(desc(AuditLog.ts), desc(AuditLog.id)).limit(limit + 1)

    rows = list(db.scalars(stmt).all())

    next_cursor: str | None = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = f"{last.ts.isoformat()}|{last.id}"
        rows = rows[:limit]

    items = [
        AuditEvent(
            id=str(r.id),
            ts=r.ts,
            actor_type=r.actor_type,
            actor_id=r.actor_id,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            request_method=r.request_method,
            request_path=r.request_path,
            correlation_id=r.correlation_id,
            remote_addr=r.remote_addr,
            data=r.data or {},
        )
        for r in rows
    ]

    return AuditListResponse(items=items, limit=limit, next_cursor=next_cursor)


@router.get(
    "/admin/feed/status",
    response_model=FeedSyncStatus,
)
def get_feed_status(
    _tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    db: Session = Depends(get_db),
) -> FeedSyncStatus:
    state = get_feed_sync_state(db)
    return FeedSyncStatus(
        last_checked_at=state.last_checked_at,
        last_applied_revision=state.last_applied_revision,
        last_applied_at=state.last_applied_at,
        last_error=state.last_error,
        channel=state.channel,
        frozen=state.frozen,
    )


@router.post(
    "/admin/feed/sync-now",
    response_model=FeedSyncRunResponse,
)
def trigger_feed_sync(
    _tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    db: Session = Depends(get_db),
) -> FeedSyncRunResponse:
    outcome = sync_feed_once(db, force=True)
    return FeedSyncRunResponse(
        applied=outcome.applied,
        feed_revision=outcome.feed_revision,
        scripts_added=outcome.counts.scripts_added,
        script_versions_added=outcome.counts.script_versions_added,
        software_added=outcome.counts.software_added,
        software_versions_added=outcome.counts.software_versions_added,
        message=outcome.message,
    )


@router.post(
    "/admin/feed/freeze",
    response_model=FeedSyncStatus,
)
def set_feed_freeze(
    payload: FeedFreezeRequest,
    _tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    db: Session = Depends(get_db),
) -> FeedSyncStatus:
    state = get_feed_sync_state(db)
    state.frozen = bool(payload.frozen)
    db.add(state)
    db.commit()
    db.refresh(state)
    return FeedSyncStatus(
        last_checked_at=state.last_checked_at,
        last_applied_revision=state.last_applied_revision,
        last_applied_at=state.last_applied_at,
        last_error=state.last_error,
        channel=state.channel,
        frozen=state.frozen,
    )


def _chunked(seq: list[Any], size: int) -> list[list[Any]]:
    if size <= 0:
        return [seq]
    return [seq[i : i + size] for i in range(0, len(seq), size)]


@router.post(
    "/admin/maintenance/prune",
    response_model=PruneResponse,
)
def prune_runs(
    request: Request,
    payload: PruneRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PruneResponse:
    """Prune old run data to keep the database bounded.

    Rules:
      - keep runs newer than keep_days
      - keep at most keep_runs_per_device most-recent runs per device
      - delete in order: log_events -> run_items -> runs

    Use dry_run=true to see counts without deleting.
    """

    if payload.keep_days < 0:
        raise HTTPException(status_code=400, detail="keep_days must be >= 0")
    if payload.keep_runs_per_device < 0:
        raise HTTPException(status_code=400, detail="keep_runs_per_device must be >= 0")

    cutoff = utcnow() - timedelta(days=int(payload.keep_days))

    ranked = (
        select(
            Run.id.label("run_id"),
            Run.tenant_id.label("tenant_id"),
            Run.device_id.label("device_id"),
            Run.started_at.label("started_at"),
            func.row_number()
            .over(
                partition_by=Run.device_id,
                order_by=(Run.started_at.desc(), Run.id.desc()),
            )
            .label("rn"),
        ).where(Run.tenant_id == tenant.id)
    ).subquery()

    # rank condition: delete anything beyond the per-device keep limit.
    if int(payload.keep_runs_per_device) > 0:
        cond_rank = ranked.c.rn > int(payload.keep_runs_per_device)
    else:
        # keep_runs_per_device == 0 => delete all runs (subject to keep_days if keep_days>0)
        cond_rank = ranked.c.rn >= 1

    # age condition: delete anything older than cutoff (disabled if keep_days == 0)
    cond_age = ranked.c.started_at < cutoff if int(payload.keep_days) > 0 else False

    where_clause = cond_rank if cond_age is False else (cond_rank | cond_age)

    run_ids = [r[0] for r in db.execute(select(ranked.c.run_id).where(where_clause)).all()]

    runs_targeted = len(run_ids)

    counts_runs = runs_targeted
    counts_items = 0
    counts_logs = 0

    if run_ids:
        counts_items = int(
            db.scalar(
                select(func.count())
                .select_from(RunItem)
                .where(RunItem.run_id.in_(run_ids), RunItem.tenant_id == tenant.id)
            )
            or 0
        )
        counts_logs = int(
            db.scalar(
                select(func.count())
                .select_from(LogEvent)
                .where(LogEvent.run_id.in_(run_ids), LogEvent.tenant_id == tenant.id)
            )
            or 0
        )

    if payload.dry_run:
        emit_admin_audit(
            db,
            request,
            actor_id=admin_actor,
            action="maintenance.prune",
            data={
                "dry_run": True,
                "keep_days": int(payload.keep_days),
                "keep_runs_per_device": int(payload.keep_runs_per_device),
                "runs_targeted": int(runs_targeted),
                "counts": {
                    "runs": int(counts_runs),
                    "run_items": int(counts_items),
                    "log_events": int(counts_logs),
                },
            },
        )
        db.commit()
        return PruneResponse(
            dry_run=True,
            keep_days=int(payload.keep_days),
            keep_runs_per_device=int(payload.keep_runs_per_device),
            cutoff=cutoff,
            runs_targeted=runs_targeted,
            counts=PruneCounts(runs=counts_runs, run_items=counts_items, log_events=counts_logs),
            notes={"mode": "dry_run"},
        )

    deleted_logs = 0
    deleted_items = 0
    deleted_runs = 0

    for chunk in _chunked(run_ids, int(payload.batch_size)):
        if not chunk:
            continue

        deleted_logs += int(
            db.query(LogEvent)
            .filter(LogEvent.run_id.in_(chunk), LogEvent.tenant_id == tenant.id)
            .delete(synchronize_session=False)
            or 0
        )
        deleted_items += int(
            db.query(RunItem)
            .filter(RunItem.run_id.in_(chunk), RunItem.tenant_id == tenant.id)
            .delete(synchronize_session=False)
            or 0
        )
        deleted_runs += int(
            db.query(Run)
            .filter(Run.id.in_(chunk), Run.tenant_id == tenant.id)
            .delete(synchronize_session=False)
            or 0
        )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="maintenance.prune",
        data={
            "dry_run": False,
            "keep_days": int(payload.keep_days),
            "keep_runs_per_device": int(payload.keep_runs_per_device),
            "runs_targeted": int(runs_targeted),
            "counts": {
                "runs": int(deleted_runs),
                "run_items": int(deleted_items),
                "log_events": int(deleted_logs),
            },
        },
    )

    db.commit()

    return PruneResponse(
        dry_run=False,
        keep_days=int(payload.keep_days),
        keep_runs_per_device=int(payload.keep_runs_per_device),
        cutoff=cutoff,
        runs_targeted=runs_targeted,
        counts=PruneCounts(runs=deleted_runs, run_items=deleted_items, log_events=deleted_logs),
        notes={"mode": "deleted"},
    )


@router.get("/admin/whoami", response_model=WhoAmIResponse)
def whoami(
    request: Request,
    principal: AdminPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> WhoAmIResponse:
    ctx = get_tenant_context(request)
    requested = getattr(request.state, "requested_tenant_id", None)
    effective = str(getattr(request.state, "effective_tenant_id", ctx.id))
    mismatch = bool(getattr(request.state, "tenant_mismatch", False))

    # For older flows (e.g. unit tests) that don't set request.state fields, compute mismatch conservatively.
    if requested and not mismatch:
        mismatch = requested != effective

    tenant_name = None
    tenant_uuid = None
    try:
        tenant_uuid = uuid.UUID(effective)
    except ValueError:
        tenant_uuid = None
    if tenant_uuid is not None:
        tenant = db.get(Tenant, tenant_uuid)
        if tenant is not None:
            tenant_name = tenant.name

    # Fallback if tenant not found
    if tenant_name is None and principal.admin_key and principal.admin_key.tenant_id:
        fallback_tenant = db.get(Tenant, principal.admin_key.tenant_id)
        if fallback_tenant is not None:
            tenant_name = fallback_tenant.name

    admin_key_response = None
    oidc_admin_response = None

    if principal.admin_key:
        admin_key_response = {
            "id": str(principal.admin_key.id),
            "tenant_id": str(principal.admin_key.tenant_id),
            "scope": principal.admin_key.scope,
            "created_at": principal.admin_key.created_at,
            "revoked_at": principal.admin_key.revoked_at,
            "note": principal.admin_key.note,
        }
    elif principal.user_id:
        # OIDC superadmin
        oidc_admin_response = {
            "user_id": str(principal.user_id),
            "email": principal.user_email,
            "display_name": principal.user_display_name,
        }

    return WhoAmIResponse(
        tenant_id=effective,
        effective_tenant_id=effective,
        requested_tenant_id=requested,
        tenant_mismatch=mismatch,
        tenant={"id": effective, "name": tenant_name},
        admin_key=admin_key_response,
        oidc_admin=oidc_admin_response,
    )
