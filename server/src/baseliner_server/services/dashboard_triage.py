from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import DashboardTriageState, Device, DeviceStatus, Run


@dataclass
class SynthIncident:
    incident_key: str
    incident_type: str
    severity: str
    title: str
    detail: str
    priority_score: int
    device_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    hostname: str | None = None
    event_ts: datetime | None = None
    failed_runs_24h: int = 0
    stale_minutes: int | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _severity_weight(value: str) -> int:
    if value == "Critical":
        return 3
    if value == "Warning":
        return 2
    return 1


def _status_active(status: str, snoozed_until: datetime | None, now: datetime) -> str:
    if status == "snoozed" and snoozed_until is not None:
        snoozed_until_aware = _coerce_aware(snoozed_until)
        if snoozed_until_aware is not None and snoozed_until_aware > now:
            return "snoozed"
        return "open"
    return status


def synthesize_incidents(db: Session, *, tenant_id: uuid.UUID, window: str) -> list[SynthIncident]:
    now = utcnow()
    stale_warn_minutes = 30
    stale_crit_minutes = 90

    window_hours = 24 if window == "24h" else 24 * 7
    window_start = now - timedelta(hours=window_hours)
    fail24_start = now - timedelta(hours=24)

    device_rows = list(
        db.scalars(
            select(Device).where(
                Device.tenant_id == tenant_id,
                Device.status == DeviceStatus.active,
            )
        ).all()
    )

    failed_rows = list(
        db.execute(
            select(
                Run.device_id,
                func.count(Run.id).label("failed_count"),
                func.max(Run.started_at).label("last_failed_at"),
            )
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= fail24_start,
                Run.status == "failed",
            )
            .group_by(Run.device_id)
        ).all()
    )

    failed_by_device = {
        row.device_id: {
            "failed_count": int(row.failed_count or 0),
            "last_failed_at": row.last_failed_at,
        }
        for row in failed_rows
    }

    latest_failed_run_ids: dict[uuid.UUID, uuid.UUID] = {}
    for row in db.scalars(
        select(Run)
        .where(
            Run.tenant_id == tenant_id,
            Run.started_at >= fail24_start,
            Run.status == "failed",
        )
        .order_by(desc(Run.started_at))
    ).all():
        if row.device_id not in latest_failed_run_ids:
            latest_failed_run_ids[row.device_id] = row.id

    incidents: list[SynthIncident] = []

    for device in device_rows:
        last_seen = _coerce_aware(device.last_seen_at)
        stale_minutes = None
        if last_seen is not None:
            stale_minutes = max(0, int((now - last_seen).total_seconds() // 60))

        fail_meta = failed_by_device.get(device.id, {"failed_count": 0, "last_failed_at": None})
        failed_count = int(fail_meta["failed_count"])
        last_failed_at = _coerce_aware(fail_meta["last_failed_at"])

        severity = "Info"
        reasons: list[str] = []

        if stale_minutes is not None and stale_minutes >= stale_crit_minutes:
            severity = "Critical"
            reasons.append(f"stale {stale_minutes}m")
        elif stale_minutes is not None and stale_minutes >= stale_warn_minutes:
            severity = "Warning"
            reasons.append(f"stale {stale_minutes}m")

        if failed_count >= 3:
            severity = "Critical"
            reasons.append(f"{failed_count} failed runs in 24h")
        elif failed_count >= 1 and severity == "Info":
            severity = "Warning"
            reasons.append(f"{failed_count} failed run in 24h")

        if not reasons:
            continue

        event_ts = last_failed_at or last_seen or now
        if event_ts < window_start:
            continue

        score = _severity_weight(severity) * 50
        if stale_minutes is not None:
            score += min(30, stale_minutes // 10)
        if failed_count > 1:
            score += failed_count * 8

        incident_key = f"device:{device.id}:triage"
        incidents.append(
            SynthIncident(
                incident_key=incident_key,
                incident_type="device_risk",
                severity=severity,
                title=device.hostname or device.device_key,
                detail=" • ".join(reasons),
                priority_score=int(score),
                device_id=device.id,
                run_id=latest_failed_run_ids.get(device.id),
                hostname=device.hostname or device.device_key,
                event_ts=event_ts,
                failed_runs_24h=failed_count,
                stale_minutes=stale_minutes,
            )
        )

    incidents.sort(key=lambda item: item.priority_score, reverse=True)
    return incidents


def merge_with_state(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incidents: list[SynthIncident],
) -> list[dict]:
    now = utcnow()
    keys = [item.incident_key for item in incidents]
    state_by_key: dict[str, DashboardTriageState] = {}
    if keys:
        rows = list(
            db.scalars(
                select(DashboardTriageState).where(
                    DashboardTriageState.tenant_id == tenant_id,
                    DashboardTriageState.incident_key.in_(keys),
                )
            ).all()
        )
        state_by_key = {row.incident_key: row for row in rows}

    merged: list[dict] = []
    for item in incidents:
        state = state_by_key.get(item.incident_key)
        status = "open"
        assignee = None
        snoozed_until = None
        note = None
        last_action_by = None
        last_action_at = None

        if state is not None:
            status = _status_active(state.status, state.snoozed_until, now)
            assignee = state.assignee
            snoozed_until = state.snoozed_until
            note = state.note
            last_action_by = state.last_action_by
            last_action_at = state.last_action_at

            # reopen previously resolved incidents on fresh evidence
            if status == "resolved" and item.event_ts and last_action_at:
                event_ts_aware = _coerce_aware(item.event_ts)
                last_action_at_aware = _coerce_aware(last_action_at)
                if (
                    event_ts_aware is not None
                    and last_action_at_aware is not None
                    and event_ts_aware > last_action_at_aware
                ):
                    status = "open"

        merged.append(
            {
                "incident_id": item.incident_key,
                "incident_key": item.incident_key,
                "incident_type": item.incident_type,
                "severity": item.severity,
                "title": item.title,
                "detail": item.detail,
                "priority_score": item.priority_score,
                "entity": {
                    "device_id": str(item.device_id) if item.device_id else None,
                    "run_id": str(item.run_id) if item.run_id else None,
                    "hostname": item.hostname,
                },
                "evidence": {
                    "event_ts": item.event_ts,
                    "failed_runs_24h": item.failed_runs_24h,
                    "stale_minutes": item.stale_minutes,
                },
                "workflow": {
                    "status": status,
                    "assignee": assignee,
                    "snoozed_until": snoozed_until,
                    "note": note,
                    "last_action_by": last_action_by,
                    "last_action_at": last_action_at,
                },
            }
        )

    return merged


def upsert_triage_state(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    incident_key: str,
    incident_type: str,
    action: str,
    actor: str,
    assignee: str | None = None,
    snoozed_until: datetime | None = None,
    note: str | None = None,
) -> DashboardTriageState:
    row = db.scalar(
        select(DashboardTriageState).where(
            DashboardTriageState.tenant_id == tenant_id,
            DashboardTriageState.incident_key == incident_key,
        )
    )
    if row is None:
        row = DashboardTriageState(
            tenant_id=tenant_id,
            incident_key=incident_key,
            incident_type=incident_type,
            status="open",
            last_action_by=actor,
            last_action_at=utcnow(),
        )
        db.add(row)

    now = utcnow()
    if action == "acknowledge":
        row.status = "acknowledged"
    elif action == "snooze":
        row.status = "snoozed"
        row.snoozed_until = snoozed_until
    elif action == "assign":
        row.assignee = assignee
        # Assigning ownership moves active work into acknowledged unless terminal/snoozed.
        if row.status not in {"resolved", "snoozed"}:
            row.status = "acknowledged"
    elif action == "resolve":
        row.status = "resolved"
    elif action == "reopen":
        row.status = "open"
    elif action == "add_note":
        pass

    if note is not None:
        row.note = note

    row.last_action_by = actor
    row.last_action_at = now
    row.updated_at = now
    db.flush()
    return row


def filter_triage_items(
    items: list[dict],
    *,
    status: str,
    severity: str,
    assignee: str,
    current_actor: str,
) -> list[dict]:
    out = items

    if status != "all":
        out = [item for item in out if item["workflow"]["status"] == status]

    if severity != "all":
        wanted = severity.capitalize()
        out = [item for item in out if item["severity"] == wanted]

    if assignee == "me":
        out = [item for item in out if item["workflow"]["assignee"] == current_actor]
    elif assignee != "all":
        out = [item for item in out if item["workflow"]["assignee"] == assignee]

    out.sort(key=lambda item: item["priority_score"], reverse=True)
    return out


def summary_counts(items: list[dict]) -> dict[str, int]:
    counts = {
        "total": len(items),
        "critical": 0,
        "warning": 0,
        "info": 0,
        "open": 0,
        "acknowledged": 0,
        "snoozed": 0,
        "resolved": 0,
    }
    for item in items:
        sev = str(item.get("severity") or "").lower()
        if sev in counts:
            counts[sev] += 1
        status = str(item.get("workflow", {}).get("status") or "").lower()
        if status in counts:
            counts[status] += 1
    return counts
