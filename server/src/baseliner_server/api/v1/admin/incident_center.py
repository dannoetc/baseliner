from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.encoders import jsonable_encoder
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
    IncidentAction,
    IncidentActionQueue,
    IncidentRecord,
    RemediationBinding,
    RemediationPlaybook,
    RemediationPlaybookRun,
    TenantIntegrationFinding,
)
from baseliner_server.schemas.incident_center import (
    IncidentCenterActionQueueItem,
    IncidentCenterActionQueueResponse,
    IncidentCenterActionRecord,
    IncidentCenterActionRequest,
    IncidentCenterActionResponse,
    IncidentCenterEntity,
    IncidentCenterEvidence,
    IncidentCenterEvidencePack,
    IncidentCenterIncident,
    IncidentCenterIncidentDetailResponse,
    IncidentCenterIncidentListResponse,
    IncidentCenterQueueDecisionRequest,
    IncidentCenterQueueDecisionResponse,
    IncidentCenterRemediationRecommendation,
    IncidentCenterTimelineEvent,
    IncidentCenterTimelineResponse,
    RemediationBindingListResponse,
    RemediationBindingPatch,
    RemediationCatalogCreate,
    RemediationCatalogItem,
    RemediationCatalogListResponse,
    RemediationCatalogPatch,
    RemediationExecuteRequest,
    RemediationExecuteResponse,
)
from baseliner_server.schemas.incident_center import (
    RemediationBinding as RemediationBindingOut,
)
from baseliner_server.schemas.operator_response import ResponseItemSummary
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.incident_center import (
    _confidence_score,
    _incident_class,
    append_incident_action,
    create_or_update_queue_item,
    decide_queue_item,
    get_incident_record,
    list_queue_items,
    materialize_incident_records,
    queue_playbook_run,
    recommend_playbooks_for_incident,
    resolve_incident_workflow,
)
from baseliner_server.services.incidents import get_incident, list_incidents, patch_incident_state
from baseliner_server.services.operator_assignments import (
    annotate_workflow_assignee,
    list_tenant_member_identities,
    require_tenant_member_identity,
)
from baseliner_server.services.proof_of_control import (
    current_device_exposures,
    list_proof_records,
)
from baseliner_server.services.remediation_actions import (
    actions_for_playbook,
    extract_legacy_fix_params,
    merge_legacy_payload,
    primary_executor_type,
)

router = APIRouter(tags=["admin"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _workflow_for_incident(db: TenantScopedSession, *, incident: IncidentRecord) -> dict[str, Any]:
    state = db.scalar(
        select(DashboardTriageState).where(
            DashboardTriageState.tenant_id == incident.tenant_id,
            DashboardTriageState.incident_key == incident.incident_key,
        )
    )
    return resolve_incident_workflow(row=incident, state=state)


def _assignee_identities_for_workflows(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    workflows: list[dict[str, Any]],
) -> dict[str, dict[str, str | None]]:
    user_ids = {
        str(workflow.get("assignee") or "").strip()
        for workflow in workflows
        if str(workflow.get("assignee") or "").strip()
    }
    if not user_ids:
        return {}
    return list_tenant_member_identities(db, tenant_id=tenant_id, user_ids=user_ids)


def _to_response_item(incident: IncidentCenterIncident) -> ResponseItemSummary:
    return ResponseItemSummary(
        response_id=incident.incident_id,
        incident_id=incident.incident_id,
        title=incident.title,
        detail=incident.detail,
        severity=incident.severity,
        status=incident.workflow.status,
        assignee=incident.workflow.assignee,
        assignee_user_id=incident.workflow.assignee_user_id,
        assignee_display_name=incident.workflow.assignee_display_name,
        assignee_email=incident.workflow.assignee_email,
        device_id=incident.entity.device_id,
        hostname=incident.entity.hostname,
        route=f"/incident-center?incidentId={incident.incident_id}",
        updated_at=incident.workflow.last_action_at or incident.evidence.event_ts,
    )


def _proof_evidence_for_incident(db: TenantScopedSession, *, row: IncidentRecord) -> dict[str, Any]:
    return _proof_evidence_for_entity(
        db, tenant_id=row.tenant_id, entity=dict(row.entity_json or {})
    )


def _proof_evidence_for_entity(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    entity: dict[str, Any],
) -> dict[str, Any]:
    device_uuid = None
    raw_device_id = entity.get("device_id")
    if raw_device_id:
        try:
            device_uuid = uuid.UUID(str(raw_device_id))
        except ValueError:
            device_uuid = None
    if device_uuid is None:
        return {}

    exposures = current_device_exposures(db, tenant_id=tenant_id, device_id=device_uuid)
    latest = exposures[0] if exposures else None
    proofs = list_proof_records(
        db,
        tenant_id=tenant_id,
        device_id=device_uuid,
        limit=20,
        offset=0,
        materialize=False,
    )
    return {
        "exposure_opened_at": latest.first_noncompliant_at if latest else None,
        "exposure_duration_seconds": latest.exposure_duration_seconds if latest else None,
        "latest_proof_record_id": latest.latest_proof_record_id if latest else None,
        "proof_record_count": proofs.total,
    }


def _to_incident(db: TenantScopedSession, row: IncidentRecord) -> IncidentCenterIncident:
    evidence_payload = dict(row.evidence_json or {})
    evidence_payload.update(_proof_evidence_for_incident(db, row=row))
    workflow = _workflow_for_incident(db, incident=row)
    identities = _assignee_identities_for_workflows(
        db, tenant_id=row.tenant_id, workflows=[workflow]
    )
    return IncidentCenterIncident(
        incident_id=row.incident_key,
        incident_key=row.incident_key,
        incident_type=row.incident_type,
        incident_class=row.incident_class,
        state=row.state,
        severity=row.severity,  # type: ignore[arg-type]
        priority_score=int(row.priority_score or 0),
        confidence_score=int(row.confidence_score or 0),
        title=row.title,
        detail=row.detail or "",
        entity=IncidentCenterEntity.model_validate(row.entity_json or {}),
        evidence=IncidentCenterEvidence.model_validate(evidence_payload),
        workflow=annotate_workflow_assignee(workflow, identities=identities),
    )


def _event_ts_from_evidence(evidence: dict[str, Any]) -> datetime | None:
    event_ts = evidence.get("event_ts")
    if isinstance(event_ts, datetime):
        return event_ts
    if isinstance(event_ts, str):
        try:
            return datetime.fromisoformat(event_ts.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _incident_record_from_item(
    *,
    tenant_id: uuid.UUID,
    item: dict[str, Any],
    existing_id: str | None = None,
) -> IncidentRecord:
    evidence = dict(item.get("evidence") or {})
    entity = dict(item.get("entity") or {})
    workflow = dict(item.get("workflow") or {})
    event_ts = _event_ts_from_evidence(evidence) or _utcnow()
    row = IncidentRecord(
        tenant_id=tenant_id,
        incident_key=str(item.get("incident_key") or item.get("incident_id") or ""),
        incident_type=str(item.get("incident_type") or "unknown"),
        incident_class=str(
            item.get("incident_class") or _incident_class(str(item.get("incident_type") or ""))
        ),
        state=str(workflow.get("status") or item.get("state") or "open"),
        severity=str(item.get("severity") or "Info"),
        priority_score=int(item.get("priority_score") or 0),
        confidence_score=int(item.get("confidence_score") or _confidence_score(item)),
        title=str(item.get("title") or ""),
        detail=str(item.get("detail") or ""),
        entity_json=entity,
        evidence_json=evidence,
        first_seen_at=event_ts,
        last_seen_at=event_ts,
    )
    if existing_id:
        try:
            row.id = uuid.UUID(existing_id)
        except ValueError:
            pass
    return row


def _to_incident_from_item(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    item: dict[str, Any],
    incident_id: str | None = None,
) -> IncidentCenterIncident:
    entity = dict(item.get("entity") or {})
    evidence_payload = dict(item.get("evidence") or {})
    evidence_payload.update(_proof_evidence_for_entity(db, tenant_id=tenant_id, entity=entity))
    workflow = dict(item.get("workflow") or {})
    identities = _assignee_identities_for_workflows(db, tenant_id=tenant_id, workflows=[workflow])
    return IncidentCenterIncident(
        incident_id=incident_id or str(item.get("incident_key") or item.get("incident_id") or ""),
        incident_key=str(item.get("incident_key") or item.get("incident_id") or ""),
        incident_type=str(item.get("incident_type") or "unknown"),
        incident_class=str(
            item.get("incident_class") or _incident_class(str(item.get("incident_type") or ""))
        ),
        state=str(item.get("state") or workflow.get("status") or "open"),
        severity=str(item.get("severity") or "Info"),  # type: ignore[arg-type]
        priority_score=int(item.get("priority_score") or 0),
        confidence_score=int(item.get("confidence_score") or _confidence_score(item)),
        title=str(item.get("title") or ""),
        detail=str(item.get("detail") or ""),
        entity=IncidentCenterEntity.model_validate(entity),
        evidence=IncidentCenterEvidence.model_validate(evidence_payload),
        workflow=annotate_workflow_assignee(
            {
                "status": str(workflow.get("status") or "open"),
                "assignee": workflow.get("assignee"),
                "silenced_until": workflow.get("silenced_until"),
                "note": workflow.get("note"),
                "last_action_by": workflow.get("last_action_by"),
                "last_action_at": workflow.get("last_action_at"),
            },
            identities=identities,
        ),
    )


def _load_incident_for_read(
    db: TenantScopedSession,
    *,
    tenant: TenantContext,
    admin_actor: str,
    incident_id: str,
    window: str,
) -> tuple[IncidentCenterIncident, IncidentRecord, IncidentRecord | None]:
    materialized_row = get_incident_record(db, tenant_id=tenant.id, incident_id=incident_id)
    live_item = get_incident(
        db,
        tenant_id=tenant.id,
        incident_id=(
            materialized_row.incident_key if materialized_row is not None else incident_id
        ),
        window=window,
        current_actor=admin_actor,
    )
    if live_item is not None:
        incident = _to_incident_from_item(
            db,
            tenant_id=tenant.id,
            item=live_item,
        )
        row = _incident_record_from_item(
            tenant_id=tenant.id,
            item=live_item,
            existing_id=(str(materialized_row.id) if materialized_row is not None else None),
        )
        return incident, row, materialized_row
    if materialized_row is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return _to_incident(db, materialized_row), materialized_row, materialized_row


def _to_catalog_item(row: RemediationPlaybook) -> RemediationCatalogItem:
    actions = actions_for_playbook(row)
    return RemediationCatalogItem(
        remediation_id=str(row.id),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        title=f"{row.resource_type}:{row.resource_id}",
        enabled=bool(row.enabled),
        actions=actions,
        executor_type=primary_executor_type(actions),
        risk_level="medium",
        fix_script_id=str(row.fix_script_id) if row.fix_script_id else None,
        fix_params_json=extract_legacy_fix_params(row.fix_params_json),
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_queue_item(
    db: TenantScopedSession, row: IncidentActionQueue
) -> IncidentCenterActionQueueItem:
    incident_id = str(row.incident_id) if row.incident_id else None
    device_id = None
    target_label = None
    if row.incident_id:
        incident = db.get(IncidentRecord, row.incident_id)
        if incident:
            entity = dict(incident.entity_json or {})
            device_id = entity.get("device_id")
            target_label = entity.get("hostname") or device_id
    if device_id is None and row.playbook_run_id:
        pb = db.get(RemediationPlaybookRun, row.playbook_run_id)
        if pb:
            device_id = str(pb.device_id)
            target_label = target_label or device_id
    assignee = (row.assignee or "").strip()
    if assignee:
        identity = list_tenant_member_identities(
            db, tenant_id=row.tenant_id, user_ids={assignee}
        ).get(assignee)
        assignee = (
            (identity.get("display_name") if identity else None)
            or (identity.get("email") if identity else None)
            or assignee
        )
    requested_by = (row.requested_by or "").strip()
    if requested_by:
        identity = list_tenant_member_identities(
            db, tenant_id=row.tenant_id, user_ids={requested_by}
        ).get(requested_by)
        requested_by = (
            (identity.get("display_name") if identity else None)
            or (identity.get("email") if identity else None)
            or requested_by
        )
    return IncidentCenterActionQueueItem(
        item_id=str(row.id),
        item_type=row.queue_type,  # type: ignore[arg-type]
        title=row.title,
        severity=row.risk_level,
        status=row.status,
        incident_id=incident_id,
        remediation_run_id=str(row.playbook_run_id) if row.playbook_run_id else None,
        playbook_run_id=str(row.playbook_run_id) if row.playbook_run_id else None,
        device_id=device_id,
        target_label=target_label,
        assignee=assignee or None,
        requested_by=requested_by or None,
        created_at=row.created_at,
        updated_at=row.updated_at,
        reason=row.reason,
    )


def _to_action_record(row: IncidentAction) -> IncidentCenterActionRecord:
    return IncidentCenterActionRecord(
        action_id=str(row.id),
        incident_id=str(row.incident_id),
        action_type=row.action_type,
        actor_id=row.actor_id,
        actor_type=row.actor_type,
        reason=row.reason,
        note=row.note,
        payload=row.payload_json or {},
        result=row.result_json or {},
        remediation_run_id=str(row.playbook_run_id) if row.playbook_run_id else None,
        playbook_run_id=str(row.playbook_run_id) if row.playbook_run_id else None,
        created_at=row.created_at,
    )


def _ensure_materialized(
    db: TenantScopedSession,
    *,
    tenant: TenantContext,
    admin_actor: str,
    window: str,
) -> None:
    materialize_incident_records(db, tenant_id=tenant.id, current_actor=admin_actor, window=window)
    db.commit()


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
    status: str = Query("all", pattern="^(active|open|acknowledged|silenced|resolved|all)$"),
    severity: str = Query("all", pattern="^(critical|warning|info|all)$"),
    assignee: str = Query("all"),
    silenced: str = Query("all", pattern="^(all|yes|no)$"),
    search: str = Query(""),
    sort: str = Query(
        "priority_desc", pattern="^(priority_desc|priority_asc|event_desc|event_asc)$"
    ),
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
    items = list(payload.get("items") or [])
    incidents = [
        _to_incident_from_item(
            db,
            tenant_id=tenant.id,
            item=item,
        )
        for item in items
    ]
    return IncidentCenterIncidentListResponse(
        items=incidents,
        total=int(payload.get("total") or 0),
        limit=limit,
        offset=offset,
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
    incident, row, materialized_row = _load_incident_for_read(
        db,
        tenant=tenant,
        admin_actor=admin_actor,
        incident_id=incident_id,
        window=window,
    )

    evidence_packs = [
        IncidentCenterEvidencePack(
            source="incident",
            title="Signal Summary",
            summary=incident.detail,
            data={
                "failed_runs_24h": incident.evidence.failed_runs_24h,
                "stale_minutes": incident.evidence.stale_minutes,
                "event_ts": incident.evidence.event_ts,
            },
        ),
        IncidentCenterEvidencePack(
            source="workflow",
            title="Workflow",
            summary=f"Status: {incident.workflow.status}",
            data={
                "assignee": incident.workflow.assignee,
                "note": incident.workflow.note,
                "last_action_by": incident.workflow.last_action_by,
                "last_action_at": incident.workflow.last_action_at,
            },
        ),
    ]

    entity = dict(row.entity_json or {})
    device_id = entity.get("device_id")
    if device_id:
        try:
            exposure_device_id = uuid.UUID(str(device_id))
        except ValueError:
            exposure_device_id = None
        if exposure_device_id is not None:
            exposures = current_device_exposures(
                db, tenant_id=tenant.id, device_id=exposure_device_id
            )
            if exposures:
                evidence_packs.append(
                    IncidentCenterEvidencePack(
                        source="proof_of_control",
                        title="Proof of Control",
                        summary=(
                            f"{exposures[0].framework} {exposures[0].control_id} "
                            f"{exposures[0].status} for "
                            f"{(exposures[0].exposure_duration_seconds or 0)}s"
                        ),
                        data={"items": [item.model_dump(mode="json") for item in exposures[:5]]},
                    )
                )
        findings = list(
            db.scalars(
                select(TenantIntegrationFinding)
                .where(
                    TenantIntegrationFinding.tenant_id == tenant.id,
                    TenantIntegrationFinding.asset_external_id == str(device_id),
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
                    summary=f"{len(findings)} recent findings",
                    data={
                        "items": [
                            {
                                "id": str(item.id),
                                "provider": item.provider,
                                "title": item.title,
                                "severity": item.severity,
                                "status": item.status,
                                "last_seen_at": item.last_seen_at,
                            }
                            for item in findings
                        ]
                    },
                )
            )

    actions = list(
        db.scalars(
            select(IncidentAction)
            .where(
                IncidentAction.tenant_id == tenant.id,
                IncidentAction.incident_id == materialized_row.id,
            )
            .order_by(desc(IncidentAction.created_at))
            .limit(100)
        )
        if materialized_row is not None
        else []
    )
    recommendations = [
        IncidentCenterRemediationRecommendation(
            remediation_id=str(playbook.id),
            resource_type=playbook.resource_type,
            resource_id=playbook.resource_id,
            title=f"{playbook.resource_type}:{playbook.resource_id}",
            reason="Routing rule matched" if source == "binding" else "Reusable remediation",
            binding_source=source,
            confidence=confidence,
        )
        for playbook, source, confidence in recommend_playbooks_for_incident(
            db,
            tenant_id=tenant.id,
            incident=row,
        )
    ]

    return IncidentCenterIncidentDetailResponse(
        incident=incident,
        evidence_packs=evidence_packs,
        recommendations=recommendations,
        action_history=[_to_action_record(item) for item in actions],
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
    _incident, row, materialized_row = _load_incident_for_read(
        db,
        tenant=tenant,
        admin_actor=admin_actor,
        incident_id=incident_id,
        window=window,
    )

    events: list[IncidentCenterTimelineEvent] = []
    evidence = dict(row.evidence_json or {})
    evidence_ts_raw = evidence.get("event_ts")
    evidence_ts: datetime | None = None
    if isinstance(evidence_ts_raw, datetime):
        evidence_ts = evidence_ts_raw
    elif isinstance(evidence_ts_raw, str):
        try:
            evidence_ts = datetime.fromisoformat(evidence_ts_raw.replace("Z", "+00:00"))
        except ValueError:
            evidence_ts = None
    if evidence_ts is not None:
        events.append(
            IncidentCenterTimelineEvent(
                ts=evidence_ts,
                type="detection_signal",
                actor=None,
                message="Incident signal detected",
                data={
                    "incident_key": row.incident_key,
                    "severity": row.severity,
                    "detail": row.detail or "",
                    "failed_runs_24h": evidence.get("failed_runs_24h"),
                    "stale_minutes": evidence.get("stale_minutes"),
                },
            )
        )
    entity = dict(row.entity_json or {})
    raw_device_id = entity.get("device_id")
    if raw_device_id:
        try:
            device_uuid = uuid.UUID(str(raw_device_id))
        except ValueError:
            device_uuid = None
        if device_uuid is not None:
            proof_rows = list_proof_records(
                db,
                tenant_id=tenant.id,
                device_id=device_uuid,
                limit=20,
                offset=0,
                materialize=False,
            )
            for proof in proof_rows.items:
                events.append(
                    IncidentCenterTimelineEvent(
                        ts=proof.event_at,
                        type="proof_record",
                        actor=None,
                        message=f"Proof record {proof.status.replace('_', ' ')}",
                        data={
                            "proof_record_id": proof.proof_record_id,
                            "framework": proof.framework,
                            "control_id": proof.control_id,
                            "exposure_duration_seconds": proof.exposure_duration_seconds,
                        },
                    )
                )

    actions = list(
        db.scalars(
            select(IncidentAction)
            .where(
                IncidentAction.tenant_id == tenant.id,
                IncidentAction.incident_id == materialized_row.id,
            )
            .order_by(desc(IncidentAction.created_at))
            .limit(200)
        )
        if materialized_row is not None
        else []
    )
    for item in actions:
        events.append(
            IncidentCenterTimelineEvent(
                ts=item.created_at,
                type=item.action_type,
                actor=item.actor_id,
                message=f"Action: {item.action_type}",
                data={
                    "reason": item.reason,
                    "note": item.note,
                    "playbook_run_id": str(item.playbook_run_id) if item.playbook_run_id else None,
                    "payload": item.payload_json or {},
                    "result": item.result_json or {},
                },
            )
        )

    playbook_ids = {item.playbook_run_id for item in actions if item.playbook_run_id}
    if playbook_ids:
        playbook_rows = list(
            db.scalars(
                select(RemediationPlaybookRun)
                .where(
                    RemediationPlaybookRun.tenant_id == tenant.id,
                    RemediationPlaybookRun.id.in_(list(playbook_ids)),
                )
                .order_by(desc(RemediationPlaybookRun.updated_at))
            )
        )
        for pb in playbook_rows:
            events.append(
                IncidentCenterTimelineEvent(
                    ts=pb.updated_at or pb.created_at,
                    type="remediation_run",
                    actor=None,
                    message=f"Remediation run {pb.status}",
                    data={
                        "playbook_run_id": str(pb.id),
                        "resource_type": pb.resource_type,
                        "resource_id": pb.resource_id,
                        "terminal_reason": pb.terminal_reason,
                        "human_action_required": bool(pb.human_action_required),
                        "human_action_hint": pb.human_action_hint,
                    },
                )
            )

    events.sort(key=lambda item: item.ts, reverse=True)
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
    _ensure_materialized(db, tenant=tenant, admin_actor=admin_actor, window=window)
    row = get_incident_record(db, tenant_id=tenant.id, incident_id=incident_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    workflow = _workflow_for_incident(db, incident=row)
    current_status = str(workflow.get("status") or "open").strip().lower()
    queued_remediation_run_id: str | None = None
    member_identity: dict[str, str | None] | None = None
    now = _utcnow()

    if (
        payload.action_type in {"assign", "acknowledge", "execute_remediation"}
        and current_status == "resolved"
    ):
        raise HTTPException(
            status_code=409, detail="Incident is resolved. Reopen before continuing."
        )
    if payload.action_type == "resolve" and current_status == "resolved":
        raise HTTPException(status_code=409, detail="Incident is already resolved.")

    if payload.action_type == "assign":
        if not payload.assignee_user_id:
            raise HTTPException(status_code=400, detail="assignee_user_id is required for assign")
        try:
            member_identity = require_tenant_member_identity(
                db, tenant_id=tenant.id, assignee_user_id=payload.assignee_user_id
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=row.incident_key,
            action="assign",
            actor=admin_actor,
            assignee=payload.assignee_user_id,
            silenced_until=None,
            note=payload.note,
        )
        row.state = "acknowledged"
    elif payload.action_type == "suppress":
        if payload.suppress_until is None:
            raise HTTPException(status_code=400, detail="suppress_until is required for suppress")
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=row.incident_key,
            action="silence",
            actor=admin_actor,
            assignee=None,
            silenced_until=payload.suppress_until,
            note=payload.note,
        )
        row.state = "suppressed"
    elif payload.action_type == "acknowledge":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=row.incident_key,
            action="acknowledge",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
        row.state = "acknowledged"
    elif payload.action_type == "resolve":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=row.incident_key,
            action="resolve",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
        row.state = "resolved"
        row.resolved_at = now
        for queue_item in db.scalars(
            select(IncidentActionQueue).where(
                IncidentActionQueue.tenant_id == tenant.id,
                IncidentActionQueue.incident_id == row.id,
                IncidentActionQueue.queue_type == "critical_incident",
                IncidentActionQueue.status == "pending",
            )
        ):
            queue_item.status = "dismissed"
            queue_item.decided_by = admin_actor
            queue_item.decided_at = now
            queue_item.updated_at = now
            db.add(queue_item)
    elif payload.action_type == "reopen":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=row.incident_key,
            action="reopen",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
        row.state = "new"
        row.resolved_at = None
    elif payload.action_type == "add_note":
        patch_incident_state(
            db,
            tenant_id=tenant.id,
            incident_id=row.incident_key,
            action="add_note",
            actor=admin_actor,
            assignee=None,
            silenced_until=None,
            note=payload.note,
        )
    elif payload.action_type == "execute_remediation":
        if not payload.remediation_id:
            raise HTTPException(status_code=400, detail="remediation_id is required")
        try:
            remediation_uuid = uuid.UUID(payload.remediation_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid remediation_id") from exc
        playbook = db.get(RemediationPlaybook, remediation_uuid)
        if playbook is None or playbook.tenant_id != tenant.id:
            raise HTTPException(status_code=404, detail="Remediation not found")
        entity = dict(row.entity_json or {})
        device_id = payload.params.get("device_id") if payload.params else None
        if not device_id:
            device_id = payload.params.get("device") if payload.params else None
        if not device_id:
            device_id = entity.get("device_id")
        if not device_id:
            raise HTTPException(status_code=400, detail="No device scope found for remediation")
        try:
            playbook_run = queue_playbook_run(
                db,
                tenant_id=tenant.id,
                playbook=playbook,
                device_id=str(device_id),
                incident=row,
                actor=admin_actor,
                note=payload.note,
                params=payload.params,
                resource_type=payload.resource_type,
                resource_id=payload.resource_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        queued_remediation_run_id = str(playbook_run.id)
        row.state = "in_progress"
    else:
        raise HTTPException(status_code=400, detail="Unsupported action_type")

    row.updated_at = now
    db.add(row)
    action_row = append_incident_action(
        db,
        tenant_id=tenant.id,
        incident=row,
        action_type=payload.action_type,
        actor_id=admin_actor,
        reason=payload.reason,
        note=payload.note,
        payload_json=jsonable_encoder(payload.model_dump(exclude_none=True)),
        result_json={"queued_remediation_run_id": queued_remediation_run_id},
        playbook_run_id=(
            uuid.UUID(queued_remediation_run_id) if queued_remediation_run_id else None
        ),
    )

    if str(row.severity).lower() == "critical" and row.state in {"new", "triaging", "in_progress"}:
        create_or_update_queue_item(
            db,
            tenant_id=tenant.id,
            queue_type="critical_incident",
            status="pending",
            risk_level="critical",
            title=row.title,
            incident_id=row.id,
            reason=row.detail,
            assignee=payload.assignee_user_id,
            requested_by=admin_actor,
        )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="incident_center.action",
        target_type="incident",
        target_id=str(row.id),
        data={
            "action_type": payload.action_type,
            "queued_remediation_run_id": queued_remediation_run_id,
            "action_id": str(action_row.id),
            "assignee_user_id": payload.assignee_user_id,
            "assignee_display_name": member_identity.get("display_name")
            if member_identity is not None
            else None,
            "assignee_email": member_identity.get("email") if member_identity is not None else None,
        },
    )
    db.commit()
    db.refresh(row)

    return IncidentCenterActionResponse(
        incident=_to_incident(db, row),
        queued_remediation_run_id=queued_remediation_run_id,
        queued_playbook_run_id=queued_remediation_run_id,
        message="Remediation queued" if queued_remediation_run_id else "Action applied",
    )


@router.get(
    "/admin/incident-center/action-queue",
    response_model=IncidentCenterActionQueueResponse,
    dependencies=[Depends(require_admin)],
)
def get_incident_center_action_queue(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
) -> IncidentCenterActionQueueResponse:
    rows = list_queue_items(db, tenant_id=tenant.id, limit=limit)
    items = [_to_queue_item(db, row) for row in rows]
    return IncidentCenterActionQueueResponse(items=items, total=len(items))


@router.post(
    "/admin/incident-center/action-queue/{queue_item_id}/approve",
    response_model=IncidentCenterQueueDecisionResponse,
)
def approve_queue_item(
    request: Request,
    payload: IncidentCenterQueueDecisionRequest,
    queue_item_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IncidentCenterQueueDecisionResponse:
    try:
        row = decide_queue_item(
            db,
            tenant_id=tenant.id,
            queue_item_id=queue_item_id,
            decision="approved",
            actor_id=admin_actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if row.incident_id:
        incident = db.get(IncidentRecord, row.incident_id)
        if incident is not None:
            append_incident_action(
                db,
                tenant_id=tenant.id,
                incident=incident,
                action_type="queue_approved",
                actor_id=admin_actor,
                note=payload.note,
                payload_json={"queue_item_id": str(row.id)},
            )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="incident_center.queue.approve",
        target_type="incident_queue",
        target_id=str(row.id),
        data={"note": payload.note},
    )
    db.commit()
    return IncidentCenterQueueDecisionResponse(
        item=_to_queue_item(db, row), message="Queue item approved"
    )


@router.post(
    "/admin/incident-center/action-queue/{queue_item_id}/reject",
    response_model=IncidentCenterQueueDecisionResponse,
)
def reject_queue_item(
    request: Request,
    payload: IncidentCenterQueueDecisionRequest,
    queue_item_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IncidentCenterQueueDecisionResponse:
    try:
        row = decide_queue_item(
            db,
            tenant_id=tenant.id,
            queue_item_id=queue_item_id,
            decision="rejected",
            actor_id=admin_actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="incident_center.queue.reject",
        target_type="incident_queue",
        target_id=str(row.id),
        data={"note": payload.note},
    )
    db.commit()
    return IncidentCenterQueueDecisionResponse(
        item=_to_queue_item(db, row), message="Queue item rejected"
    )


@router.post(
    "/admin/incident-center/action-queue/{queue_item_id}/dismiss",
    response_model=IncidentCenterQueueDecisionResponse,
)
def dismiss_queue_item(
    request: Request,
    payload: IncidentCenterQueueDecisionRequest,
    queue_item_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IncidentCenterQueueDecisionResponse:
    try:
        row = decide_queue_item(
            db,
            tenant_id=tenant.id,
            queue_item_id=queue_item_id,
            decision="dismissed",
            actor_id=admin_actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="incident_center.queue.dismiss",
        target_type="incident_queue",
        target_id=str(row.id),
        data={"note": payload.note},
    )
    db.commit()
    return IncidentCenterQueueDecisionResponse(
        item=_to_queue_item(db, row), message="Queue item dismissed"
    )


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
        items=[_to_catalog_item(row) for row in rows], total=len(rows)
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
    normalized_resource_type = payload.resource_type.strip().lower()
    normalized_resource_id = payload.resource_id.strip().lower()
    row = RemediationPlaybook(
        tenant_id=tenant.id,
        resource_type=normalized_resource_type,
        resource_id=normalized_resource_id,
        fix_script_id=None,
        fix_params_json={},
        enabled=payload.enabled,
        created_by=admin_actor,
    )
    actions_payload = [action.model_dump(exclude_none=True) for action in payload.actions]
    merge_legacy_payload(
        playbook=row,
        actions=actions_payload,
        fix_script_id=payload.fix_script_id,
        fix_params_json=payload.fix_params_json or {},
    )
    db.add(row)
    db.flush()
    # Seed persisted multi-binding graph with a default resource binding.
    db.add(
        RemediationBinding(
            tenant_id=tenant.id,
            trigger_type="resource",
            trigger_value=f"{row.resource_type}:{row.resource_id}",
            remediation_playbook_id=row.id,
            enabled=bool(row.enabled),
            priority=100,
            conditions_json={},
        )
    )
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
    return _to_catalog_item(row)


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
    actions_payload = (
        [action.model_dump(exclude_none=True) for action in payload.actions]
        if payload.actions is not None
        else None
    )
    merge_legacy_payload(
        playbook=row,
        actions=actions_payload,
        fix_script_id=patch.get("fix_script_id"),
        fix_params_json=patch.get("fix_params_json"),
    )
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
    return _to_catalog_item(row)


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
        fix_script_id=None,
        fix_params_json={},
        enabled=source.enabled,
        created_by=admin_actor,
    )
    merge_legacy_payload(
        playbook=clone,
        actions=actions_for_playbook(source),
        fix_script_id=str(source.fix_script_id) if source.fix_script_id else None,
        fix_params_json=extract_legacy_fix_params(source.fix_params_json),
    )
    db.add(clone)
    db.flush()
    db.add(
        RemediationBinding(
            tenant_id=tenant.id,
            trigger_type="resource",
            trigger_value=f"{clone.resource_type}:{clone.resource_id}",
            remediation_playbook_id=clone.id,
            enabled=bool(clone.enabled),
            priority=100,
            conditions_json={},
        )
    )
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
    return _to_catalog_item(clone)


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
            select(RemediationBinding)
            .where(RemediationBinding.tenant_id == tenant.id)
            .order_by(RemediationBinding.priority.asc(), RemediationBinding.updated_at.desc())
            .limit(1000)
        )
    )
    items = []
    for row in rows:
        playbook = db.get(RemediationPlaybook, row.remediation_playbook_id)
        if playbook is None:
            continue
        items.append(
            RemediationBindingOut(
                binding_id=str(row.id),
                trigger_type=row.trigger_type,
                trigger_value=row.trigger_value,
                remediation_id=str(playbook.id),
                resource_type=playbook.resource_type,
                resource_id=playbook.resource_id,
                enabled=bool(row.enabled),
                priority=int(row.priority or 100),
                conditions=row.conditions_json or {},
            )
        )
    return RemediationBindingListResponse(items=items, total=len(items))


@router.put("/admin/remediation/bindings/{binding_id}", response_model=RemediationBindingOut)
def upsert_remediation_binding(
    request: Request,
    payload: RemediationBindingPatch,
    binding_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationBindingOut:
    row = db.scalar(
        select(RemediationBinding).where(
            RemediationBinding.id == binding_id,
            RemediationBinding.tenant_id == tenant.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Binding not found")
    patch = payload.model_dump(exclude_none=True)
    if "enabled" in patch:
        row.enabled = bool(patch["enabled"])
    if "priority" in patch:
        row.priority = max(1, int(patch["priority"]))
    if "actions" in patch or "fix_script_id" in patch or "fix_params_json" in patch:
        playbook = db.get(RemediationPlaybook, row.remediation_playbook_id)
        if playbook is not None:
            actions_payload = patch.get("actions")
            merge_legacy_payload(
                playbook=playbook,
                actions=actions_payload,
                fix_script_id=patch.get("fix_script_id"),
                fix_params_json=patch.get("fix_params_json"),
            )
            db.add(playbook)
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
    playbook = db.get(RemediationPlaybook, row.remediation_playbook_id)
    if playbook is None:
        raise HTTPException(status_code=404, detail="Remediation not found")
    return RemediationBindingOut(
        binding_id=str(row.id),
        trigger_type=row.trigger_type,
        trigger_value=row.trigger_value,
        remediation_id=str(playbook.id),
        resource_type=playbook.resource_type,
        resource_id=playbook.resource_id,
        enabled=bool(row.enabled),
        priority=int(row.priority or 100),
        conditions=row.conditions_json or {},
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
    _ensure_materialized(db, tenant=tenant, admin_actor=admin_actor, window=window)

    try:
        remediation_uuid = uuid.UUID(payload.remediation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid remediation_id") from exc
    playbook = db.get(RemediationPlaybook, remediation_uuid)
    if playbook is None or playbook.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Remediation not found")

    incident = None
    if payload.incident_id:
        incident = get_incident_record(db, tenant_id=tenant.id, incident_id=payload.incident_id)
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found")

    device_id = payload.device_id
    if not device_id and incident is not None:
        entity = dict(incident.entity_json or {})
        device_id = entity.get("device_id")
    if not device_id:
        raise HTTPException(status_code=400, detail="device_id is required")

    try:
        row = queue_playbook_run(
            db,
            tenant_id=tenant.id,
            playbook=playbook,
            device_id=str(device_id),
            incident=incident,
            actor=admin_actor,
            note=payload.note,
            params=payload.params,
            resource_type=payload.resource_type,
            resource_id=payload.resource_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if incident is not None:
        append_incident_action(
            db,
            tenant_id=tenant.id,
            incident=incident,
            action_type="execute_remediation",
            actor_id=admin_actor,
            note=payload.note,
            payload_json=payload.model_dump(exclude_none=True),
            result_json={"remediation_run_id": str(row.id)},
            playbook_run_id=row.id,
        )
        incident.state = "in_progress"
        incident.updated_at = _utcnow()
        db.add(incident)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation.execute",
        target_type="remediation",
        target_id=payload.remediation_id,
        data={
            "remediation_run_id": str(row.id),
            "incident_id": payload.incident_id,
            "device_id": str(row.device_id),
        },
    )
    db.commit()
    return RemediationExecuteResponse(
        remediation_run_id=str(row.id),
        playbook_run_id=str(row.id),
        status=row.status,
        message="Remediation execution queued",
    )
