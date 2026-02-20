"""Windows Event Log integration for Baseliner Agent.

Provides structured, low-noise Event Log emission for MSP observability.

Event Taxonomy:
- 1000: Service/agent started
- 1001: Agent stopped
- 1100: Enrollment succeeded
- 1101: Enrollment failed
- 1200: Policy fetch succeeded
- 1201: Policy fetch failed
- 1300: Run succeeded summary
- 1301: Run failed summary
- 1400: Report submitted
- 1401: Report submit failed/queued
- 1500: Heartbeat (optional, default off)
- 1600: State file corrupted; recovered from backup
- 1601: State file corrupted; reset to defaults

Usage:
    from baseliner_agent.windows_eventlog import emit_info, emit_warning, emit_error

    emit_info(1000, "Agent started", {"version": "1.0.0"})
    emit_error(1301, "Run failed", {"reason": "timeout"}, exc=exception)
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Any

# Throttling state: prevent spamming identical events in tight loops
_last_event_times: dict[tuple[int, str], float] = {}
_throttle_warned = False
_backend_notice_emitted = False

# Pywin32 imports (optional)
try:
    import win32evtlog
    import win32evtlogutil
except Exception:
    win32evtlog = None
    win32evtlogutil = None

# Event Log source name
EVENT_SOURCE = "BaselinerAgent"
EVENT_LOG = "Application"

# Configuration (populated by configure_eventlog)
_config = {
    "enabled": True,
    "level": "info",
    "heartbeat_enabled": False,
    "min_run_summary_interval_seconds": 300,
}


def configure_eventlog(
    enabled: bool = True,
    level: str = "info",
    heartbeat_enabled: bool = False,
    min_run_summary_interval_seconds: int = 300,
) -> None:
    """Configure EventLog emission settings."""
    _config["enabled"] = enabled
    _config["level"] = level.lower()
    _config["heartbeat_enabled"] = heartbeat_enabled
    _config["min_run_summary_interval_seconds"] = max(0, int(min_run_summary_interval_seconds))


def _should_emit(level: str) -> bool:
    """Check if events at this level should be emitted based on config."""
    if not _config["enabled"]:
        return False

    configured = str(_config.get("level") or "info").lower()
    levels = {"error": 0, "warning": 1, "info": 2, "debug": 3}
    return levels.get(level, 0) <= levels.get(configured, 2)


def _coerce_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _throttle_event(event_id: int, message: str, min_interval: int) -> bool:
    """Return True if event should be throttled (suppressed)."""
    if min_interval <= 0:
        return False

    key = (event_id, message[:100])  # Use truncated message as key
    now = time.time()
    last = _last_event_times.get(key, 0)

    if now - last < min_interval:
        return True

    _last_event_times[key] = now
    return False


def _truncate(s: str, max_len: int = 8000) -> str:
    """Truncate string to safe EventLog length."""
    if len(s) <= max_len:
        return s
    return s[: max_len - 20] + "\n[... truncated]"


def _format_message(event_id: int, message: str, data: dict[str, Any] | None = None) -> str:
    """Format structured message for EventLog."""
    parts = [f"[{event_id}] {message}"]

    if data:
        try:
            # Single-line JSON for compact structured data
            json_str = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            parts.append(f"Data: {json_str}")
        except Exception:
            parts.append(f"Data: {str(data)}")

    return _truncate("\n".join(parts))


def _emit_via_pywin32(event_type: int, event_id: int, message: str) -> bool:
    """Emit event using pywin32. Returns True on success."""
    if win32evtlogutil is None or win32evtlog is None:
        return False

    try:
        win32evtlogutil.ReportEvent(
            EVENT_SOURCE,
            event_id,
            eventType=event_type,
            strings=[message],
            data=None,
        )
        return True
    except Exception:
        return False


def _emit_via_eventcreate(event_type: str, event_id: int, message: str) -> bool:
    """Fallback: emit event using eventcreate.exe. Returns True on success."""
    try:
        # eventcreate only supports IDs 1-1000.
        event_id_clamped = event_id
        if event_id_clamped < 1:
            event_id_clamped = 1
        if event_id_clamped > 1000:
            event_id_clamped = 1000
        # eventcreate.exe is available on Windows by default
        cmd = [
            "eventcreate",
            "/T",
            event_type,  # INFORMATION, WARNING, ERROR
            "/ID",
            str(event_id_clamped),
            "/L",
            EVENT_LOG,
            "/SO",
            EVENT_SOURCE,
            "/D",
            message,
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=2,
            shell=False,
        )
        return result.returncode == 0
    except Exception:
        return False


def _file_log_warning(msg: str) -> None:
    """Log to file when EventLog emission fails (once per process)."""
    global _throttle_warned
    if _throttle_warned:
        return

    _throttle_warned = True
    try:
        programdata = os.environ.get("ProgramData", r"C:\ProgramData")
        log_file = os.path.join(programdata, "Baseliner", "logs", "eventlog-fallback.log")
        os.makedirs(os.path.dirname(log_file), exist_ok=True)

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def _file_log_event(level: str, event_id: int, message: str) -> None:
    """Persist event details to fallback file when EventLog backends are unavailable."""
    try:
        programdata = os.environ.get("ProgramData", r"C:\ProgramData")
        log_file = os.path.join(programdata, "Baseliner", "logs", "eventlog-fallback.log")
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(
                f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{level}] event_id={event_id} {message}\n"
            )
    except Exception:
        pass


def _note_backend_fallback() -> None:
    global _backend_notice_emitted
    if _backend_notice_emitted:
        return
    _backend_notice_emitted = True
    _file_log_warning("pywin32 EventLog backend unavailable; using fallback logging")


def emit_info(event_id: int, message: str, data: dict[str, Any] | None = None) -> None:
    """Emit an informational event to Windows Event Log."""
    if not _should_emit("info"):
        return

    # Special handling for run summary throttling
    if event_id == 1300:  # Run succeeded summary
        interval = _coerce_int(_config.get("min_run_summary_interval_seconds"), 0)
        if _throttle_event(event_id, message, interval):
            return

    # Heartbeat throttling
    if event_id == 1500 and not _config["heartbeat_enabled"]:
        return

    formatted = _format_message(event_id, message, data)

    # Try pywin32 first
    if win32evtlog is not None:
        if _emit_via_pywin32(win32evtlog.EVENTLOG_INFORMATION_TYPE, event_id, formatted):
            return
    else:
        _note_backend_fallback()

    # Fallback to eventcreate
    if _emit_via_eventcreate("INFORMATION", event_id, formatted):
        return

    _file_log_event("INFO", event_id, formatted)
    _file_log_warning(f"Failed to emit info event {event_id}")


def emit_warning(event_id: int, message: str, data: dict[str, Any] | None = None) -> None:
    """Emit a warning event to Windows Event Log."""
    if not _should_emit("warning"):
        return

    formatted = _format_message(event_id, message, data)

    # Try pywin32 first
    if win32evtlog is not None:
        if _emit_via_pywin32(win32evtlog.EVENTLOG_WARNING_TYPE, event_id, formatted):
            return
    else:
        _note_backend_fallback()

    # Fallback to eventcreate
    if _emit_via_eventcreate("WARNING", event_id, formatted):
        return

    _file_log_event("WARNING", event_id, formatted)
    _file_log_warning(f"Failed to emit warning event {event_id}")


def emit_error(
    event_id: int,
    message: str,
    data: dict[str, Any] | None = None,
    exc: Exception | None = None,
) -> None:
    """Emit an error event to Windows Event Log."""
    if not _should_emit("error"):
        return

    # Add exception details to data if provided
    if exc is not None:
        data = data or {}
        data["exception"] = f"{type(exc).__name__}: {str(exc)}"

    formatted = _format_message(event_id, message, data)

    # Try pywin32 first
    if win32evtlog is not None:
        if _emit_via_pywin32(win32evtlog.EVENTLOG_ERROR_TYPE, event_id, formatted):
            return
    else:
        _note_backend_fallback()

    # Fallback to eventcreate
    if _emit_via_eventcreate("ERROR", event_id, formatted):
        return

    _file_log_event("ERROR", event_id, formatted)
    _file_log_warning(f"Failed to emit error event {event_id}")
