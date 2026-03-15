from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.schemas.dashboard import (
    DashboardPulseResponse,
    DashboardTriageIncident,
    DashboardTriageListResponse,
    DashboardTriagePatchRequest,
)
from baseliner_server.schemas.operator_response import ResponseItemSummary
from baseliner_server.services.dashboard_pulse import build_pulse
from baseliner_server.services.dashboard_triage import (
    filter_triage_items,
    merge_with_state,
    summary_counts,
    synthesize_incidents,
    upsert_triage_state,
)
from baseliner_server.services.operator_assignments import (
    annotate_workflow_assignee,
    list_tenant_member_identities,
    require_tenant_member_identity,
)

router = APIRouter(tags=["admin"])


def _annotate_incidents_with_members(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    items: list[dict],
) -> list[dict]:
    user_ids = {
        str((item.get("workflow") or {}).get("assignee") or "").strip()
        for item in items
        if str((item.get("workflow") or {}).get("assignee") or "").strip()
    }
    identities = list_tenant_member_identities(
        db, tenant_id=tenant_id, user_ids=user_ids or None
    )
    out: list[dict] = []
    for item in items:
        workflow = dict(item.get("workflow") or {})
        out.append(
            {
                **item,
                "workflow": annotate_workflow_assignee(workflow, identities=identities),
            }
        )
    return out


def _to_response_item(item: dict) -> ResponseItemSummary:
    workflow = item.get("workflow") or {}
    entity = item.get("entity") or {}
    return ResponseItemSummary(
        response_id=str(item.get("incident_id") or item.get("incident_key") or ""),
        incident_id=str(item.get("incident_id") or item.get("incident_key") or ""),
        title=str(item.get("title") or ""),
        detail=str(item.get("detail") or ""),
        severity=str(item.get("severity") or "Info"),
        status=str(workflow.get("status") or "open"),
        assignee=workflow.get("assignee"),
        assignee_user_id=workflow.get("assignee_user_id"),
        assignee_display_name=workflow.get("assignee_display_name"),
        assignee_email=workflow.get("assignee_email"),
        device_id=entity.get("device_id"),
        hostname=entity.get("hostname"),
        route=f"/incident-center?incidentId={item.get('incident_id') or item.get('incident_key')}",
        updated_at=workflow.get("last_action_at") or (item.get("evidence") or {}).get("event_ts"),
    )


@router.get(
    "/admin/dashboard/triage",
    response_model=DashboardTriageListResponse,
    dependencies=[Depends(require_admin)],
)
def list_dashboard_triage(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
    status: str = Query("all", pattern="^(open|acknowledged|snoozed|resolved|all)$"),
    severity: str = Query("all", pattern="^(critical|warning|info|all)$"),
    assignee: str = Query("all"),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> DashboardTriageListResponse:
    incidents = synthesize_incidents(db, tenant_id=tenant.id, window=window)
    merged = merge_with_state(db, tenant_id=tenant.id, incidents=incidents)
    filtered = filter_triage_items(
        merged,
        status=status,
        severity=severity,
        assignee=assignee,
        current_actor=admin_actor,
    )
    filtered = _annotate_incidents_with_members(db, tenant_id=tenant.id, items=filtered)
    merged = _annotate_incidents_with_members(db, tenant_id=tenant.id, items=merged)
    total = len(filtered)
    page = filtered[offset : offset + limit]
    return DashboardTriageListResponse(
        items=[DashboardTriageIncident.model_validate(item) for item in page],
        total=total,
        limit=limit,
        offset=offset,
        summary=summary_counts(merged),
    )


@router.patch(
    "/admin/dashboard/triage/{incident_id}",
    response_model=DashboardTriageIncident,
    dependencies=[Depends(require_admin)],
)
def patch_dashboard_triage(
    payload: DashboardTriagePatchRequest,
    incident_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
) -> DashboardTriageIncident:
    if payload.action == "assign" and not payload.assignee_user_id:
        raise HTTPException(status_code=400, detail="assignee_user_id is required for assign")
    if payload.action == "snooze" and payload.snoozed_until is None:
        raise HTTPException(status_code=400, detail="snoozed_until is required for snooze")
    if payload.action == "assign":
        try:
            require_tenant_member_identity(
                db, tenant_id=tenant.id, assignee_user_id=payload.assignee_user_id or ""
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    incident_type = "device_risk"
    if ":" in incident_id:
        parts = incident_id.split(":")
        if len(parts) >= 3:
            incident_type = parts[-1]

    upsert_triage_state(
        db,
        tenant_id=tenant.id,
        incident_key=incident_id,
        incident_type=incident_type,
        action=payload.action,
        actor=admin_actor,
        assignee=payload.assignee_user_id,
        snoozed_until=payload.snoozed_until,
        note=payload.note,
    )
    db.commit()

    incidents = synthesize_incidents(db, tenant_id=tenant.id, window="24h")
    merged = merge_with_state(db, tenant_id=tenant.id, incidents=incidents)
    target = next((item for item in merged if item["incident_id"] == incident_id), None)
    if target is None:
        # if synthetic incident no longer present, return a minimal echo of workflow state
        target = {
            "incident_id": incident_id,
            "incident_key": incident_id,
            "incident_type": incident_type,
            "severity": "Info",
            "title": incident_id,
            "detail": "Incident not currently active.",
            "priority_score": 0,
            "entity": {},
            "evidence": {},
            "workflow": {
                "status": "resolved" if payload.action == "resolve" else "open",
                "assignee": payload.assignee_user_id,
                "snoozed_until": payload.snoozed_until,
                "note": payload.note,
                "last_action_by": admin_actor,
                "last_action_at": None,
            },
        }
    annotated = _annotate_incidents_with_members(db, tenant_id=tenant.id, items=[target])[0]
    return DashboardTriageIncident.model_validate(annotated)


@router.get(
    "/admin/dashboard/pulse",
    response_model=DashboardPulseResponse,
    dependencies=[Depends(require_admin)],
)
def get_dashboard_pulse(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> DashboardPulseResponse:
    payload = build_pulse(db, tenant_id=tenant.id, window=window)
    incidents = synthesize_incidents(db, tenant_id=tenant.id, window=window)
    merged = merge_with_state(db, tenant_id=tenant.id, incidents=incidents)
    filtered = filter_triage_items(
        merged,
        status="active",
        severity="all",
        assignee="all",
        current_actor="",
    )
    response_items = [
        _to_response_item(item)
        for item in _annotate_incidents_with_members(db, tenant_id=tenant.id, items=filtered[:6])
    ]
    payload["response_items"] = response_items
    return DashboardPulseResponse.model_validate(payload)
