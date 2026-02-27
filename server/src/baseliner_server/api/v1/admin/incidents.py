from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.schemas.incidents import (
    IncidentItem,
    IncidentListResponse,
    IncidentPatchRequest,
    IncidentSummaryResponse,
)
from baseliner_server.services.incidents import (
    get_incident,
    incident_summary,
    list_incidents,
    patch_incident_state,
)

router = APIRouter(tags=["admin"])


@router.get(
    "/admin/incidents",
    response_model=IncidentListResponse,
    dependencies=[Depends(require_admin)],
)
def list_admin_incidents(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
    status: str = Query("all", pattern="^(open|acknowledged|silenced|resolved|all)$"),
    severity: str = Query("all", pattern="^(critical|warning|info|all)$"),
    assignee: str = Query("all"),
    silenced: str = Query("all", pattern="^(all|yes|no)$"),
    search: str = Query(""),
    sort: str = Query(
        "priority_desc", pattern="^(priority_desc|priority_asc|event_desc|event_asc)$"
    ),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> IncidentListResponse:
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
    return IncidentListResponse.model_validate(payload)


@router.get(
    "/admin/incidents/summary",
    response_model=IncidentSummaryResponse,
    dependencies=[Depends(require_admin)],
)
def get_admin_incidents_summary(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
    status: str = Query("all", pattern="^(open|acknowledged|silenced|resolved|all)$"),
    severity: str = Query("all", pattern="^(critical|warning|info|all)$"),
    assignee: str = Query("all"),
    silenced: str = Query("all", pattern="^(all|yes|no)$"),
    search: str = Query(""),
    sort: str = Query(
        "priority_desc", pattern="^(priority_desc|priority_asc|event_desc|event_asc)$"
    ),
) -> IncidentSummaryResponse:
    return IncidentSummaryResponse(
        summary=incident_summary(
            db,
            tenant_id=tenant.id,
            window=window,
            status=status,
            severity=severity,
            assignee=assignee,
            silenced=silenced,
            search=search,
            sort=sort,
            current_actor=admin_actor,
        )
    )


@router.get(
    "/admin/incidents/{incident_id}",
    response_model=IncidentItem,
    dependencies=[Depends(require_admin)],
)
def get_admin_incident(
    incident_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> IncidentItem:
    item = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        window=window,
        current_actor=admin_actor,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return IncidentItem.model_validate(item)


@router.patch(
    "/admin/incidents/{incident_id}",
    response_model=IncidentItem,
    dependencies=[Depends(require_admin)],
)
def patch_admin_incident(
    payload: IncidentPatchRequest,
    incident_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    admin_actor: str = Depends(require_admin_actor),
    window: str = Query("24h", pattern="^(24h|7d)$"),
) -> IncidentItem:
    if payload.action == "assign" and not payload.assignee:
        raise HTTPException(status_code=400, detail="assignee is required for assign")
    if payload.action == "silence" and payload.silenced_until is None:
        raise HTTPException(status_code=400, detail="silenced_until is required for silence")

    patch_incident_state(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        action=payload.action,
        actor=admin_actor,
        assignee=payload.assignee,
        silenced_until=payload.silenced_until,
        note=payload.note,
    )
    db.commit()

    item = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=incident_id,
        window=window,
        current_actor=admin_actor,
    )
    if item is None:
        # Incident can disappear from synthetic stream immediately after a workflow action.
        fallback = {
            "incident_id": incident_id,
            "incident_key": incident_id,
            "incident_type": "device_risk",
            "severity": "Info",
            "title": incident_id,
            "detail": "Incident not currently active.",
            "priority_score": 0,
            "entity": {},
            "evidence": {},
            "workflow": {
                "status": "resolved" if payload.action == "resolve" else "open",
                "assignee": payload.assignee,
                "silenced_until": payload.silenced_until,
                "note": payload.note,
                "last_action_by": admin_actor,
                "last_action_at": None,
            },
        }
        return IncidentItem.model_validate(fallback)

    return IncidentItem.model_validate(item)
