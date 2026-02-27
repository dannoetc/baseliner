from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    Device,
    IncidentAction,
    IncidentActionQueue,
    IncidentRecord,
    RemediationBinding,
    RemediationPlaybook,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
    RunItem,
)
from baseliner_server.services.incidents import list_incidents

_PLAYBOOK_STEP_ORDER = [
    "retry_run",
    "run_fix_script",
    "retry_run_validate",
    "collect_diagnostics",
    "emit_webhook",
]


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _incident_class(incident_type: str) -> str:
    normalized = (incident_type or "").strip().lower()
    if normalized in {"device_risk", "device_health"}:
        return "device_health"
    if normalized in {"integration_finding"}:
        return "integration_finding"
    if normalized in {"automation_failure"}:
        return "automation_failure"
    return normalized or "unknown"


def _workflow_to_state(status: str) -> str:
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
    if isinstance(stale, str) and stale.isdigit():
        stale = int(stale)
    stale_bonus = 0
    if isinstance(stale, int):
        stale_bonus = min(20, stale // 20)
    base = 45
    if severity == "Critical":
        base = 75
    elif severity == "Warning":
        base = 60
    return max(35, min(99, base + failed_runs * 5 + stale_bonus))


def _runitem_failed(row: RunItem) -> bool:
    for step_status in (row.status_remediate, row.status_validate):
        value = str(getattr(step_status, "value", step_status) or "").lower()
        if value in {"fail", "failed"}:
            return True
    if isinstance(row.error, dict) and row.error.get("type"):
        return True
    return row.compliant_after is False


def infer_resource_for_incident(
    db: Session,
    *,
    incident: IncidentRecord,
) -> tuple[str, str]:
    entity = dict(incident.entity_json or {})
    run_id = entity.get("run_id")
    if run_id:
        try:
            run_uuid = uuid.UUID(str(run_id))
        except ValueError:
            run_uuid = None
        if run_uuid:
            run_items = list(
                db.scalars(
                    select(RunItem)
                    .where(RunItem.run_id == run_uuid)
                    .order_by(RunItem.ordinal.asc())
                )
            )
            for item in run_items:
                if _runitem_failed(item):
                    return item.resource_type, item.resource_id
    device_id = entity.get("device_id")
    if device_id:
        return "device.health", str(device_id)
    return incident.incident_type or "unknown", incident.incident_key


def materialize_incident_records(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    current_actor: str,
    window: str = "24h",
) -> list[IncidentRecord]:
    payload = list_incidents(
        db,
        tenant_id=tenant_id,
        window=window,
        status="all",
        severity="all",
        assignee="all",
        silenced="all",
        search="",
        sort="priority_desc",
        limit=500,
        offset=0,
        current_actor=current_actor,
    )
    items = list(payload.get("items") or [])
    keys = [str(item.get("incident_key") or item.get("incident_id") or "") for item in items]
    rows = list(
        db.scalars(
            select(IncidentRecord).where(
                IncidentRecord.tenant_id == tenant_id,
                IncidentRecord.incident_key.in_(keys),
            )
        )
    )
    by_key = {row.incident_key: row for row in rows}
    now = _utcnow_naive()
    out: list[IncidentRecord] = []
    for item in items:
        incident_key = str(item.get("incident_key") or item.get("incident_id") or "").strip()
        if not incident_key:
            continue
        row = by_key.get(incident_key)
        workflow = dict(item.get("workflow") or {})
        evidence = _json_safe(dict(item.get("evidence") or {}))
        event_ts = evidence.get("event_ts")
        if isinstance(event_ts, datetime):
            event_ts = event_ts.astimezone(timezone.utc).replace(tzinfo=None)
        if isinstance(event_ts, str):
            try:
                event_ts = datetime.fromisoformat(event_ts.replace("Z", "+00:00")).replace(
                    tzinfo=None
                )
            except Exception:
                event_ts = None
        entity = _json_safe(dict(item.get("entity") or {}))
        if row is None:
            row = IncidentRecord(
                tenant_id=tenant_id,
                incident_key=incident_key,
                incident_type=str(item.get("incident_type") or "unknown"),
                incident_class=_incident_class(str(item.get("incident_type") or "")),
                state=_workflow_to_state(str(workflow.get("status") or "open")),
                severity=str(item.get("severity") or "Info"),
                priority_score=int(item.get("priority_score") or 0),
                confidence_score=_confidence_score(item),
                title=str(item.get("title") or incident_key),
                detail=str(item.get("detail") or ""),
                entity_json=entity,
                evidence_json=evidence,
                first_seen_at=event_ts or now,
                last_seen_at=event_ts or now,
            )
        else:
            row.incident_type = str(item.get("incident_type") or row.incident_type)
            row.incident_class = _incident_class(row.incident_type)
            row.state = _workflow_to_state(str(workflow.get("status") or "open"))
            row.severity = str(item.get("severity") or row.severity)
            row.priority_score = int(item.get("priority_score") or 0)
            row.confidence_score = _confidence_score(item)
            row.title = str(item.get("title") or row.title)
            row.detail = str(item.get("detail") or "")
            row.entity_json = entity
            row.evidence_json = evidence
            row.last_seen_at = event_ts or now
            if row.first_seen_at is None:
                row.first_seen_at = event_ts or now
        if row.state in {"resolved", "closed"} and row.resolved_at is None:
            row.resolved_at = now
        if row.state not in {"resolved", "closed"}:
            row.resolved_at = None
        row.updated_at = now
        db.add(row)
        out.append(row)
    db.flush()
    return out


def list_incident_records(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    status: str = "all",
    severity: str = "all",
    search: str = "",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[IncidentRecord], int]:
    stmt = select(IncidentRecord).where(IncidentRecord.tenant_id == tenant_id)
    if status != "all":
        if status == "open":
            stmt = stmt.where(IncidentRecord.state.in_(["new", "triaging", "in_progress"]))
        elif status == "silenced":
            stmt = stmt.where(IncidentRecord.state == "suppressed")
        else:
            stmt = stmt.where(IncidentRecord.state == status)
    if severity != "all":
        stmt = stmt.where(IncidentRecord.severity == severity.capitalize())
    query = search.strip().lower()
    if query:
        needle = f"%{query}%"
        stmt = stmt.where(
            (IncidentRecord.title.ilike(needle))
            | (IncidentRecord.detail.ilike(needle))
            | (IncidentRecord.incident_key.ilike(needle))
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(
                IncidentRecord.priority_score.desc(),
                IncidentRecord.last_seen_at.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
    )
    return rows, total


def get_incident_record(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incident_id: str,
) -> IncidentRecord | None:
    try:
        incident_uuid = uuid.UUID(str(incident_id))
    except ValueError:
        incident_uuid = None
    if incident_uuid is not None:
        row = db.scalar(
            select(IncidentRecord).where(
                IncidentRecord.tenant_id == tenant_id,
                IncidentRecord.id == incident_uuid,
            )
        )
        if row is not None:
            return row
    return db.scalar(
        select(IncidentRecord).where(
            IncidentRecord.tenant_id == tenant_id,
            IncidentRecord.incident_key == incident_id,
        )
    )


def append_incident_action(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incident: IncidentRecord,
    action_type: str,
    actor_id: str | None,
    reason: str | None = None,
    note: str | None = None,
    payload_json: dict[str, Any] | None = None,
    result_json: dict[str, Any] | None = None,
    playbook_run_id: uuid.UUID | None = None,
) -> IncidentAction:
    row = IncidentAction(
        tenant_id=tenant_id,
        incident_id=incident.id,
        action_type=action_type,
        actor_id=actor_id,
        actor_type="admin",
        reason=reason,
        note=note,
        payload_json=payload_json or {},
        result_json=result_json or {},
        playbook_run_id=playbook_run_id,
    )
    db.add(row)
    db.flush()
    return row


def create_or_update_queue_item(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    queue_type: str,
    status: str,
    risk_level: str,
    title: str,
    incident_id: uuid.UUID | None = None,
    playbook_run_id: uuid.UUID | None = None,
    reason: str | None = None,
    assignee: str | None = None,
    requested_by: str | None = None,
) -> IncidentActionQueue:
    row: IncidentActionQueue | None = None
    if playbook_run_id is not None:
        row = db.scalar(
            select(IncidentActionQueue).where(
                IncidentActionQueue.tenant_id == tenant_id,
                IncidentActionQueue.playbook_run_id == playbook_run_id,
            )
        )
    if row is None and incident_id is not None:
        row = db.scalar(
            select(IncidentActionQueue).where(
                IncidentActionQueue.tenant_id == tenant_id,
                IncidentActionQueue.incident_id == incident_id,
                IncidentActionQueue.queue_type == queue_type,
                IncidentActionQueue.status == "pending",
            )
        )
    if row is None:
        row = IncidentActionQueue(
            tenant_id=tenant_id,
            incident_id=incident_id,
            playbook_run_id=playbook_run_id,
            queue_type=queue_type,
            status=status,
            risk_level=risk_level,
            title=title,
            reason=reason,
            assignee=assignee,
            requested_by=requested_by,
        )
    else:
        row.queue_type = queue_type
        row.status = status
        row.risk_level = risk_level
        row.title = title
        row.reason = reason
        row.assignee = assignee
        row.requested_by = requested_by or row.requested_by
        row.updated_at = _utcnow_naive()
    db.add(row)
    db.flush()
    return row


def decide_queue_item(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    queue_item_id: str,
    decision: str,
    actor_id: str,
) -> IncidentActionQueue:
    try:
        queue_uuid = uuid.UUID(str(queue_item_id))
    except ValueError as exc:
        raise ValueError("invalid queue item id") from exc
    row = db.scalar(
        select(IncidentActionQueue).where(
            IncidentActionQueue.tenant_id == tenant_id,
            IncidentActionQueue.id == queue_uuid,
        )
    )
    if row is None:
        raise LookupError("queue item not found")
    row.status = decision
    row.decided_by = actor_id
    row.decided_at = _utcnow_naive()
    row.updated_at = _utcnow_naive()
    db.add(row)
    db.flush()
    return row


def list_queue_items(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    limit: int = 100,
) -> list[IncidentActionQueue]:
    return list(
        db.scalars(
            select(IncidentActionQueue)
            .where(IncidentActionQueue.tenant_id == tenant_id)
            .order_by(desc(IncidentActionQueue.updated_at))
            .limit(limit)
        )
    )


def recommend_playbooks_for_incident(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incident: IncidentRecord,
) -> list[tuple[RemediationPlaybook, str, int]]:
    resource_type, resource_id = infer_resource_for_incident(db, incident=incident)
    bindings = list(
        db.scalars(
            select(RemediationBinding)
            .where(
                RemediationBinding.tenant_id == tenant_id,
                RemediationBinding.enabled.is_(True),
                RemediationBinding.trigger_type.in_(["incident_class", "resource"]),
                RemediationBinding.trigger_value.in_(
                    [incident.incident_class, f"{resource_type}:{resource_id}"]
                ),
            )
            .order_by(RemediationBinding.priority.asc())
        )
    )
    out: list[tuple[RemediationPlaybook, str, int]] = []
    seen: set[uuid.UUID] = set()
    for binding in bindings:
        if binding.remediation_playbook_id in seen:
            continue
        playbook = db.get(RemediationPlaybook, binding.remediation_playbook_id)
        if playbook is None:
            continue
        seen.add(playbook.id)
        out.append((playbook, "binding", max(65, 95 - min(30, binding.priority // 4))))
    if out:
        return out
    direct = list(
        db.scalars(
            select(RemediationPlaybook).where(
                RemediationPlaybook.tenant_id == tenant_id,
                RemediationPlaybook.enabled.is_(True),
                RemediationPlaybook.resource_type == resource_type,
                RemediationPlaybook.resource_id == resource_id,
            )
        )
    )
    if direct:
        return [(row, "resource_match", 86) for row in direct]
    fallback = list(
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
    return [(row, "fallback", 58) for row in fallback]


def queue_playbook_run(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    playbook: RemediationPlaybook,
    device_id: str,
    incident: IncidentRecord | None,
    actor: str,
    note: str | None,
    params: dict[str, Any] | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
) -> RemediationPlaybookRun:
    try:
        device_uuid = uuid.UUID(str(device_id))
    except ValueError as exc:
        raise ValueError("invalid device_id") from exc
    device = db.get(Device, device_uuid)
    if device is None or device.tenant_id != tenant_id:
        raise LookupError("device not found")
    run_id_value = None
    if incident and incident.entity_json.get("run_id"):
        try:
            run_id_value = uuid.UUID(str(incident.entity_json.get("run_id")))
        except ValueError:
            run_id_value = None
    row = RemediationPlaybookRun(
        tenant_id=tenant_id,
        playbook_id=playbook.id,
        device_id=device_uuid,
        resource_type=resource_type or playbook.resource_type,
        resource_id=resource_id or playbook.resource_id,
        trigger_run_id=run_id_value,
        trigger_reason="manual_incident_action",
        status="queued",
        diagnostic_meta_json={
            "source": "incident_center",
            "incident_id": str(incident.id) if incident else None,
            "note": note,
            "requested_by": actor,
            "params": params or {},
        },
        last_transition_at=_utcnow_naive(),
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
    create_or_update_queue_item(
        db,
        tenant_id=tenant_id,
        queue_type="approval",
        status="pending",
        risk_level="medium",
        title=f"Remediation queued: {row.resource_type}:{row.resource_id}",
        incident_id=incident.id if incident else None,
        playbook_run_id=row.id,
        reason=note or "Awaiting remediation execution",
        requested_by=actor,
    )
    return row


def sync_queue_item_for_playbook_run(
    db: Session,
    *,
    playbook_run: RemediationPlaybookRun,
) -> None:
    if playbook_run.status in {"failed", "paused"} or bool(playbook_run.human_action_required):
        create_or_update_queue_item(
            db,
            tenant_id=playbook_run.tenant_id,
            queue_type="human_action",
            status="pending",
            risk_level="high" if playbook_run.status == "failed" else "medium",
            title=f"Remediation {playbook_run.status}: {playbook_run.resource_type}:{playbook_run.resource_id}",
            incident_id=None,
            playbook_run_id=playbook_run.id,
            reason=playbook_run.human_action_hint or playbook_run.terminal_reason,
        )
        return
    row = db.scalar(
        select(IncidentActionQueue).where(
            IncidentActionQueue.tenant_id == playbook_run.tenant_id,
            IncidentActionQueue.playbook_run_id == playbook_run.id,
            IncidentActionQueue.status == "pending",
        )
    )
    if row is not None:
        row.status = "completed"
        row.updated_at = _utcnow_naive()
        db.add(row)
