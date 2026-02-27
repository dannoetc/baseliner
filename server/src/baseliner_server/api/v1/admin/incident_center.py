from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import desc, select

from baseliner_server.api.deps import (
    AdminKey,
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    AdminScope,
    DashboardTriageState,
    Device,
    RemediationPlaybook,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
    Run,
    RunItem,
    TenantIntegrationFinding,
)
from baseliner_server.schemas.incident_center import (
    IncidentCenterActionQueueItem,
    IncidentCenterActionQueueResponse,
    IncidentCenterActionRequest,
    IncidentCenterActionResponse,
    IncidentCenterEntity,
    IncidentCenterEvidence,
    IncidentCenterEvidencePack,
    IncidentCenterIncident,
    IncidentCenterIncidentDetailResponse,
    IncidentCenterIncidentListResponse,
    IncidentCenterRemediationRecommendation,
    IncidentCenterTimelineEvent,
    IncidentCenterTimelineResponse,
    RemediationBinding,
    RemediationBindingListResponse,
    RemediationBindingPatch,
    RemediationCatalogCreate,
    RemediationCatalogItem,
    RemediationCatalogListResponse,
    RemediationCatalogPatch,
    RemediationExecuteRequest,
    RemediationExecuteResponse,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.incidents import (
    get_incident,
    list_incidents,
    patch_incident_state,
)

router = APIRouter(tags=["admin"])

_PLAYBOOK_STEP_ORDER = [
    "retry_run",
    "run_fix_script",
    "retry_run_validate",
    "collect_diagnostics",
    "emit_webhook",
]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _incident_class(incident_type: str) -> str:
    normalized = (incident_type or "").strip().lower()
    if normalized in {"device_risk", "device_health"}:
        return "device_health"
    if normalized in {"integration_finding"}:
        return "integration_finding"
    if normalized in {"automation_failure"}:
        return "automation_failure"
    return normalized or "unknown"


def _state_from_workflow(status: str) -> str:
    value = (status or "").strip().lower()
    if value == "open":
        return "new"
    if value == "acknowledged":
        return "acknowledged"
    if value == "silenced":
        return "suppressed"
    if value == "resolved":
        return "resolved"
    return value or "new"


def _confidence_score(item: dict[str, Any]) -> int:
    severity = str(item.get("severity") or "Info")
    evidence = item.get("evidence") or {}
    failed_runs = int(evidence.get("failed_runs_24h") or 0)
    stale = evidence.get("stale_minutes")
    stale_bonus = 0
    if isinstance(stale, int):
        stale_bonus = min(20, stale // 20)
    base = 45
    if severity == "Critical":
        base = 75
    elif severity == "Warning":
        base = 60
    return max(35, min(99, base + failed_runs * 5 + stale_bonus))


def _to_incident(item: dict[str, Any]) -> IncidentCenterIncident:
    workflow = item.get("workflow") or {}
    return IncidentCenterIncident(
        incident_id=str(item.get("incident_id") or ""),
        incident_key=str(item.get("incident_key") or ""),
        incident_type=str(item.get("incident_type") or ""),
        incident_class=_incident_class(str(item.get("incident_type") or "")),
        state=_state_from_workflow(str(workflow.get("status") or "")),
        severity=item.get("severity") or "Info",
        priority_score=int(item.get("priority_score") or 0),
        confidence_score=_confidence_score(item),
        title=str(item.get("title") or ""),
        detail=str(item.get("detail") or ""),
        entity=IncidentCenterEntity.model_validate(item.get("entity") or {}),
        evidence=IncidentCenterEvidence.model_validate(item.get("evidence") or {}),
        workflow={
            "status": str(workflow.get("status") or "open"),
            "assignee": workflow.get("assignee"),
            "silenced_until": workflow.get("silenced_until"),
            "note": workflow.get("note"),
            "last_action_by": workflow.get("last_action_by"),
            "last_action_at": workflow.get("last_action_at"),
        },
    )


def _runitem_failed(row: RunItem) -> bool:
    for step_status in (row.status_remediate, row.status_validate):
        value = str(getattr(step_status, "value", step_status) or "").lower()
        if value in {"fail", "failed"}:
            return True
    if isinstance(row.error, dict) and row.error.get("type"):
        return True
    return row.compliant_after is False


def _infer_resource_from_incident(
    db: TenantScopedSession,
    *,
    incident: IncidentCenterIncident,
) -> tuple[str, str]:
    if incident.entity.run_id:
        try:
            run_id = uuid.UUID(str(incident.entity.run_id))
        except ValueError:
            run_id = None
        if run_id:
            run_items = list(
                db.scalars(
                    select(RunItem)
                    .where(RunItem.run_id == run_id)
                    .order_by(RunItem.ordinal.asc())
                )
            )
            for item in run_items:
                if _runitem_failed(item):
                    return item.resource_type, item.resource_id
    if incident.entity.device_id:
        return "device.health", str(incident.entity.device_id)
    return incident.incident_type or "unknown", incident.incident_id


def _candidate_playbooks(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    incident: IncidentCenterIncident,
) -> list[RemediationPlaybook]:
    resource_type, resource_id = _infer_resource_from_incident(db, incident=incident)
    rows = list(
        db.scalars(
            select(RemediationPlaybook).where(
                RemediationPlaybook.tenant_id == tenant_id,
                RemediationPlaybook.enabled.is_(True),
                RemediationPlaybook.resource_type == resource_type,
                RemediationPlaybook.resource_id == resource_id,
            )
        )
    )
    if rows:
        return rows
    # Fallback: any enabled playbooks for this tenant for manual selection.
    return list(
        db.scalars(
            select(RemediationPlaybook)
            .where(
                RemediationPlaybook.tenant_id == tenant_id,
                RemediationPlaybook.enabled.is_(True),
            )
            .order_by(desc(RemediationPlaybook.updated_at))
            .limit(20)
        )
    )


def _recommendations(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    incident: IncidentCenterIncident,
) -> list[IncidentCenterRemediationRecommendation]:
    rows = _candidate_playbooks(db, tenant_id=tenant_id, incident=incident)
    inferred_type, inferred_id = _infer_resource_from_incident(db, incident=incident)
    items: list[IncidentCenterRemediationRecommendation] = []
    for row in rows:
        exact = row.resource_type == inferred_type and row.resource_id == inferred_id
        title = f"{row.resource_type}:{row.resource_id}"
        reason = "Matched failing resource from incident evidence" if exact else "Reusable tenant remediation"
        items.append(
            IncidentCenterRemediationRecommendation(
                remediation_id=str(row.id),
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                title=title,
                reason=reason,
                confidence=88 if exact else 62,
            )
        )
    return items


def _queue_playbook_run(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    incident: IncidentCenterIncident | None,
    remediation_id: str,
    device_id: str | None,
    resource_type: str | None,
    resource_id: str | None,
    note: str | None,
    actor: str,
    params: dict[str, Any] | None = None,
) -> RemediationPlaybookRun:
    playbook = db.get(RemediationPlaybook, uuid.UUID(remediation_id))
    if playbook is None or playbook.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Remediation not found")

    resolved_device_id = device_id or (incident.entity.device_id if incident else None)
    if not resolved_device_id:
        raise HTTPException(status_code=400, detail="device_id is required for execution")
    try:
        device_uuid = uuid.UUID(str(resolved_device_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid device_id") from exc

    device = db.get(Device, device_uuid)
    if device is None or device.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Device not found")

    resolved_resource_type = resource_type or playbook.resource_type
    resolved_resource_id = resource_id or playbook.resource_id

    row = RemediationPlaybookRun(
        tenant_id=tenant_id,
        playbook_id=playbook.id,
        device_id=device_uuid,
        resource_type=resolved_resource_type,
        resource_id=resolved_resource_id,
        trigger_run_id=uuid.UUID(incident.entity.run_id) if incident and incident.entity.run_id else None,
        trigger_reason="manual_incident_action",
        status="queued",
        diagnostic_meta_json={
            "source": "incident_center",
            "incident_id": incident.incident_id if incident else None,
            "note": note,
            "requested_by": actor,
            "params": params or {},
        },
        last_transition_at=_utcnow(),
    )
    db.add(row)
    db.flush()
    for idx, step_type in enumerate(_PLAYBOOK_STEP_ORDER, start=1):
        db.add(
            RemediationPlaybookStep(
                playbook_run_id=row.id,
                step_ordinal=idx,
                step_type=step_type,
                status="pending",
            )
        )
    return row


def _catalog_item(row: RemediationPlaybook) -> RemediationCatalogItem:
    return RemediationCatalogItem(
        remediation_id=str(row.id),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        title=f"{row.resource_type}:{row.resource_id}",
        enabled=bool(row.enabled),
        executor_type="device_script",
        risk_level="medium",
        fix_script_id=str(row.fix_script_id) if row.fix_script_id else None,
        fix_params_json=row.fix_params_json or {},
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get(
    "/admin/incident-center/incidents",
    response_model=IncidentCenterIncidentListResponse,
    dependencies=[Depends(require_admin)],
)
def list_incident_center_incidents(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
    status: str = Query("all", pattern="^(open|acknowledged|silenced|resolved|all)$"),
    severity: str = Query("all", pattern="^(critical|warning|info|all)$"),
    assignee: str = Query("all"),
    silenced: str = Query("all", pattern="^(all|yes|no)$"),
    search: str = Query(""),
    sort: str = Query("priority_desc", pattern="^(priority_desc|priority_asc|event_desc|event_asc)$"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> IncidentCenterIncidentListResponse:
    payload = list_incidents(
        db,
        tenant_id=tenant.id,
        window=window,
        status=status,
        severity=severity,
        assignee=assignee,
        silenced=silenced,
        search=search,
        sort=sort,
        limit=limit,
        offset=offset,
        current_actor=admin_actor,
    )
    return IncidentCenterIncidentListResponse(
        items=[_to_incident(item) for item in payload.get("items", [])],
        total=int(payload.get("total") or 0),
        limit=int(payload.get("limit") or limit),
        offset=int(payload.get("offset") or offset),
        summary=dict(payload.get("summary") or {}),
    )


@router.get(
    "/admin/incident-center/incidents/{incident_id}",
    response_model=IncidentCenterIncidentDetailResponse,
    dependencies=[Depends(require_admin)],
)
def get_incident_center_incident(
    incident_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> IncidentCenterIncidentDetailResponse:
    item = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        window=window,
        current_actor=admin_actor,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident = _to_incident(item)

    evidence_packs = [
        IncidentCenterEvidencePack(
            source="triage",
            title="Incident Signal",
            summary=incident.detail,
            data={
                "failed_runs_24h": incident.evidence.failed_runs_24h,
                "stale_minutes": incident.evidence.stale_minutes,
                "event_ts": incident.evidence.event_ts.isoformat()
                if incident.evidence.event_ts
                else None,
            },
        ),
        IncidentCenterEvidencePack(
            source="workflow",
            title="Workflow State",
            summary=f"Status: {incident.workflow.status}",
            data={
                "assignee": incident.workflow.assignee,
                "note": incident.workflow.note,
                "last_action_by": incident.workflow.last_action_by,
                "last_action_at": incident.workflow.last_action_at.isoformat()
                if incident.workflow.last_action_at
                else None,
            },
        ),
    ]

    if incident.entity.device_id:
        findings = list(
            db.scalars(
                select(TenantIntegrationFinding)
                .where(
                    TenantIntegrationFinding.tenant_id == tenant.id,
                    TenantIntegrationFinding.asset_external_id == str(incident.entity.device_id),
                )
                .order_by(desc(TenantIntegrationFinding.last_seen_at))
                .limit(8)
            )
        )
        if findings:
            evidence_packs.append(
                IncidentCenterEvidencePack(
                    source="integrations",
                    title="External Findings",
                    summary=f"{len(findings)} recent integration findings",
                    data={
                        "items": [
                            {
                                "id": str(row.id),
                                "provider": row.provider,
                                "title": row.title,
                                "severity": row.severity,
                                "status": row.status,
                                "last_seen_at": row.last_seen_at.isoformat()
                                if row.last_seen_at
                                else None,
                            }
                            for row in findings
                        ]
                    },
                )
            )

    recommendations = _recommendations(db, tenant_id=tenant.id, incident=incident)
    return IncidentCenterIncidentDetailResponse(
        incident=incident,
        evidence_packs=evidence_packs,
        recommendations=recommendations,
    )


@router.get(
    "/admin/incident-center/incidents/{incident_id}/timeline",
    response_model=IncidentCenterTimelineResponse,
    dependencies=[Depends(require_admin)],
)
def get_incident_center_timeline(
    incident_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> IncidentCenterTimelineResponse:
    item = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        window=window,
        current_actor=admin_actor,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident = _to_incident(item)
    events: list[IncidentCenterTimelineEvent] = []

    state = db.scalar(
        select(DashboardTriageState).where(
            DashboardTriageState.tenant_id == tenant.id,
            DashboardTriageState.incident_key == incident_id,
        )
    )
    if state and state.updated_at:
        events.append(
            IncidentCenterTimelineEvent(
                ts=state.updated_at,
                type="workflow_update",
                actor=state.last_action_by,
                message=f"Workflow status is {state.status}",
                data={
                    "assignee": state.assignee,
                    "note": state.note,
                    "snoozed_until": state.snoozed_until.isoformat()
                    if state.snoozed_until
                    else None,
                },
            )
        )

    if incident.entity.device_id:
        playbook_runs = list(
            db.scalars(
                select(RemediationPlaybookRun)
                .where(
                    RemediationPlaybookRun.tenant_id == tenant.id,
                    RemediationPlaybookRun.device_id == uuid.UUID(incident.entity.device_id),
                )
                .order_by(desc(RemediationPlaybookRun.created_at))
                .limit(20)
            )
        )
        for row in playbook_runs:
            events.append(
                IncidentCenterTimelineEvent(
                    ts=row.updated_at or row.created_at,
                    type="remediation_run",
                    actor=None,
                    message=f"Remediation run {row.status}",
                    data={
                        "playbook_run_id": str(row.id),
                        "resource_type": row.resource_type,
                        "resource_id": row.resource_id,
                        "trigger_reason": row.trigger_reason,
                        "terminal_reason": row.terminal_reason,
                        "human_action_required": bool(row.human_action_required),
                    },
                )
            )

    events.sort(key=lambda row: row.ts, reverse=True)
    return IncidentCenterTimelineResponse(items=events)


@router.post(
    "/admin/incident-center/incidents/{incident_id}/actions",
    response_model=IncidentCenterActionResponse,
)
def post_incident_center_action(
    request: Request,
    payload: IncidentCenterActionRequest,
    incident_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> IncidentCenterActionResponse:
    item = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        window=window,
        current_actor=admin_actor,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident = _to_incident(item)

    queued_playbook_run_id: str | None = None
    if payload.action_type == "assign":
        if not payload.assignee:
            raise HTTPException(status_code=400, detail="assignee is required for assign")
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="assign",
            actor=admin_actor,
            assignee=payload.assignee,
            silenced_until=None,
            note=payload.note,
        )
    elif payload.action_type == "suppress":
        if payload.suppress_until is None:
            raise HTTPException(status_code=400, detail="suppress_until is required for suppress")
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="silence",
            actor=admin_actor,
            assignee=None,
            silenced_until=payload.suppress_until,
            note=payload.note,
        )
    elif payload.action_type == "acknowledge":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="acknowledge",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
    elif payload.action_type == "resolve":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="resolve",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
    elif payload.action_type == "reopen":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="reopen",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
    elif payload.action_type == "add_note":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="note",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
    elif payload.action_type == "execute_remediation":
        if not payload.remediation_id:
            raise HTTPException(status_code=400, detail="remediation_id is required")
        row = _queue_playbook_run(
            db,
            tenant_id=tenant.id,
            incident=incident,
            remediation_id=payload.remediation_id,
            device_id=incident.entity.device_id,
            resource_type=None,
            resource_id=None,
            note=payload.note,
            actor=admin_actor,
            params=payload.params,
        )
        queued_playbook_run_id = str(row.id)
        # Keep workflow synchronized when remediation is dispatched.
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=incident_id,
            action="acknowledge",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note or "Remediation queued from Incident Center",
        )
    else:
        raise HTTPException(status_code=400, detail="Unsupported action_type")

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="incident_center.action",
        target_type="incident",
        target_id=incident_id,
        data={
            "action_type": payload.action_type,
            "assignee": payload.assignee,
            "remediation_id": payload.remediation_id,
            "queued_playbook_run_id": queued_playbook_run_id,
        },
    )
    db.commit()

    refreshed = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        window=window,
        current_actor=admin_actor,
    )
    if refreshed is None:
        refreshed_incident = incident
    else:
        refreshed_incident = _to_incident(refreshed)
    message = "Action applied"
    if queued_playbook_run_id:
        message = "Remediation queued"
    return IncidentCenterActionResponse(
        incident=refreshed_incident,
        queued_playbook_run_id=queued_playbook_run_id,
        message=message,
    )


@router.get(
    "/admin/incident-center/action-queue",
    response_model=IncidentCenterActionQueueResponse,
    dependencies=[Depends(require_admin)],
)
def get_incident_center_action_queue(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    limit: int = Query(100, ge=1, le=500),
) -> IncidentCenterActionQueueResponse:
    items: list[IncidentCenterActionQueueItem] = []

    playbook_rows = list(
        db.scalars(
            select(RemediationPlaybookRun)
            .where(
                RemediationPlaybookRun.tenant_id == tenant.id,
                RemediationPlaybookRun.status.in_(["queued", "failed", "paused", "running"]),
            )
            .order_by(desc(RemediationPlaybookRun.updated_at))
            .limit(limit)
        )
    )
    for row in playbook_rows:
        item_type = "human_action" if bool(row.human_action_required) else "approval"
        if row.status == "failed":
            item_type = "human_action"
        items.append(
            IncidentCenterActionQueueItem(
                item_id=f"playbook:{row.id}",
                item_type=item_type,
                title=f"Remediation {row.status}: {row.resource_type}:{row.resource_id}",
                severity="high" if row.status == "failed" else "medium",
                status=row.status,
                incident_id=None,
                playbook_run_id=str(row.id),
                device_id=str(row.device_id),
                assignee=None,
                created_at=row.created_at,
                updated_at=row.updated_at,
                reason=row.human_action_hint or row.terminal_reason,
            )
        )

    incident_payload = list_incidents(
        db,
        tenant_id=tenant.id,
        window="24h",
        status="open",
        severity="critical",
        assignee="all",
        silenced="no",
        search="",
        sort="priority_desc",
        limit=limit,
        offset=0,
        current_actor=admin_actor,
    )
    for item in incident_payload.get("items", []):
        incident = _to_incident(item)
        ts = incident.evidence.event_ts or _utcnow()
        items.append(
            IncidentCenterActionQueueItem(
                item_id=f"incident:{incident.incident_id}",
                item_type="critical_incident",
                title=incident.title,
                severity=str(incident.severity).lower(),
                status=incident.workflow.status,
                incident_id=incident.incident_id,
                playbook_run_id=None,
                device_id=incident.entity.device_id,
                assignee=incident.workflow.assignee,
                created_at=ts,
                updated_at=ts,
                reason=incident.detail,
            )
        )

    items.sort(key=lambda row: row.updated_at, reverse=True)
    return IncidentCenterActionQueueResponse(items=items[:limit], total=len(items))


@router.get(
    "/admin/remediation/catalog",
    response_model=RemediationCatalogListResponse,
    dependencies=[Depends(require_admin)],
)
def list_remediation_catalog(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    q: str = Query(""),
    enabled: bool | None = Query(None),
) -> RemediationCatalogListResponse:
    stmt = select(RemediationPlaybook).where(RemediationPlaybook.tenant_id == tenant.id)
    if enabled is not None:
        stmt = stmt.where(RemediationPlaybook.enabled.is_(enabled))
    if q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            (RemediationPlaybook.resource_type.ilike(needle))
            | (RemediationPlaybook.resource_id.ilike(needle))
        )
    rows = list(db.scalars(stmt.order_by(desc(RemediationPlaybook.updated_at)).limit(500)))
    return RemediationCatalogListResponse(
        items=[_catalog_item(row) for row in rows],
        total=len(rows),
    )


@router.post("/admin/remediation/catalog", response_model=RemediationCatalogItem)
def create_remediation_catalog_item(
    request: Request,
    payload: RemediationCatalogCreate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationCatalogItem:
    existing = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.tenant_id == tenant.id,
            RemediationPlaybook.resource_type == payload.resource_type.strip().lower(),
            RemediationPlaybook.resource_id == payload.resource_id.strip().lower(),
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="Remediation entry already exists for resource")
    row = RemediationPlaybook(
        tenant_id=tenant.id,
        resource_type=payload.resource_type.strip().lower(),
        resource_id=payload.resource_id.strip().lower(),
        fix_script_id=uuid.UUID(payload.fix_script_id) if payload.fix_script_id else None,
        fix_params_json=payload.fix_params_json or {},
        enabled=bool(payload.enabled),
        created_by=admin_actor,
    )
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_catalog.create",
        target_type="remediation",
        target_id=str(row.id),
        data=payload.model_dump(),
    )
    db.commit()
    db.refresh(row)
    return _catalog_item(row)


@router.patch("/admin/remediation/catalog/{remediation_id}", response_model=RemediationCatalogItem)
def patch_remediation_catalog_item(
    request: Request,
    payload: RemediationCatalogPatch,
    remediation_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationCatalogItem:
    row = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.id == remediation_id,
            RemediationPlaybook.tenant_id == tenant.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Remediation entry not found")
    patch = payload.model_dump(exclude_none=True)
    if "fix_script_id" in patch:
        row.fix_script_id = uuid.UUID(patch["fix_script_id"]) if patch["fix_script_id"] else None
    if "fix_params_json" in patch:
        row.fix_params_json = patch["fix_params_json"] or {}
    if "enabled" in patch:
        row.enabled = bool(patch["enabled"])
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_catalog.patch",
        target_type="remediation",
        target_id=str(remediation_id),
        data=patch,
    )
    db.commit()
    db.refresh(row)
    return _catalog_item(row)


@router.post(
    "/admin/remediation/catalog/{remediation_id}/clone-template",
    response_model=RemediationCatalogItem,
)
def clone_remediation_catalog_item(
    request: Request,
    remediation_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationCatalogItem:
    source = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.id == remediation_id,
            RemediationPlaybook.tenant_id == tenant.id,
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Remediation template not found")
    clone = RemediationPlaybook(
        tenant_id=tenant.id,
        resource_type=source.resource_type,
        resource_id=f"{source.resource_id}-clone",
        fix_script_id=source.fix_script_id,
        fix_params_json=source.fix_params_json or {},
        enabled=source.enabled,
        created_by=admin_actor,
    )
    db.add(clone)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_catalog.clone",
        target_type="remediation",
        target_id=str(remediation_id),
        data={"new_id": str(clone.id)},
    )
    db.commit()
    db.refresh(clone)
    return _catalog_item(clone)


@router.get(
    "/admin/remediation/bindings",
    response_model=RemediationBindingListResponse,
    dependencies=[Depends(require_admin)],
)
def list_remediation_bindings(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationBindingListResponse:
    rows = list(
        db.scalars(
            select(RemediationPlaybook)
            .where(RemediationPlaybook.tenant_id == tenant.id)
            .order_by(desc(RemediationPlaybook.updated_at))
            .limit(500)
        )
    )
    items = [
        RemediationBinding(
            binding_id=str(row.id),
            trigger_type="policy_resource",
            trigger_value=f"{row.resource_type}:{row.resource_id}",
            remediation_id=str(row.id),
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            enabled=bool(row.enabled),
            priority=100,
            conditions={},
        )
        for row in rows
    ]
    return RemediationBindingListResponse(items=items, total=len(items))


@router.put("/admin/remediation/bindings/{binding_id}", response_model=RemediationBinding)
def upsert_remediation_binding(
    request: Request,
    payload: RemediationBindingPatch,
    binding_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationBinding:
    row = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.id == binding_id,
            RemediationPlaybook.tenant_id == tenant.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Binding not found")
    patch = payload.model_dump(exclude_none=True)
    if "enabled" in patch:
        row.enabled = bool(patch["enabled"])
    if "fix_script_id" in patch:
        row.fix_script_id = uuid.UUID(patch["fix_script_id"]) if patch["fix_script_id"] else None
    if "fix_params_json" in patch:
        row.fix_params_json = patch["fix_params_json"] or {}
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_binding.update",
        target_type="remediation_binding",
        target_id=str(binding_id),
        data=patch,
    )
    db.commit()
    db.refresh(row)
    return RemediationBinding(
        binding_id=str(row.id),
        trigger_type="policy_resource",
        trigger_value=f"{row.resource_type}:{row.resource_id}",
        remediation_id=str(row.id),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        enabled=bool(row.enabled),
        priority=payload.priority or 100,
        conditions={},
    )


@router.post("/admin/remediation/execute", response_model=RemediationExecuteResponse)
def execute_remediation_from_center(
    request: Request,
    payload: RemediationExecuteRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> RemediationExecuteResponse:
    incident: IncidentCenterIncident | None = None
    if payload.incident_id:
        raw_incident = get_incident(
            db,
            tenant_id=tenant.id,
            incident_id=payload.incident_id,
            window=window,
            current_actor=admin_actor,
        )
        if raw_incident is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        incident = _to_incident(raw_incident)
    row = _queue_playbook_run(
        db,
        tenant_id=tenant.id,
        incident=incident,
        remediation_id=payload.remediation_id,
        device_id=payload.device_id,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        note=payload.note,
        actor=admin_actor,
        params=payload.params,
    )
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation.execute",
        target_type="remediation",
        target_id=payload.remediation_id,
        data={
            "playbook_run_id": str(row.id),
            "incident_id": payload.incident_id,
            "device_id": str(row.device_id),
        },
    )
    db.commit()
    return RemediationExecuteResponse(
        playbook_run_id=str(row.id),
        status=row.status,
        message="Remediation execution queued",
    )
