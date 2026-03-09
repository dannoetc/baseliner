from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .state import AgentState
from .status import get_status_data


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return (
            value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
        )
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _age_seconds(value: Any, *, now: datetime) -> int | None:
    dt = _parse_iso(value)
    if dt is None:
        return None
    delta = now - dt
    return max(0, int(delta.total_seconds()))


def _read_json_file(path: Path) -> tuple[dict[str, Any], str | None]:
    if not path.exists() or not path.is_file():
        return {}, None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return payload if isinstance(payload, dict) else {}, None
    except Exception as exc:
        return {}, str(exc)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _classify(
    *,
    service_exists: bool,
    service_state: str | None,
    enrolled: bool,
    consecutive_failures: int,
    last_run_status: str | None,
    last_http_ok_age_s: int | None,
    last_run_age_s: int | None,
    queue_depth: int,
    poll_interval_seconds: int,
    health_file_error: str | None,
    service_runtime_mode: str | None,
    service_run_loop_thread_alive: bool | None,
) -> tuple[str, list[str]]:
    issues: list[str] = []

    poll_interval_seconds = max(1, int(poll_interval_seconds))
    stale_warn_s = max(1800, poll_interval_seconds * 4)
    stale_error_s = max(21600, poll_interval_seconds * 24)

    service_state_upper = str(service_state or "").upper()
    if not service_exists:
        issues.append("service_missing")
    elif service_state_upper != "RUNNING":
        issues.append("service_not_running")
    elif (
        str(service_runtime_mode or "").lower() == "inproc"
        and service_run_loop_thread_alive is False
    ):
        issues.append("service_loop_not_running")

    if not enrolled:
        issues.append("not_enrolled")

    if consecutive_failures >= 3:
        issues.append("consecutive_failures_high")
    elif consecutive_failures > 0:
        issues.append("consecutive_failures")

    if str(last_run_status or "").lower() == "failed":
        issues.append("last_run_failed")

    if last_http_ok_age_s is None:
        issues.append("last_http_ok_unknown")
    elif last_http_ok_age_s >= stale_error_s:
        issues.append("http_stale_critical")
    elif last_http_ok_age_s >= stale_warn_s:
        issues.append("http_stale")

    if last_run_age_s is None:
        issues.append("last_run_unknown")
    elif last_run_age_s >= stale_error_s:
        issues.append("run_stale_critical")
    elif last_run_age_s >= stale_warn_s:
        issues.append("run_stale")

    if queue_depth >= 100:
        issues.append("queue_backlog_critical")
    elif queue_depth >= 20:
        issues.append("queue_backlog")

    if health_file_error:
        issues.append("health_file_parse_error")

    if any(
        key in issues
        for key in (
            "service_missing",
            "service_not_running",
            "service_loop_not_running",
            "not_enrolled",
            "consecutive_failures_high",
            "http_stale_critical",
            "run_stale_critical",
            "queue_backlog_critical",
        )
    ):
        return "error", issues

    if issues:
        return "warning", issues
    return "healthy", issues


def collect_ui_snapshot(
    *,
    state_dir: str | Path,
    config_path: str | Path,
    now: datetime | None = None,
) -> dict[str, Any]:
    now_dt = now.astimezone(timezone.utc) if now else _utcnow()
    sd = Path(state_dir)
    cfg = Path(config_path)

    status_data = get_status_data(sd, cfg)
    state = AgentState.load(sd)
    health, health_err = _read_json_file(sd / "health.json")

    run_health = _as_dict(health.get("run"))
    service_runtime_health = _as_dict(health.get("service_runtime"))
    queue_health = _as_dict(health.get("queue"))

    last_http_ok_at = run_health.get("last_http_ok_at") or state.last_http_ok_at
    last_run_at = state.last_run_at or run_health.get("last_run_at")

    service = status_data.get("service") or {}
    enrollment = status_data.get("enrollment") or {}
    config = status_data.get("config") or {}
    policy = status_data.get("policy") or {}
    health_status = status_data.get("health") or {}
    queue_status = status_data.get("queue") or {}

    queue_depth = int(queue_health.get("files") or queue_status.get("queued_reports") or 0)
    queue_bytes = int(queue_health.get("bytes") or 0)
    poll_interval_seconds = int(config.get("poll_interval_seconds") or 900)

    tier, issues = _classify(
        service_exists=bool(service.get("exists")),
        service_state=service.get("state"),
        enrolled=bool(enrollment.get("enrolled")),
        consecutive_failures=int(health_status.get("consecutive_failures") or 0),
        last_run_status=health_status.get("last_run_status"),
        last_http_ok_age_s=_age_seconds(last_http_ok_at, now=now_dt),
        last_run_age_s=_age_seconds(last_run_at, now=now_dt),
        queue_depth=queue_depth,
        poll_interval_seconds=poll_interval_seconds,
        health_file_error=health_err,
        service_runtime_mode=(
            service_runtime_health.get("mode")
            or getattr(state, "service_runtime_mode", None)
            or None
        ),
        service_run_loop_thread_alive=(
            service_runtime_health.get("run_loop_thread_alive")
            if isinstance(service_runtime_health.get("run_loop_thread_alive"), bool)
            else getattr(state, "service_run_loop_thread_alive", None)
        ),
    )

    return {
        "generated_at": _to_iso(now_dt),
        "tier": tier,
        "issues": issues,
        "connection": {
            "server_url": config.get("server_url")
            or health.get("server_url")
            or getattr(state, "last_server_url", None),
            "last_http_ok_at": last_http_ok_at,
            "last_http_ok_age_seconds": _age_seconds(last_http_ok_at, now=now_dt),
            "last_heartbeat_at": getattr(state, "last_heartbeat_at", None),
            "last_heartbeat_status": getattr(state, "last_heartbeat_status", None),
            "last_policy_poll_at": getattr(state, "last_policy_poll_at", None),
        },
        "agent": {
            "version": status_data.get("version") or getattr(state, "agent_version", None),
            "service_name": service.get("name"),
            "service_exists": bool(service.get("exists")),
            "service_state": service.get("state"),
            "start_type": service.get("start_type"),
            "enrolled": bool(enrollment.get("enrolled")),
            "device_id": enrollment.get("device_id") or getattr(state, "device_id", None),
            "device_key": enrollment.get("device_key") or getattr(state, "device_key", None),
            "token_present": bool(enrollment.get("token_present")),
        },
        "policy": {
            "last_applied_hash": policy.get("last_applied_hash")
            or getattr(state, "last_applied_policy_hash", None),
            "last_reported_hash": policy.get("last_reported_hash")
            or getattr(state, "last_reported_policy_hash", None),
            "last_full_sweep_hash": getattr(state, "last_full_sweep_policy_hash", None),
            "last_full_sweep_at": getattr(state, "last_full_sweep_at", None),
            "last_quick_run_at": getattr(state, "last_quick_run_at", None),
            "drift_suspected": bool(getattr(state, "drift_suspected", False)),
            "drift_reasons": list(getattr(state, "drift_reasons", []) or []),
            "force_full_sweep_pending": bool(getattr(state, "force_full_sweep_pending", False)),
            "last_run_at": last_run_at,
            "last_run_age_seconds": _age_seconds(last_run_at, now=now_dt),
            "last_run_status": health_status.get("last_run_status")
            or getattr(state, "last_run_status", None),
            "last_run_exit": health_status.get("last_run_exit")
            or getattr(state, "last_run_exit", None),
            "consecutive_failures": int(health_status.get("consecutive_failures") or 0),
        },
        "statistics": {
            "queued_reports": queue_depth,
            "queue_bytes": queue_bytes,
            "queue_max_files": queue_health.get("max_files"),
            "queue_max_bytes": queue_health.get("max_bytes"),
            "apply_interval_seconds": getattr(state, "apply_interval_seconds", None),
            "heartbeat_interval_seconds": getattr(state, "heartbeat_interval_seconds", None),
            "next_apply_due_at": getattr(state, "next_apply_due_at", None),
            "next_heartbeat_due_at": getattr(state, "next_heartbeat_due_at", None),
            "service_runtime_mode": service_runtime_health.get("mode")
            or getattr(state, "service_runtime_mode", None),
            "service_run_loop_thread_alive": (
                service_runtime_health.get("run_loop_thread_alive")
                if isinstance(service_runtime_health.get("run_loop_thread_alive"), bool)
                else getattr(state, "service_run_loop_thread_alive", None)
            ),
            "service_last_loop_tick_at": service_runtime_health.get("last_loop_tick_at")
            or getattr(state, "service_last_loop_tick_at", None),
            "service_loop_exception_count_rolling": (
                service_runtime_health.get("loop_exception_count_rolling")
                if service_runtime_health.get("loop_exception_count_rolling") is not None
                else getattr(state, "service_loop_exception_count_rolling", 0)
            ),
            "service_degraded_mode": (
                service_runtime_health.get("degraded_mode")
                if isinstance(service_runtime_health.get("degraded_mode"), bool)
                else getattr(state, "service_degraded_mode", None)
            ),
        },
        "paths": status_data.get("paths") or {},
        "health_file_error": health_err,
    }


def format_snapshot_text(snapshot: dict[str, Any]) -> str:
    agent = snapshot.get("agent") or {}
    conn = snapshot.get("connection") or {}
    pol = snapshot.get("policy") or {}
    stats = snapshot.get("statistics") or {}
    paths = snapshot.get("paths") or {}
    issues = snapshot.get("issues") or []

    lines = [
        "Baseliner Agent",
        "===============",
        "",
        f"Tier: {snapshot.get('tier', 'unknown')}",
        f"Generated: {snapshot.get('generated_at')}",
    ]
    if issues:
        lines.append(f"Issues: {', '.join(str(x) for x in issues)}")
    lines.extend(
        [
            "",
            "Connection",
            f"  Server: {conn.get('server_url') or 'Not configured'}",
            f"  Last HTTP OK: {conn.get('last_http_ok_at') or 'Never'}",
            f"  Last Heartbeat: {conn.get('last_heartbeat_at') or 'Never'}",
            f"  Heartbeat Status: {conn.get('last_heartbeat_status') or 'Unknown'}",
            "",
            "Agent",
            f"  Version: {agent.get('version') or 'Unknown'}",
            f"  Service: {agent.get('service_state') or 'UNKNOWN'}",
            f"  Enrolled: {bool(agent.get('enrolled'))}",
            f"  Device: {agent.get('device_key') or '(missing)'}",
            "",
            "Policy / Runs",
            f"  Last Run At: {pol.get('last_run_at') or 'Never'}",
            f"  Last Run Status: {pol.get('last_run_status') or 'Unknown'}",
            f"  Consecutive Failures: {pol.get('consecutive_failures') or 0}",
            "",
            "Statistics",
            f"  Queue Depth: {stats.get('queued_reports') or 0}",
            f"  Queue Bytes: {stats.get('queue_bytes') or 0}",
            f"  Apply Interval: {stats.get('apply_interval_seconds') or 'n/a'}",
            f"  Heartbeat Interval: {stats.get('heartbeat_interval_seconds') or 'n/a'}",
            "",
            "Paths",
            f"  State: {paths.get('state_dir') or 'n/a'}",
            f"  Config: {paths.get('config') or 'n/a'}",
            f"  Logs: {paths.get('logs_dir') or 'n/a'}",
        ]
    )
    return "\n".join(lines)
