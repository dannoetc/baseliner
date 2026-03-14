from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from baseliner_server.services.dashboard_triage import (
    filter_triage_items,
    merge_with_state,
    summary_counts,
    synthesize_incidents,
    upsert_triage_state,
)


def _normalize_status(status: str) -> str:
    if status == "snoozed":
        return "silenced"
    return status


def _denormalize_status(status: str) -> str:
    if status == "silenced":
        return "snoozed"
    return status


def _normalize_item(item: dict[str, Any]) -> dict[str, Any]:
    workflow = dict(item.get("workflow") or {})
    normalized = dict(item)
    normalized["workflow"] = {
        "status": _normalize_status(str(workflow.get("status") or "open")),
        "assignee": workflow.get("assignee"),
        "silenced_until": workflow.get("snoozed_until"),
        "note": workflow.get("note"),
        "last_action_by": workflow.get("last_action_by"),
        "last_action_at": workflow.get("last_action_at"),
    }
    return normalized


def _sort_items(items: list[dict[str, Any]], sort: str) -> list[dict[str, Any]]:
    if sort == "priority_asc":
        return sorted(items, key=lambda i: int(i.get("priority_score") or 0))
    if sort == "event_desc":
        return sorted(
            items,
            key=lambda i: i.get("evidence", {}).get("event_ts") or datetime.min,
            reverse=True,
        )
    if sort == "event_asc":
        return sorted(
            items,
            key=lambda i: i.get("evidence", {}).get("event_ts") or datetime.min,
        )
    # default priority_desc
    return sorted(items, key=lambda i: int(i.get("priority_score") or 0), reverse=True)


def _apply_filters(
    items: list[dict[str, Any]],
    *,
    status: str,
    severity: str,
    assignee: str,
    silenced: str,
    search: str,
    current_actor: str,
) -> list[dict[str, Any]]:
    normalized_items = [_normalize_item(item) for item in items]
    out = normalized_items

    if status == "active":
        out = [
            item
            for item in out
            if item.get("workflow", {}).get("status") in {"open", "acknowledged"}
        ]
    else:
        triage_status = _denormalize_status(status)
        triage_assignee = "all" if assignee == "unassigned" else assignee
        base = filter_triage_items(
            items,
            status=triage_status,
            severity=severity,
            assignee=triage_assignee,
            current_actor=current_actor,
        )
        out = [_normalize_item(item) for item in base]

    if assignee == "unassigned":
        out = [item for item in out if not item.get("workflow", {}).get("assignee")]

    if silenced == "yes":
        out = [item for item in out if item.get("workflow", {}).get("status") == "silenced"]
    elif silenced == "no":
        out = [item for item in out if item.get("workflow", {}).get("status") != "silenced"]

    query = search.strip().lower()
    if query:
        out = [
            item
            for item in out
            if query in str(item.get("incident_id") or "").lower()
            or query in str(item.get("title") or "").lower()
            or query in str(item.get("detail") or "").lower()
            or query in str(item.get("entity", {}).get("hostname") or "").lower()
        ]
    return out


def _normalize_summary(summary: dict[str, int]) -> dict[str, int]:
    normalized = dict(summary)
    silenced = int(normalized.get("snoozed") or 0)
    normalized["silenced"] = silenced
    return normalized


def list_incidents(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window: str,
    status: str,
    severity: str,
    assignee: str,
    silenced: str,
    search: str,
    sort: str,
    limit: int,
    offset: int,
    current_actor: str,
) -> dict[str, Any]:
    incidents = synthesize_incidents(db, tenant_id=tenant_id, window=window)
    merged = merge_with_state(db, tenant_id=tenant_id, incidents=incidents)
    filtered = _apply_filters(
        merged,
        status=status,
        severity=severity,
        assignee=assignee,
        silenced=silenced,
        search=search,
        current_actor=current_actor,
    )
    sorted_items = _sort_items(filtered, sort)
    total = len(sorted_items)
    page = sorted_items[offset : offset + limit]
    return {
        "items": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "summary": _normalize_summary(summary_counts(sorted_items)),
    }


def get_incident(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incident_id: str,
    window: str,
    current_actor: str,
) -> dict[str, Any] | None:
    incidents = synthesize_incidents(db, tenant_id=tenant_id, window=window)
    merged = merge_with_state(db, tenant_id=tenant_id, incidents=incidents)
    normalized = _apply_filters(
        merged,
        status="all",
        severity="all",
        assignee="all",
        silenced="all",
        search="",
        current_actor=current_actor,
    )
    return next((item for item in normalized if item.get("incident_id") == incident_id), None)


def incident_summary(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window: str,
    status: str,
    severity: str,
    assignee: str,
    silenced: str,
    search: str,
    sort: str,
    current_actor: str,
) -> dict[str, int]:
    incidents = synthesize_incidents(db, tenant_id=tenant_id, window=window)
    merged = merge_with_state(db, tenant_id=tenant_id, incidents=incidents)
    filtered = _apply_filters(
        merged,
        status=status,
        severity=severity,
        assignee=assignee,
        silenced=silenced,
        search=search,
        current_actor=current_actor,
    )
    sorted_items = _sort_items(filtered, sort)
    return _normalize_summary(summary_counts(sorted_items))


def patch_incident_state(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incident_id: str,
    action: str,
    actor: str,
    assignee: str | None,
    silenced_until: datetime | None,
    note: str | None,
) -> None:
    incident_type = "device_risk"
    if ":" in incident_id:
        parts = incident_id.split(":")
        if len(parts) >= 3:
            incident_type = parts[-1]

    mapped_action = action
    mapped_snoozed_until = None
    if action == "silence":
        mapped_action = "snooze"
        mapped_snoozed_until = silenced_until
    elif action == "unsilence":
        mapped_action = "reopen"

    upsert_triage_state(
        db,
        tenant_id=tenant_id,
        incident_key=incident_id,
        incident_type=incident_type,
        action=mapped_action,
        actor=actor,
        assignee=assignee,
        snoozed_until=mapped_snoozed_until,
        note=note,
    )
