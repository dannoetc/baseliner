from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    AutomationSchedule,
    AutomationWindow,
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroupMembership,
    RemediationPlaybook,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
    Run,
    RunItem,
    StepStatus,
)
from baseliner_server.services.webhooks import build_run_event_payload, enqueue_webhook_event

_ACTIVE_PLAYBOOK_STATUSES = {"queued", "running", "paused"}
_PLAYBOOK_STEP_ORDER = [
    "retry_run",
    "run_fix_script",
    "collect_diagnostics",
    "emit_webhook",
]


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _is_failed_item(item: RunItem) -> bool:
    for step_status in (item.status_remediate, item.status_validate):
        value = getattr(step_status, "value", str(step_status))
        if str(value).lower() in {"fail", "failed"}:
            return True
    if isinstance(item.error, dict) and item.error.get("type"):
        return True
    return item.compliant_after is False


def _has_active_window(
    db: Session, *, tenant_id: uuid.UUID, device_id: uuid.UUID | None = None
) -> tuple[bool, dict[str, Any]]:
    now = _utcnow_naive()
    rows = list(
        db.scalars(
            select(AutomationWindow).where(
                AutomationWindow.tenant_id == tenant_id,
                AutomationWindow.is_active.is_(True),
                AutomationWindow.starts_at <= now,
                AutomationWindow.ends_at >= now,
            )
        )
    )
    if not rows:
        return False, {}
    device_groups: set[str] = set()
    if device_id is not None:
        device_groups = {
            str(group_id)
            for group_id in db.scalars(
                select(DeviceGroupMembership.group_id).where(
                    DeviceGroupMembership.tenant_id == tenant_id,
                    DeviceGroupMembership.device_id == device_id,
                    DeviceGroupMembership.matched.is_(True),
                )
            ).all()
        }
    for row in rows:
        scope_type = (row.scope_type or "").strip().lower()
        scope_id = (row.scope_id or "").strip()
        if scope_type == "tenant":
            return True, {"window_id": str(row.id), "scope_type": "tenant", "scope_id": None}
        if scope_type == "device" and device_id is not None and scope_id == str(device_id):
            return True, {"window_id": str(row.id), "scope_type": "device", "scope_id": scope_id}
        if scope_type == "group" and scope_id and scope_id in device_groups:
            return True, {"window_id": str(row.id), "scope_type": "group", "scope_id": scope_id}
    return False, {}


def is_automation_suppressed(
    db: Session, *, tenant_id: uuid.UUID, device_id: uuid.UUID | None = None
) -> tuple[bool, dict[str, Any]]:
    return _has_active_window(db, tenant_id=tenant_id, device_id=device_id)


def _next_schedule_run(schedule: AutomationSchedule, *, now: datetime) -> datetime:
    interval = max(60, int(schedule.interval_seconds or 3600))
    jitter = max(0, int(schedule.jitter_seconds or 0))
    jitter_delta = random.randint(0, jitter) if jitter else 0
    return now + timedelta(seconds=(interval + jitter_delta))


def _resolve_schedule_devices(db: Session, *, schedule: AutomationSchedule) -> list[uuid.UUID]:
    scope_type = (schedule.scope_type or "tenant").strip().lower()
    scope_id = (schedule.scope_id or "").strip()
    tenant_id = schedule.tenant_id
    if scope_type == "device" and scope_id:
        try:
            device_uuid = uuid.UUID(scope_id)
        except ValueError:
            return []
        row = db.scalar(
            select(Device.id).where(
                Device.tenant_id == tenant_id,
                Device.id == device_uuid,
            )
        )
        return [row] if row else []
    if scope_type == "group" and scope_id:
        try:
            group_uuid = uuid.UUID(scope_id)
        except ValueError:
            return []
        return list(
            db.scalars(
                select(DeviceGroupMembership.device_id).where(
                    DeviceGroupMembership.tenant_id == tenant_id,
                    DeviceGroupMembership.group_id == group_uuid,
                    DeviceGroupMembership.matched.is_(True),
                )
            )
        )
    return list(
        db.scalars(
            select(Device.id).where(
                Device.tenant_id == tenant_id,
            )
        )
    )


def process_due_automation_schedules(db: Session, *, max_enqueues: int | None = None) -> int:
    now = _utcnow_naive()
    max_allowed = max_enqueues or int(settings.remediation_scheduler_max_enqueues_per_cycle)
    total_enqueued = 0
    schedules = list(
        db.scalars(
            select(AutomationSchedule).where(
                AutomationSchedule.enabled.is_(True),
                or_(
                    AutomationSchedule.next_run_at.is_(None),
                    AutomationSchedule.next_run_at <= now,
                ),
            )
        )
    )
    for schedule in schedules:
        devices = _resolve_schedule_devices(db, schedule=schedule)
        action_type = (schedule.action_type or "").strip().lower()
        for device_id in devices:
            if total_enqueued >= max_allowed:
                break
            suppressed, meta = _has_active_window(
                db, tenant_id=schedule.tenant_id, device_id=device_id
            )
            if suppressed:
                continue
            payload = dict(schedule.payload_json or {})
            payload.setdefault("source", "automation_schedule")
            payload["schedule_id"] = str(schedule.id)
            if action_type == "trigger_run":
                cmd = DeviceCommand(
                    tenant_id=schedule.tenant_id,
                    device_id=device_id,
                    type=DeviceCommandType.trigger_run,
                    payload=payload,
                    status=DeviceCommandStatus.pending,
                    created_at=now,
                )
                db.add(cmd)
                total_enqueued += 1
            elif action_type == "run_library_script":
                cmd = DeviceCommand(
                    tenant_id=schedule.tenant_id,
                    device_id=device_id,
                    type=DeviceCommandType.run_library_script,
                    payload=payload,
                    status=DeviceCommandStatus.pending,
                    created_at=now,
                )
                db.add(cmd)
                total_enqueued += 1
            elif action_type == "playbook_scan":
                # no-op for now: heuristic triggers are report-driven.
                continue
        schedule.last_run_at = now
        schedule.next_run_at = _next_schedule_run(schedule, now=now)
        db.add(schedule)
        if total_enqueued >= max_allowed:
            break
    return total_enqueued


def _resource_healthy_in_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    resource_type: str,
    resource_id: str,
) -> bool:
    items = list(
        db.scalars(
            select(RunItem).where(
                RunItem.run_id == run_id,
                RunItem.resource_type == resource_type,
                RunItem.resource_id == resource_id,
            )
        )
    )
    if not items:
        return True
    return not any(_is_failed_item(item) for item in items)


def _ensure_playbook_steps(db: Session, *, playbook_run: RemediationPlaybookRun) -> None:
    count = int(
        db.scalar(
            select(func.count())
            .select_from(RemediationPlaybookStep)
            .where(RemediationPlaybookStep.playbook_run_id == playbook_run.id)
        )
        or 0
    )
    if count > 0:
        return
    now = _utcnow_naive()
    for idx, step_type in enumerate(_PLAYBOOK_STEP_ORDER, start=1):
        db.add(
            RemediationPlaybookStep(
                playbook_run_id=playbook_run.id,
                step_ordinal=idx,
                step_type=step_type,
                status="pending",
                created_at=now,
                updated_at=now,
            )
        )


def _mark_playbook_succeeded(
    db: Session, *, playbook_run: RemediationPlaybookRun, evidence_run_id: uuid.UUID | None = None
) -> None:
    now = _utcnow_naive()
    playbook_run.status = "succeeded"
    playbook_run.ended_at = now
    if evidence_run_id:
        playbook_run.evidence_run_id = evidence_run_id
    db.add(playbook_run)
    for step in db.scalars(
        select(RemediationPlaybookStep).where(
            RemediationPlaybookStep.playbook_run_id == playbook_run.id,
            RemediationPlaybookStep.status == "pending",
        )
    ):
        step.status = "skipped"
        step.started_at = step.started_at or now
        step.ended_at = now
        step.result_json = {"skipped_reason": "playbook_succeeded_early"}
        db.add(step)


def _mark_step_terminal(
    step: RemediationPlaybookStep,
    *,
    status: str,
    result_json: dict[str, Any] | None = None,
    error_json: dict[str, Any] | None = None,
) -> None:
    now = _utcnow_naive()
    step.status = status
    step.started_at = step.started_at or now
    step.ended_at = now
    if result_json is not None:
        step.result_json = result_json
    if error_json is not None:
        step.error_json = error_json


def _get_playbook(db: Session, *, playbook_run: RemediationPlaybookRun) -> RemediationPlaybook | None:
    if playbook_run.playbook_id:
        return db.get(RemediationPlaybook, playbook_run.playbook_id)
    return db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.tenant_id == playbook_run.tenant_id,
            RemediationPlaybook.resource_type == playbook_run.resource_type,
            RemediationPlaybook.resource_id == playbook_run.resource_id,
            RemediationPlaybook.enabled.is_(True),
        )
    )


def _enqueue_command(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    cmd_type: DeviceCommandType,
    payload: dict[str, Any],
) -> DeviceCommand:
    now = _utcnow_naive()
    cmd = DeviceCommand(
        tenant_id=tenant_id,
        device_id=device_id,
        type=cmd_type,
        payload=payload,
        status=DeviceCommandStatus.pending,
        created_at=now,
    )
    db.add(cmd)
    db.flush()
    return cmd


def _emit_playbook_event(db: Session, *, playbook_run: RemediationPlaybookRun) -> None:
    device = db.get(Device, playbook_run.device_id)
    run_for_links: Run | None = None
    if playbook_run.evidence_run_id:
        run_for_links = db.get(Run, playbook_run.evidence_run_id)
    if run_for_links is None and playbook_run.trigger_run_id:
        run_for_links = db.get(Run, playbook_run.trigger_run_id)
    if not device or not run_for_links:
        return
    now = _utcnow_naive()
    event_id = uuid.uuid4()
    payload = build_run_event_payload(
        run=run_for_links,
        device=device,
        event_type="remediation.playbook",
        event_id=event_id,
        occurred_at=now,
        base_url=None,
    )
    steps = list(
        db.scalars(
            select(RemediationPlaybookStep)
            .where(RemediationPlaybookStep.playbook_run_id == playbook_run.id)
            .order_by(RemediationPlaybookStep.step_ordinal.asc())
        )
    )
    payload["playbook"] = {
        "id": str(playbook_run.id),
        "status": playbook_run.status,
        "trigger_reason": playbook_run.trigger_reason,
        "resource_type": playbook_run.resource_type,
        "resource_id": playbook_run.resource_id,
        "steps": [
            {
                "step_ordinal": int(step.step_ordinal),
                "step_type": step.step_type,
                "status": step.status,
                "command_id": str(step.command_id) if step.command_id else None,
                "run_id": str(step.run_id) if step.run_id else None,
                "started_at": step.started_at.isoformat() if step.started_at else None,
                "ended_at": step.ended_at.isoformat() if step.ended_at else None,
                "result": step.result_json or {},
                "error": step.error_json or {},
            }
            for step in steps
        ],
    }
    payload["diagnostics"] = dict(playbook_run.diagnostic_meta_json or {})
    enqueue_webhook_event(
        db,
        tenant_id=playbook_run.tenant_id,
        event_type="remediation.playbook",
        payload=payload,
        event_id=event_id,
    )


def _process_step(
    db: Session, *, playbook_run: RemediationPlaybookRun, step: RemediationPlaybookStep
) -> None:
    now = _utcnow_naive()
    timeout_seconds = int(settings.remediation_step_timeout_seconds)
    playbook = _get_playbook(db, playbook_run=playbook_run)
    if step.status == "pending":
        step.status = "running"
        step.started_at = now
        db.add(step)
        if step.step_type == "retry_run":
            cmd = _enqueue_command(
                db,
                tenant_id=playbook_run.tenant_id,
                device_id=playbook_run.device_id,
                cmd_type=DeviceCommandType.trigger_run,
                payload={"source": "auto_playbook", "playbook_run_id": str(playbook_run.id)},
            )
            step.command_id = cmd.id
            db.add(step)
            return
        if step.step_type == "run_fix_script":
            if not playbook or not playbook.fix_script_id:
                _mark_step_terminal(
                    step,
                    status="failed",
                    error_json={"message": "fix script is not configured"},
                )
                db.add(step)
                return
            cmd = _enqueue_command(
                db,
                tenant_id=playbook_run.tenant_id,
                device_id=playbook_run.device_id,
                cmd_type=DeviceCommandType.run_library_script,
                payload={
                    "script_id": str(playbook.fix_script_id),
                    "params": dict(playbook.fix_params_json or {}),
                    "source": "auto_playbook",
                    "playbook_run_id": str(playbook_run.id),
                },
            )
            step.command_id = cmd.id
            db.add(step)
            return
        if step.step_type == "collect_diagnostics":
            cmd = _enqueue_command(
                db,
                tenant_id=playbook_run.tenant_id,
                device_id=playbook_run.device_id,
                cmd_type=DeviceCommandType.one_off,
                payload={
                    "op": "preflight_summary",
                    "source": "auto_playbook",
                    "playbook_run_id": str(playbook_run.id),
                },
            )
            step.command_id = cmd.id
            db.add(step)
            return
        if step.step_type == "emit_webhook":
            _emit_playbook_event(db, playbook_run=playbook_run)
            _mark_step_terminal(step, status="succeeded", result_json={"event_type": "remediation.playbook"})
            db.add(step)
            return
        _mark_step_terminal(step, status="failed", error_json={"message": "unsupported step type"})
        db.add(step)
        return

    if step.status != "running":
        return

    started = _as_naive_utc(step.started_at) or now
    timed_out = now > (started + timedelta(seconds=timeout_seconds))
    cmd = db.get(DeviceCommand, step.command_id) if step.command_id else None
    cmd_status = (
        str(getattr(cmd.status, "value", cmd.status)).lower() if cmd is not None and cmd.status else None
    )
    if cmd is None and step.step_type != "emit_webhook":
        _mark_step_terminal(step, status="failed", error_json={"message": "command not found"})
        db.add(step)
        return

    if step.step_type == "retry_run":
        if cmd_status in {"pending", "leased"} and not timed_out:
            return
        if cmd_status in {"failed", "expired", "canceled"}:
            _mark_step_terminal(step, status="failed", error_json={"command_status": cmd_status})
            db.add(step)
            return
        latest_run = db.scalar(
            select(Run)
            .where(
                Run.tenant_id == playbook_run.tenant_id,
                Run.device_id == playbook_run.device_id,
                Run.started_at >= started,
            )
            .order_by(desc(Run.started_at))
        )
        if latest_run is None and not timed_out:
            return
        if latest_run is None:
            _mark_step_terminal(step, status="failed", error_json={"message": "retry run timed out"})
            db.add(step)
            return
        step.run_id = latest_run.id
        healthy = _resource_healthy_in_run(
            db,
            run_id=latest_run.id,
            resource_type=playbook_run.resource_type,
            resource_id=playbook_run.resource_id,
        )
        if healthy:
            _mark_step_terminal(step, status="succeeded", result_json={"run_id": str(latest_run.id)})
            db.add(step)
            _mark_playbook_succeeded(db, playbook_run=playbook_run, evidence_run_id=latest_run.id)
            return
        _mark_step_terminal(
            step,
            status="failed",
            error_json={"message": "resource remained non-compliant after retry run"},
        )
        db.add(step)
        return

    if step.step_type == "run_fix_script":
        if cmd_status in {"pending", "leased"} and not timed_out:
            return
        if cmd_status == "succeeded":
            _mark_step_terminal(step, status="succeeded", result_json={"command_status": cmd_status})
            db.add(step)
            _mark_playbook_succeeded(db, playbook_run=playbook_run)
            return
        _mark_step_terminal(
            step,
            status="failed",
            error_json={"command_status": cmd_status or "unknown"},
        )
        db.add(step)
        return

    if step.step_type == "collect_diagnostics":
        if cmd_status in {"pending", "leased"} and not timed_out:
            return
        if cmd_status != "succeeded":
            _mark_step_terminal(
                step,
                status="failed",
                error_json={"command_status": cmd_status or "unknown"},
            )
            db.add(step)
            return
        meta: dict[str, Any] = {"command_id": str(cmd.id) if cmd else None}
        output = cmd.output if cmd else None
        if output:
            meta["payload_size_bytes"] = len(output.encode("utf-8", errors="replace"))
            try:
                payload = json.loads(output)
                if isinstance(payload, dict):
                    meta["collected_at"] = payload.get("collected_at")
                    meta["included_sections"] = sorted(payload.keys())
            except Exception:
                meta["parse_error"] = "invalid_json"
        playbook_run.diagnostic_command_id = cmd.id if cmd else None
        playbook_run.diagnostic_meta_json = meta
        db.add(playbook_run)
        _mark_step_terminal(step, status="succeeded", result_json=meta)
        db.add(step)
        return

    if step.step_type == "emit_webhook":
        _emit_playbook_event(db, playbook_run=playbook_run)
        _mark_step_terminal(step, status="succeeded", result_json={"event_type": "remediation.playbook"})
        db.add(step)
        return


def process_pending_playbook_runs(db: Session, *, max_runs: int | None = None) -> int:
    now = _utcnow_naive()
    rows = list(
        db.scalars(
            select(RemediationPlaybookRun)
            .where(RemediationPlaybookRun.status.in_(list(_ACTIVE_PLAYBOOK_STATUSES)))
            .order_by(RemediationPlaybookRun.created_at.asc())
            .limit(max_runs or int(settings.remediation_worker_batch_size))
        )
    )
    processed = 0
    for run in rows:
        suppressed, meta = _has_active_window(db, tenant_id=run.tenant_id, device_id=run.device_id)
        if suppressed:
            if run.status != "paused":
                run.status = "paused"
                run.last_error = f"automation window active ({meta.get('scope_type')})"
                run.updated_at = now
                db.add(run)
            continue
        if run.status == "paused":
            run.status = "queued"
            run.last_error = None
            db.add(run)
        if run.status == "queued":
            run.status = "running"
            run.started_at = run.started_at or now
            db.add(run)
        _ensure_playbook_steps(db, playbook_run=run)
        steps = list(
            db.scalars(
                select(RemediationPlaybookStep)
                .where(RemediationPlaybookStep.playbook_run_id == run.id)
                .order_by(RemediationPlaybookStep.step_ordinal.asc())
            )
        )
        next_step = next((s for s in steps if s.status in {"pending", "running"}), None)
        if next_step is None:
            failed_count = sum(1 for s in steps if s.status == "failed")
            run.status = "failed" if failed_count else "succeeded"
            run.ended_at = run.ended_at or now
            db.add(run)
            processed += 1
            continue
        _process_step(db, playbook_run=run, step=next_step)
        db.add(run)
        processed += 1
    return processed


def enqueue_playbook_for_repeated_failures(db: Session, *, run_id: uuid.UUID) -> int:
    run = db.get(Run, run_id)
    if run is None:
        return 0
    threshold = max(1, int(settings.remediation_heuristic_failure_threshold))
    window_hours = max(1, int(settings.remediation_heuristic_window_hours))
    cutoff = _utcnow_naive() - timedelta(hours=window_hours)
    failed_items = list(
        db.scalars(
            select(RunItem).where(
                RunItem.run_id == run_id,
            )
        )
    )
    created = 0
    for item in failed_items:
        if not _is_failed_item(item):
            continue
        resource_type = item.resource_type
        resource_id = item.resource_id
        recent = list(
            db.scalars(
                select(RunItem)
                .join(Run, Run.id == RunItem.run_id)
                .where(
                    Run.tenant_id == run.tenant_id,
                    Run.device_id == run.device_id,
                    Run.started_at >= cutoff,
                    RunItem.resource_type == resource_type,
                    RunItem.resource_id == resource_id,
                )
            )
        )
        failures = sum(1 for ri in recent if _is_failed_item(ri))
        if failures < threshold:
            continue
        existing_active = db.scalar(
            select(RemediationPlaybookRun.id).where(
                RemediationPlaybookRun.tenant_id == run.tenant_id,
                RemediationPlaybookRun.device_id == run.device_id,
                RemediationPlaybookRun.resource_type == resource_type,
                RemediationPlaybookRun.resource_id == resource_id,
                RemediationPlaybookRun.status.in_(list(_ACTIVE_PLAYBOOK_STATUSES)),
            )
        )
        if existing_active:
            continue
        playbook = db.scalar(
            select(RemediationPlaybook).where(
                RemediationPlaybook.tenant_id == run.tenant_id,
                RemediationPlaybook.resource_type == resource_type,
                RemediationPlaybook.resource_id == resource_id,
                RemediationPlaybook.enabled.is_(True),
            )
        )
        suppressed, meta = _has_active_window(db, tenant_id=run.tenant_id, device_id=run.device_id)
        row = RemediationPlaybookRun(
            tenant_id=run.tenant_id,
            playbook_id=playbook.id if playbook else None,
            device_id=run.device_id,
            resource_type=resource_type,
            resource_id=resource_id,
            trigger_run_id=run.id,
            trigger_reason="heuristic_3x_24h",
            status="paused" if suppressed else "queued",
            diagnostic_meta_json=meta if suppressed else {},
            last_error="suppressed_by_automation_window" if suppressed else None,
        )
        db.add(row)
        db.flush()
        _ensure_playbook_steps(db, playbook_run=row)
        created += 1
    return created
