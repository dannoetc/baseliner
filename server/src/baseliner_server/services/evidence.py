from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from baseliner_server.core.config import settings
from baseliner_server.db.models import LogEvent, Run
from baseliner_server.services.compliance_controls import resolve_run_item_controls


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _status(value: Any) -> str | None:
    if value is None:
        return None
    return getattr(value, "value", None) or str(value)


def build_evidence_payload(
    db: Session,
    *,
    run_id: str,
    base_url: str | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    run = (
        db.query(Run)
        .options(joinedload(Run.device), joinedload(Run.items))
        .filter(Run.id == run_id)
        .one_or_none()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    device = run.device
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    generated_at = now or _utcnow_naive()
    policy_snapshot = run.policy_snapshot or {}
    summary = run.summary or {}

    items = list(sorted(run.items or [], key=lambda it: int(getattr(it, "ordinal", 0))))
    item_limit = settings.evidence_item_limit
    truncated_items = len(items) > item_limit
    items = items[:item_limit]

    logs_limit = settings.evidence_log_limit
    logs_stmt = (
        select(LogEvent)
        .where(LogEvent.run_id == run.id)
        .order_by(LogEvent.ts.asc())
        .limit(logs_limit + 1)
    )
    logs = list(db.execute(logs_stmt).scalars())
    logs_truncated = len(logs) > logs_limit
    logs = logs[:logs_limit]

    base = (base_url or "").rstrip("/")
    links = {
        "run": f"{base}/logs?tab=runs&runId={run.id}" if base else None,
        "logs": f"{base}/api/v1/admin/logs?run_id={run.id}" if base else None,
        "evidence_json": f"{base}/api/v1/admin/runs/{run.id}/evidence.json" if base else None,
        "evidence_txt": f"{base}/api/v1/admin/runs/{run.id}/evidence.txt" if base else None,
    }

    evidence_items = []
    policy_snapshot = run.policy_snapshot if isinstance(run.policy_snapshot, dict) else {}
    policy_id: uuid.UUID | None = None
    policy_id_raw = policy_snapshot.get("policy_id")
    if policy_id_raw is not None:
        try:
            policy_id = uuid.UUID(str(policy_id_raw))
        except (TypeError, ValueError):
            policy_id = None
    for item in items:
        evidence = item.evidence or {}
        controls = item.controls_json or []
        if not controls:
            controls = resolve_run_item_controls(
                db,
                tenant_id=run.tenant_id,
                policy_id=policy_id,
                policy_snapshot=policy_snapshot,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                reported_controls=None,
            )
        evidence_items.append(
            {
                "ordinal": int(item.ordinal),
                "resource_type": item.resource_type,
                "resource_id": item.resource_id,
                "name": item.name,
                "status_detect": _status(item.status_detect),
                "status_remediate": _status(item.status_remediate),
                "status_validate": _status(item.status_validate),
                "compliant_before": item.compliant_before,
                "compliant_after": item.compliant_after,
                "changed": bool(item.changed),
                "reboot_required": bool(item.reboot_required),
                "observed": evidence.get("observed"),
                "desired": evidence.get("desired"),
                "outcome": {
                    "compliant_before": item.compliant_before,
                    "compliant_after": item.compliant_after,
                },
                "evidence": evidence,
                "controls": controls,
                "error": item.error or {},
                "started_at": item.started_at.isoformat() if item.started_at else None,
                "ended_at": item.ended_at.isoformat() if item.ended_at else None,
            }
        )

    evidence_logs = []
    for log in logs:
        message = log.message
        if message:
            raw = message.encode("utf-8", errors="replace")
            if len(raw) > settings.evidence_log_message_bytes:
                message = raw[: settings.evidence_log_message_bytes].decode(
                    "utf-8", errors="ignore"
                )
        evidence_logs.append(
            {
                "ts": log.ts.isoformat() if log.ts else None,
                "level": _status(log.level) or "info",
                "message": message,
                "data": log.data or {},
                "run_item_id": str(log.run_item_id) if log.run_item_id else None,
            }
        )

    payload = {
        "schema_version": 2,
        "generated_at": generated_at.isoformat(),
        "instance_id": base or "baseliner",
        "environment": settings.webhook_environment,
        "device": {
            "id": str(device.id),
            "device_key": device.device_key,
            "hostname": device.hostname,
            "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
            "agent_version": device.agent_version,
        },
        "run": {
            "id": str(run.id),
            "status": _status(run.status),
            "kind": _status(run.kind),
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "ended_at": run.ended_at.isoformat() if run.ended_at else None,
            "correlation_id": run.correlation_id,
            "summary": summary,
        },
        "policy": {
            "hash": run.effective_policy_hash or policy_snapshot.get("effective_policy_hash"),
            "id": policy_snapshot.get("policy_id"),
            "name": policy_snapshot.get("policy_name"),
        },
        "summary": {
            "items_total": int(summary.get("items_total") or len(run.items or [])),
            "items_failed": int(summary.get("items_failed") or 0),
            "items_changed": int(summary.get("items_changed") or 0),
            "duration_ms": summary.get("duration_ms"),
        },
        "items": evidence_items,
        "items_truncated": truncated_items,
        "remediation": {
            "changed_count": int(summary.get("items_changed") or 0),
            "failed_count": int(summary.get("items_failed") or 0),
        },
        "logs": evidence_logs,
        "logs_truncated": logs_truncated,
        "links": links,
        "audit": None,
    }

    return payload


def render_evidence_text(payload: dict[str, Any]) -> str:
    device = payload.get("device") or {}
    run = payload.get("run") or {}
    summary = payload.get("summary") or {}
    policy = payload.get("policy") or {}
    links = payload.get("links") or {}

    lines = [
        "Baseliner Evidence Summary",
        "==========================",
        f"Run ID: {run.get('id')}",
        f"Status: {run.get('status')}",
        f"Device: {device.get('hostname') or device.get('device_key')}",
        f"Device ID: {device.get('id')}",
        f"Started: {run.get('started_at')}",
        f"Ended: {run.get('ended_at')}",
        f"Policy Hash: {policy.get('hash')}",
    ]

    if policy.get("id"):
        lines.append(f"Policy ID: {policy.get('id')}")
    if policy.get("name"):
        lines.append(f"Policy Name: {policy.get('name')}")

    lines.extend(
        [
            "",
            "Summary Counts",
            "--------------",
            f"Items Total: {summary.get('items_total')}",
            f"Items Failed: {summary.get('items_failed')}",
            f"Items Changed: {summary.get('items_changed')}",
            f"Duration (ms): {summary.get('duration_ms')}",
        ]
    )

    items = payload.get("items") or []
    if items:
        lines.extend(["", "Item Results", "------------"])
        for item in items:
            lines.append(
                f"#{item.get('ordinal')} {item.get('name')}: detect={item.get('status_detect')}, "
                f"remediate={item.get('status_remediate')}, validate={item.get('status_validate')}"
            )

    lines.extend(["", "Links", "-----"])
    if links.get("run"):
        lines.append(f"Run Detail: {links.get('run')}")
    if links.get("logs"):
        lines.append(f"Logs: {links.get('logs')}")
    if links.get("evidence_json"):
        lines.append(f"Evidence JSON: {links.get('evidence_json')}")
    if links.get("evidence_txt"):
        lines.append(f"Evidence Text: {links.get('evidence_txt')}")

    return "\n".join(lines)


__all__ = ["build_evidence_payload", "render_evidence_text"]
