from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import asc, case, desc, func, or_, select, update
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
)
from baseliner_server.services.remediation_actions import (
    actions_for_playbook,
    step_order_for_playbook,
)
from baseliner_server.services.script_library import (
    resolve_visible_script_library_item,
    resolved_script_content,
)
from baseliner_server.services.updates import (
    enqueue_update_command,
    get_effective_update_approval,
    normalize_sources,
    normalize_windows_classifications,
)
from baseliner_server.services.webhooks import build_run_event_payload, enqueue_webhook_event

_ACTIVE_PLAYBOOK_STATUSES = {"queued", "running", "paused"}

_TERMINAL_SUCCESS = {
    "resource_recovered_after_retry",
    "resource_recovered_after_fix",
}

_TERMINAL_FAILURE = {
    "playbook_failed",
    "command_not_found",
    "retry_run_command_failed",
    "retry_run_timed_out",
    "post_fix_validation_command_failed",
    "post_fix_validation_timed_out",
    "resource_still_non_compliant_after_retry",
    "resource_still_non_compliant_after_fix",
    "fix_script_not_configured",
    "fix_script_failed",
    "remediation_action_failed",
    "remediation_api_action_failed",
    "diagnostics_failed",
}

_TERMINAL_SUPPRESSED = {
    "suppressed_by_maintenance_window",
}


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
            elif action_type == "update_scan":
                _cmd, created = enqueue_update_command(
                    db,
                    tenant_id=schedule.tenant_id,
                    device_id=device_id,
                    action="scan",
                    trigger="automation_schedule",
                    sources=normalize_sources(payload.get("sources")),
                    windows_classifications=normalize_windows_classifications(
                        payload.get("windows_classifications")
                    ),
                    reboot_policy=str(payload.get("reboot_policy") or "defer"),
                    reason=str(payload.get("reason") or "") or None,
                    schedule_id=str(schedule.id),
                )
                if created:
                    total_enqueued += 1
            elif action_type == "update_install":
                approval = get_effective_update_approval(
                    db,
                    tenant_id=schedule.tenant_id,
                    scope_type=schedule.scope_type,
                    scope_id=schedule.scope_id,
                )
                if approval is None or approval.status != "approved":
                    continue
                schedule_sources = normalize_sources(payload.get("sources"))
                approval_sources = normalize_sources(approval.sources_json)
                sources = [source for source in schedule_sources if source in approval_sources]
                if not sources:
                    sources = approval_sources
                schedule_classes = normalize_windows_classifications(
                    payload.get("windows_classifications")
                )
                approval_classes = normalize_windows_classifications(
                    approval.windows_classifications_json
                )
                windows_classes = [
                    item for item in schedule_classes if item in approval_classes
                ] or approval_classes
                _cmd, created = enqueue_update_command(
                    db,
                    tenant_id=schedule.tenant_id,
                    device_id=device_id,
                    action="install",
                    trigger="automation_schedule",
                    sources=sources,
                    windows_classifications=windows_classes,
                    reboot_policy=str(payload.get("reboot_policy") or approval.reboot_policy),
                    reason=str(payload.get("reason") or approval.reason or "") or None,
                    schedule_id=str(schedule.id),
                )
                if created:
                    total_enqueued += 1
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


def _latest_completed_retry_evidence_run(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    started_after: datetime,
) -> Run | None:
    return db.scalar(
        select(Run)
        .where(
            Run.tenant_id == tenant_id,
            Run.device_id == device_id,
            Run.kind == "apply",
            Run.ended_at.is_not(None),
            or_(
                Run.started_at >= started_after,
                Run.ended_at >= started_after,
            ),
        )
        .order_by(desc(Run.ended_at), desc(Run.started_at))
    )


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
    playbook = _get_playbook(db, playbook_run=playbook_run)
    step_order = (
        step_order_for_playbook(playbook)
        if playbook is not None
        else [
            "retry_run",
            "run_fix_script",
            "retry_run_validate",
            "collect_diagnostics",
            "emit_webhook",
        ]
    )
    for idx, step_type in enumerate(step_order, start=1):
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


def _set_run_status(
    playbook_run: RemediationPlaybookRun,
    *,
    status: str,
) -> None:
    now = _utcnow_naive()
    playbook_run.status = status
    playbook_run.last_transition_at = now
    playbook_run.updated_at = now


def _set_terminal_outcome(
    playbook_run: RemediationPlaybookRun,
    *,
    reason: str,
    human_action_required: bool,
    human_action_hint: str | None = None,
) -> None:
    playbook_run.terminal_reason = reason
    playbook_run.human_action_required = human_action_required
    playbook_run.human_action_hint = human_action_hint
    playbook_run.updated_at = _utcnow_naive()


def _finalize_run_terminal_state(playbook_run: RemediationPlaybookRun) -> None:
    reason = (playbook_run.terminal_reason or "").strip().lower()
    if not reason:
        return
    if reason in _TERMINAL_SUPPRESSED:
        playbook_run.status = "paused"
        playbook_run.last_transition_at = _utcnow_naive()
        return
    if reason in _TERMINAL_SUCCESS:
        playbook_run.status = "succeeded"
        playbook_run.human_action_required = False
        if playbook_run.ended_at is None:
            playbook_run.ended_at = _utcnow_naive()
        playbook_run.last_transition_at = _utcnow_naive()
        return
    if reason in _TERMINAL_FAILURE:
        playbook_run.status = "failed"
        if playbook_run.ended_at is None:
            playbook_run.ended_at = _utcnow_naive()
        playbook_run.last_transition_at = _utcnow_naive()


def _get_playbook(
    db: Session, *, playbook_run: RemediationPlaybookRun
) -> RemediationPlaybook | None:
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
    priority: int = 100,
) -> DeviceCommand:
    now = _utcnow_naive()
    cmd = DeviceCommand(
        tenant_id=tenant_id,
        device_id=device_id,
        type=cmd_type,
        payload=payload,
        priority=max(1, int(priority)),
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
        "terminal_reason": playbook_run.terminal_reason,
        "human_action_required": bool(playbook_run.human_action_required),
        "human_action_hint": playbook_run.human_action_hint,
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
    payload.setdefault("links", {})
    base = payload.get("instance_id")
    if isinstance(base, str) and base.startswith("http"):
        payload["links"]["remediation_run"] = (
            f"{base}/admin-dashboard?tab=maintenance&playbookRunId={playbook_run.id}"
        )
    enqueue_webhook_event(
        db,
        tenant_id=playbook_run.tenant_id,
        event_type="remediation.playbook",
        payload=payload,
        event_id=event_id,
    )


def _step_action_index(step_type: str) -> int | None:
    raw = str(step_type or "").strip().lower()
    if not raw.startswith("execute_action:"):
        return None
    _, _, idx_text = raw.partition(":")
    if not idx_text:
        return None
    try:
        idx = int(idx_text)
    except ValueError:
        return None
    if idx < 1:
        return None
    return idx - 1


def _resolve_step_action(
    db: Session,
    *,
    playbook_run: RemediationPlaybookRun,
    step: RemediationPlaybookStep,
) -> dict[str, Any] | None:
    idx = _step_action_index(step.step_type)
    if idx is None:
        return None
    playbook = _get_playbook(db, playbook_run=playbook_run)
    if playbook is None:
        return None
    actions = actions_for_playbook(playbook)
    if idx >= len(actions):
        return None
    return actions[idx]


def _enqueue_script_action(
    db: Session,
    *,
    playbook_run: RemediationPlaybookRun,
    action: dict[str, Any],
) -> DeviceCommand:
    script_id = str(action.get("script_id") or "").strip()
    try:
        script_uuid = uuid.UUID(script_id)
    except ValueError as exc:
        raise RuntimeError("script_id must be a UUID") from exc
    script_item = resolve_visible_script_library_item(
        db,
        tenant_id=playbook_run.tenant_id,
        item_id=script_uuid,
        include_inactive=False,
    )
    if script_item is None:
        raise RuntimeError("script_id is not visible or active")
    _script_body, script_sha256, script_version_id = resolved_script_content(script_item)
    payload = {
        "script_id": str(script_uuid),
        "script_sha256": script_sha256,
        "script_version_id": script_version_id or str(script_item.id),
        "params": dict(action.get("params") or {}),
        "source": "auto_playbook",
        "playbook_run_id": str(playbook_run.id),
        "action_id": action.get("action_id"),
    }
    timeout_seconds = action.get("timeout_seconds")
    if timeout_seconds is not None:
        payload["timeout_seconds"] = int(timeout_seconds)
    return _enqueue_command(
        db,
        tenant_id=playbook_run.tenant_id,
        device_id=playbook_run.device_id,
        cmd_type=DeviceCommandType.run_library_script,
        payload=payload,
        priority=10,
    )


def _enqueue_device_command_action(
    db: Session,
    *,
    playbook_run: RemediationPlaybookRun,
    action: dict[str, Any],
) -> DeviceCommand:
    raw_type = str(action.get("command_type") or "one_off").strip().lower()
    payload = dict(action.get("command_payload") or {})
    payload.setdefault("source", "auto_playbook")
    payload.setdefault("playbook_run_id", str(playbook_run.id))
    payload.setdefault("action_id", action.get("action_id"))
    if raw_type == "trigger_run":
        command_type = DeviceCommandType.trigger_run
    elif raw_type == "run_library_script":
        command_type = DeviceCommandType.run_library_script
    elif raw_type == "agent_update":
        version = str(payload.get("version") or "").strip()
        download_url = str(payload.get("download_url") or "").strip()
        sha256 = str(payload.get("sha256") or "").strip().lower()
        installer_kind = str(payload.get("installer_kind") or "powershell_installer").strip()
        if not version:
            raise ValueError("agent_update command payload requires version")
        if not download_url:
            raise ValueError("agent_update command payload requires download_url")
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise ValueError("agent_update command payload requires a valid sha256")
        if installer_kind not in {"powershell_installer", "msi", "exe"}:
            raise ValueError("agent_update installer_kind must be powershell_installer|msi|exe")
        install_args = payload.get("install_args")
        if install_args is None:
            install_args = []
        if not isinstance(install_args, list) or any(
            not isinstance(item, str) for item in install_args
        ):
            raise ValueError("agent_update install_args must be an array of strings")
        timeout_seconds = payload.get("timeout_seconds", 900)
        try:
            timeout_seconds = int(timeout_seconds)
        except Exception as exc:
            raise ValueError("agent_update timeout_seconds must be an integer") from exc
        if timeout_seconds < 30 or timeout_seconds > 7200:
            raise ValueError("agent_update timeout_seconds must be between 30 and 7200")
        payload["version"] = version
        payload["download_url"] = download_url
        payload["sha256"] = sha256
        payload["installer_kind"] = installer_kind
        payload["install_args"] = install_args
        payload["timeout_seconds"] = timeout_seconds
        command_type = DeviceCommandType.agent_update
    else:
        command_type = DeviceCommandType.one_off
    return _enqueue_command(
        db,
        tenant_id=playbook_run.tenant_id,
        device_id=playbook_run.device_id,
        cmd_type=command_type,
        payload=payload,
        priority=10,
    )


def _execute_internal_api_action(
    db: Session,
    *,
    playbook_run: RemediationPlaybookRun,
    action: dict[str, Any],
) -> tuple[bool, dict[str, Any], dict[str, Any]]:
    api_action = str(action.get("api_action") or "").strip().lower()
    params = dict(action.get("api_params") or {})

    if api_action == "device.tag_upsert":
        device = db.get(Device, playbook_run.device_id)
        if device is None:
            return False, {}, {"message": "device not found"}
        updates = params.get("tags")
        if not isinstance(updates, dict):
            return False, {}, {"message": "api_params.tags must be an object"}
        tags = dict(device.tags or {})
        tags.update({str(k): v for k, v in updates.items()})
        device.tags = tags
        db.add(device)
        return True, {"updated_tag_keys": sorted(str(k) for k in updates.keys())}, {}

    if api_action == "device.request_run":
        cmd = _enqueue_command(
            db,
            tenant_id=playbook_run.tenant_id,
            device_id=playbook_run.device_id,
            cmd_type=DeviceCommandType.trigger_run,
            payload={
                "source": "auto_playbook",
                "playbook_run_id": str(playbook_run.id),
                "action_id": action.get("action_id"),
                "api_params": params,
            },
            priority=10,
        )
        return True, {"queued_command_id": str(cmd.id)}, {}

    if api_action == "incident.annotate":
        meta = dict(playbook_run.diagnostic_meta_json or {})
        notes = meta.get("api_notes")
        if not isinstance(notes, list):
            notes = []
        note = str(params.get("note") or "").strip()
        if note:
            notes.append(note)
        meta["api_notes"] = notes[-20:]
        playbook_run.diagnostic_meta_json = meta
        db.add(playbook_run)
        return True, {"notes": len(meta["api_notes"])}, {}

    return False, {}, {"message": f"unsupported api_action {api_action!r}"}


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
        if step.step_type in {"retry_run", "retry_run_validate"}:
            cmd = _enqueue_command(
                db,
                tenant_id=playbook_run.tenant_id,
                device_id=playbook_run.device_id,
                cmd_type=DeviceCommandType.trigger_run,
                payload={
                    "source": "auto_playbook",
                    "playbook_run_id": str(playbook_run.id),
                    "step_type": step.step_type,
                },
                priority=10,
            )
            step.command_id = cmd.id
            db.add(step)
            return
        action_idx = _step_action_index(step.step_type)
        if action_idx is not None:
            if (playbook_run.terminal_reason or "") in _TERMINAL_SUCCESS:
                _mark_step_terminal(
                    step,
                    status="skipped",
                    result_json={"skipped_reason": "resource_already_recovered"},
                )
                db.add(step)
                return
            action = _resolve_step_action(db, playbook_run=playbook_run, step=step)
            if action is None:
                _mark_step_terminal(
                    step,
                    status="failed",
                    error_json={"message": "remediation action is not configured"},
                )
                _set_terminal_outcome(
                    playbook_run,
                    reason="fix_script_not_configured",
                    human_action_required=True,
                    human_action_hint=(
                        "Associate remediation actions with this resource or remediate manually."
                    ),
                )
                db.add(step)
                return
            if not bool(action.get("enabled", True)):
                _mark_step_terminal(
                    step,
                    status="skipped",
                    result_json={"skipped_reason": "action_disabled"},
                )
                db.add(step)
                return
            action_type = str(action.get("action_type") or "").strip().lower()
            if action_type == "script":
                try:
                    cmd = _enqueue_script_action(db, playbook_run=playbook_run, action=action)
                except Exception as exc:
                    _mark_step_terminal(
                        step,
                        status="failed",
                        error_json={"message": str(exc)},
                    )
                    _set_terminal_outcome(
                        playbook_run,
                        reason="fix_script_not_configured",
                        human_action_required=True,
                        human_action_hint=(
                            "Script action is invalid or unavailable. Review remediation action config."
                        ),
                    )
                    db.add(step)
                    return
                step.command_id = cmd.id
                db.add(step)
                return
            if action_type == "command":
                try:
                    cmd = _enqueue_device_command_action(
                        db, playbook_run=playbook_run, action=action
                    )
                except Exception as exc:
                    _mark_step_terminal(
                        step,
                        status="failed",
                        error_json={"message": str(exc)},
                    )
                    _set_terminal_outcome(
                        playbook_run,
                        reason="remediation_action_failed",
                        human_action_required=True,
                        human_action_hint="Command action failed to enqueue. Inspect command payload.",
                    )
                    db.add(step)
                    return
                step.command_id = cmd.id
                db.add(step)
                return
            if action_type == "api":
                ok, result_json, error_json = _execute_internal_api_action(
                    db, playbook_run=playbook_run, action=action
                )
                if ok:
                    _mark_step_terminal(step, status="succeeded", result_json=result_json)
                else:
                    _mark_step_terminal(step, status="failed", error_json=error_json)
                    _set_terminal_outcome(
                        playbook_run,
                        reason="remediation_api_action_failed",
                        human_action_required=True,
                        human_action_hint=(
                            "Internal API action failed. Validate action configuration and retry."
                        ),
                    )
                db.add(step)
                return
            _mark_step_terminal(
                step,
                status="failed",
                error_json={"message": f"unsupported action_type {action_type!r}"},
            )
            _set_terminal_outcome(
                playbook_run,
                reason="remediation_action_failed",
                human_action_required=True,
                human_action_hint="Unsupported remediation action type.",
            )
            db.add(step)
            return
        if step.step_type == "run_fix_script":
            if (playbook_run.terminal_reason or "") in _TERMINAL_SUCCESS:
                _mark_step_terminal(
                    step,
                    status="skipped",
                    result_json={"skipped_reason": "resource_already_recovered"},
                )
                db.add(step)
                return
            if not playbook or not playbook.fix_script_id:
                _mark_step_terminal(
                    step,
                    status="failed",
                    error_json={"message": "fix script is not configured"},
                )
                _set_terminal_outcome(
                    playbook_run,
                    reason="fix_script_not_configured",
                    human_action_required=True,
                    human_action_hint="Associate a remediation fix script with this resource or remediate manually.",
                )
                db.add(step)
                return
            script_item = resolve_visible_script_library_item(
                db,
                tenant_id=playbook_run.tenant_id,
                item_id=playbook.fix_script_id,
                include_inactive=False,
            )
            if script_item is None:
                _mark_step_terminal(
                    step,
                    status="failed",
                    error_json={"message": "fix script is not visible or active"},
                )
                _set_terminal_outcome(
                    playbook_run,
                    reason="fix_script_not_configured",
                    human_action_required=True,
                    human_action_hint="Fix script is missing/inactive for this tenant. Reconfigure remediation rule.",
                )
                db.add(step)
                return
            _script_body, script_sha256, script_version_id = resolved_script_content(script_item)
            cmd = _enqueue_command(
                db,
                tenant_id=playbook_run.tenant_id,
                device_id=playbook_run.device_id,
                cmd_type=DeviceCommandType.run_library_script,
                payload={
                    "script_id": str(playbook.fix_script_id),
                    "script_sha256": script_sha256,
                    "script_version_id": script_version_id or str(script_item.id),
                    "params": dict(playbook.fix_params_json or {}),
                    "source": "auto_playbook",
                    "playbook_run_id": str(playbook_run.id),
                },
                priority=10,
            )
            step.command_id = cmd.id
            db.add(step)
            return
        if step.step_type == "collect_diagnostics":
            if (playbook_run.terminal_reason or "") in _TERMINAL_SUCCESS:
                _mark_step_terminal(
                    step,
                    status="skipped",
                    result_json={"skipped_reason": "no_diagnostics_required"},
                )
                db.add(step)
                return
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
                priority=10,
            )
            step.command_id = cmd.id
            db.add(step)
            return
        if step.step_type == "emit_webhook":
            _emit_playbook_event(db, playbook_run=playbook_run)
            _mark_step_terminal(
                step, status="succeeded", result_json={"event_type": "remediation.playbook"}
            )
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
        str(getattr(cmd.status, "value", cmd.status)).lower()
        if cmd is not None and cmd.status
        else None
    )
    if cmd is None and step.step_type != "emit_webhook":
        _mark_step_terminal(step, status="failed", error_json={"message": "command not found"})
        _set_terminal_outcome(
            playbook_run,
            reason="command_not_found",
            human_action_required=True,
            human_action_hint="Inspect device command processing and retry remediation.",
        )
        db.add(step)
        return

    if step.step_type in {"retry_run", "retry_run_validate"}:
        if cmd_status in {"pending", "leased"} and not timed_out:
            return
        if cmd_status in {"failed", "expired", "canceled"}:
            _mark_step_terminal(step, status="failed", error_json={"command_status": cmd_status})
            if step.step_type == "retry_run":
                _set_terminal_outcome(
                    playbook_run,
                    reason="retry_run_command_failed",
                    human_action_required=True,
                    human_action_hint="Retry run command failed. Check agent connectivity and command queue health.",
                )
            else:
                _set_terminal_outcome(
                    playbook_run,
                    reason="post_fix_validation_command_failed",
                    human_action_required=True,
                    human_action_hint="Validation retry failed to execute. Re-run validation or inspect command queue.",
                )
            db.add(step)
            return
        latest_run = _latest_completed_retry_evidence_run(
            db,
            tenant_id=playbook_run.tenant_id,
            device_id=playbook_run.device_id,
            started_after=started,
        )
        if latest_run is None and not timed_out:
            return
        if latest_run is None:
            _mark_step_terminal(
                step,
                status="failed",
                error_json={"message": "retry run timed out"},
            )
            if step.step_type == "retry_run":
                _set_terminal_outcome(
                    playbook_run,
                    reason="retry_run_timed_out",
                    human_action_required=True,
                    human_action_hint="No follow-up run was reported in time. Verify agent heartbeat and rerun.",
                )
            else:
                _set_terminal_outcome(
                    playbook_run,
                    reason="post_fix_validation_timed_out",
                    human_action_required=True,
                    human_action_hint="No validation run was reported after fix script. Verify agent and rerun.",
                )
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
            _mark_step_terminal(
                step, status="succeeded", result_json={"run_id": str(latest_run.id)}
            )
            db.add(step)
            playbook_run.evidence_run_id = latest_run.id
            _set_terminal_outcome(
                playbook_run,
                reason="resource_recovered_after_retry"
                if step.step_type == "retry_run"
                else "resource_recovered_after_fix",
                human_action_required=False,
                human_action_hint=None,
            )
            return
        _mark_step_terminal(
            step,
            status="failed",
            error_json={"message": "resource remained non-compliant after retry run"},
        )
        if step.step_type == "retry_run":
            _set_terminal_outcome(
                playbook_run,
                reason="resource_still_non_compliant_after_retry",
                human_action_required=True,
                human_action_hint="Fix script will be attempted next. Review resource evidence if failures continue.",
            )
        else:
            _set_terminal_outcome(
                playbook_run,
                reason="resource_still_non_compliant_after_fix",
                human_action_required=True,
                human_action_hint="Automatic remediation exhausted. Manual intervention is required.",
            )
        db.add(step)
        return

    if _step_action_index(step.step_type) is not None:
        action = _resolve_step_action(db, playbook_run=playbook_run, step=step) or {}
        action_type = str(action.get("action_type") or "").strip().lower()
        if cmd is None:
            _mark_step_terminal(
                step,
                status="failed",
                error_json={"message": "command not found"},
            )
            _set_terminal_outcome(
                playbook_run,
                reason="command_not_found",
                human_action_required=True,
                human_action_hint="Action command missing. Inspect command queue and retry remediation.",
            )
            db.add(step)
            return
        if cmd_status in {"pending", "leased"} and not timed_out:
            return
        if cmd_status == "succeeded":
            _mark_step_terminal(
                step,
                status="succeeded",
                result_json={"command_status": cmd_status, "action_type": action_type},
            )
            db.add(step)
            playbook_run.last_error = None
            playbook_run.updated_at = _utcnow_naive()
            return
        _mark_step_terminal(
            step,
            status="failed",
            error_json={"command_status": cmd_status or "unknown", "action_type": action_type},
        )
        _set_terminal_outcome(
            playbook_run,
            reason="remediation_action_failed",
            human_action_required=True,
            human_action_hint=(
                "Remediation action failed. Inspect command output or action payload and retry."
            ),
        )
        db.add(step)
        return

    if step.step_type == "run_fix_script":
        if cmd_status in {"pending", "leased"} and not timed_out:
            return
        if cmd_status == "succeeded":
            _mark_step_terminal(
                step, status="succeeded", result_json={"command_status": cmd_status}
            )
            db.add(step)
            playbook_run.last_error = None
            playbook_run.updated_at = _utcnow_naive()
            return
        _mark_step_terminal(
            step,
            status="failed",
            error_json={"command_status": cmd_status or "unknown"},
        )
        _set_terminal_outcome(
            playbook_run,
            reason="fix_script_failed",
            human_action_required=True,
            human_action_hint="Fix script execution failed. Inspect script output and run diagnostics.",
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
            _set_terminal_outcome(
                playbook_run,
                reason=(playbook_run.terminal_reason or "diagnostics_failed"),
                human_action_required=True,
                human_action_hint=(
                    playbook_run.human_action_hint
                    or "Diagnostics collection failed. Check agent command execution and retry."
                ),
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
        _mark_step_terminal(
            step, status="succeeded", result_json={"event_type": "remediation.playbook"}
        )
        db.add(step)
        return


def _active_playbook_run_heads_subquery(
    *,
    excluded_tenant_ids: set[uuid.UUID],
):
    tenant_ids = tuple(excluded_tenant_ids)
    active_rows = select(
        RemediationPlaybookRun.id.label("id"),
        RemediationPlaybookRun.tenant_id.label("tenant_id"),
        RemediationPlaybookRun.status.label("status"),
        RemediationPlaybookRun.created_at.label("created_at"),
        RemediationPlaybookRun.started_at.label("started_at"),
        RemediationPlaybookRun.last_transition_at.label("last_transition_at"),
        RemediationPlaybookRun.updated_at.label("updated_at"),
        func.row_number()
        .over(
            partition_by=RemediationPlaybookRun.tenant_id,
            order_by=(
                case((RemediationPlaybookRun.status == "paused", 1), else_=0),
                case((RemediationPlaybookRun.last_transition_at.is_(None), 0), else_=1),
                asc(
                    func.coalesce(
                        RemediationPlaybookRun.updated_at,
                        RemediationPlaybookRun.started_at,
                        RemediationPlaybookRun.created_at,
                    )
                ),
                RemediationPlaybookRun.created_at.asc(),
                RemediationPlaybookRun.id.asc(),
            ),
        )
        .label("tenant_rank"),
    ).where(RemediationPlaybookRun.status.in_(list(_ACTIVE_PLAYBOOK_STATUSES)))
    if tenant_ids:
        active_rows = active_rows.where(RemediationPlaybookRun.tenant_id.not_in(tenant_ids))
    active_rows = active_rows.subquery()
    return (
        select(
            active_rows.c.id,
            active_rows.c.tenant_id,
            active_rows.c.status,
            active_rows.c.created_at,
            active_rows.c.started_at,
            active_rows.c.last_transition_at,
            active_rows.c.updated_at,
        )
        .where(active_rows.c.tenant_rank == 1)
        .subquery()
    )


def _tenant_last_served_subquery():
    served_at = func.coalesce(
        RemediationPlaybookRun.updated_at,
        RemediationPlaybookRun.last_transition_at,
        RemediationPlaybookRun.started_at,
        RemediationPlaybookRun.created_at,
    )
    return (
        select(
            RemediationPlaybookRun.tenant_id.label("tenant_id"),
            func.max(served_at).label("last_served_at"),
        )
        .where(
            (RemediationPlaybookRun.started_at.is_not(None))
            | (RemediationPlaybookRun.last_transition_at.is_not(None))
        )
        .group_by(RemediationPlaybookRun.tenant_id)
        .subquery()
    )


def _select_active_playbook_run_candidate(
    db: Session,
    *,
    excluded_tenant_ids: set[uuid.UUID],
) -> dict[str, Any] | None:
    active_head = _active_playbook_run_heads_subquery(excluded_tenant_ids=excluded_tenant_ids)
    tenant_last_served = _tenant_last_served_subquery()
    row = (
        db.execute(
            select(active_head.c.id)
            .add_columns(
                active_head.c.tenant_id,
                active_head.c.status,
                active_head.c.created_at,
                active_head.c.started_at,
                active_head.c.last_transition_at,
                active_head.c.updated_at,
            )
            .select_from(
                active_head.outerjoin(
                    tenant_last_served,
                    tenant_last_served.c.tenant_id == active_head.c.tenant_id,
                )
            )
            .order_by(
                case((tenant_last_served.c.last_served_at.is_(None), 0), else_=1),
                asc(tenant_last_served.c.last_served_at),
                asc(
                    func.coalesce(
                        active_head.c.updated_at,
                        active_head.c.started_at,
                        active_head.c.created_at,
                    )
                ),
                asc(active_head.c.created_at),
                asc(active_head.c.id),
            )
            .limit(1)
        )
        .mappings()
        .first()
    )
    return dict(row) if row is not None else None


def _claim_active_playbook_run(
    db: Session,
    *,
    candidate_id: uuid.UUID,
    expected_updated_at: datetime | None,
) -> RemediationPlaybookRun | None:
    now = _utcnow_naive()
    if expected_updated_at is None:
        updated_at_match = RemediationPlaybookRun.updated_at.is_(None)
    else:
        updated_at_match = RemediationPlaybookRun.updated_at == expected_updated_at
    claimed = db.execute(
        update(RemediationPlaybookRun)
        .execution_options(synchronize_session=False)
        .where(
            RemediationPlaybookRun.id == candidate_id,
            RemediationPlaybookRun.status.in_(list(_ACTIVE_PLAYBOOK_STATUSES)),
            updated_at_match,
        )
        .values(updated_at=now)
    )
    if int(claimed.rowcount or 0) == 0:
        db.rollback()
        return None
    db.commit()
    return db.get(RemediationPlaybookRun, candidate_id)


def process_pending_playbook_runs(db: Session, *, max_runs: int | None = None) -> int:
    now = _utcnow_naive()
    processed = 0
    claimed_tenant_ids: set[uuid.UUID] = set()
    max_batch = max_runs or int(settings.remediation_worker_batch_size)
    for _ in range(max_batch):
        candidate = _select_active_playbook_run_candidate(
            db,
            excluded_tenant_ids=claimed_tenant_ids,
        )
        if candidate is None and claimed_tenant_ids:
            claimed_tenant_ids.clear()
            candidate = _select_active_playbook_run_candidate(
                db,
                excluded_tenant_ids=claimed_tenant_ids,
            )
        if candidate is None:
            break
        candidate_updated_at = _as_naive_utc(candidate.get("updated_at"))
        run = _claim_active_playbook_run(
            db,
            candidate_id=candidate["id"],
            expected_updated_at=candidate_updated_at,
        )
        if run is None:
            claimed_tenant_ids.add(candidate["tenant_id"])
            continue
        claimed_tenant_ids.add(run.tenant_id)
        suppressed, meta = _has_active_window(db, tenant_id=run.tenant_id, device_id=run.device_id)
        if suppressed:
            if run.status != "paused":
                _set_run_status(run, status="paused")
                run.last_error = f"automation window active ({meta.get('scope_type')})"
                _set_terminal_outcome(
                    run,
                    reason="suppressed_by_maintenance_window",
                    human_action_required=False,
                    human_action_hint=None,
                )
                db.add(run)
            db.commit()
            continue
        if run.status == "paused":
            _set_run_status(run, status="queued")
            run.last_error = None
            run.terminal_reason = None
            run.human_action_required = False
            run.human_action_hint = None
            db.add(run)
        if run.status == "queued":
            _set_run_status(run, status="running")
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
            _set_run_status(run, status="failed" if failed_count else "succeeded")
            if run.status == "failed" and not run.terminal_reason:
                _set_terminal_outcome(
                    run,
                    reason="playbook_failed",
                    human_action_required=True,
                    human_action_hint="Review failed remediation steps and execute manual remediation.",
                )
            run.ended_at = run.ended_at or now
            _finalize_run_terminal_state(run)
            db.add(run)
            try:
                from baseliner_server.services.incident_center import (
                    sync_queue_item_for_playbook_run,
                )

                sync_queue_item_for_playbook_run(db, playbook_run=run)
            except Exception:
                # Keep remediation worker resilient if incident-center persistence is unavailable.
                pass
            processed += 1
            db.commit()
            continue
        _process_step(db, playbook_run=run, step=next_step)
        _finalize_run_terminal_state(run)
        db.add(run)
        try:
            from baseliner_server.services.incident_center import (
                sync_queue_item_for_playbook_run,
            )

            sync_queue_item_for_playbook_run(db, playbook_run=run)
        except Exception:
            pass
        processed += 1
        db.commit()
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
            terminal_reason=("suppressed_by_maintenance_window" if suppressed else None),
            human_action_required=False,
            human_action_hint=None,
            diagnostic_meta_json=meta if suppressed else {},
            last_error="suppressed_by_automation_window" if suppressed else None,
            last_transition_at=_utcnow_naive(),
        )
        db.add(row)
        db.flush()
        _ensure_playbook_steps(db, playbook_run=row)
        created += 1
    return created
