"""Agent status command implementation."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .state import AgentState, get_installed_agent_version


def _query_service_status() -> dict[str, Any]:
    """Query Windows service status using sc.exe."""
    svc_name = "BaselinerAgent"
    status = {
        "name": svc_name,
        "exists": False,
        "state": None,
        "start_type": None,
    }

    try:
        result = subprocess.run(
            ["sc", "query", svc_name],
            capture_output=True,
            text=True,
            timeout=3,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        if result.returncode == 0:
            status["exists"] = True
            output = result.stdout

            # Parse sc query output
            for line in output.split("\n"):
                line = line.strip()
                if "STATE" in line:
                    # Format: "STATE              : 4  RUNNING"
                    parts = line.split(":", 1)
                    if len(parts) == 2:
                        state_part = parts[1].strip()
                        # Extract state name (last word)
                        words = state_part.split()
                        if words:
                            status["state"] = words[-1]

        # Get startup type
        if status["exists"]:
            result2 = subprocess.run(
                ["sc", "qc", svc_name],
                capture_output=True,
                text=True,
                timeout=3,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result2.returncode == 0:
                for line in result2.stdout.split("\n"):
                    line = line.strip()
                    if "START_TYPE" in line:
                        parts = line.split(":", 1)
                        if len(parts) == 2:
                            # Format: "START_TYPE         : 2   AUTO_START"
                            type_part = parts[1].strip()
                            words = type_part.split()
                            if words:
                                status["start_type"] = words[-1]
    except Exception:
        pass

    return status


def _count_queued_reports(state_dir: Path) -> int:
    """Count queued report files."""
    queue_dir = state_dir / "queue"
    if not queue_dir.exists() or not queue_dir.is_dir():
        return 0

    try:
        return len([p for p in queue_dir.glob("*.json") if p.is_file()])
    except Exception:
        return 0


def get_status_data(state_dir: str | Path, config_path: Path) -> dict[str, Any]:
    """Gather agent status data."""
    sd = Path(state_dir)

    # Load state
    state = AgentState.load(sd)

    # Version
    version = get_installed_agent_version() or state.agent_version

    # Service status (Windows only, graceful fallback)
    service = _query_service_status()

    # Enrollment status
    token_present = (sd / "device_token.dpapi").is_file()
    enrolled = bool(state.device_id) or token_present
    if state.device_id and token_present:
        enrollment_source = "device_id_and_token"
    elif state.device_id:
        enrollment_source = "device_id_only"
    elif token_present:
        enrollment_source = "token_file_only"
    else:
        enrollment_source = "none"

    # Queued reports
    queued_count = _count_queued_reports(sd)

    # Load config for display (avoid importing full config module to prevent circular deps)
    from .config import load_config

    cfg = load_config(config_path)

    # Paths
    logs_dir = sd / "logs"

    return {
        "version": version,
        "service": service,
        "enrollment": {
            "enrolled": enrolled,
            "device_id": state.device_id,
            "device_key": state.device_key,
            "token_present": token_present,
            "enrollment_source": enrollment_source,
        },
        "policy": {
            "last_applied_hash": state.last_applied_policy_hash,
            "last_reported_hash": state.last_reported_policy_hash,
            "last_full_sweep_hash": state.last_full_sweep_policy_hash,
            "last_full_sweep_at": state.last_full_sweep_at,
            "last_quick_run_at": state.last_quick_run_at,
            "drift_suspected": state.drift_suspected,
            "drift_reasons": list(state.drift_reasons or []),
            "force_full_sweep_pending": state.force_full_sweep_pending,
            "last_run_at": state.last_run_at,
        },
        "health": {
            "last_success_at": state.last_success_at,
            "last_failed_at": state.last_failed_at,
            "consecutive_failures": state.consecutive_failures,
            "last_run_status": state.last_run_status,
            "last_run_exit": state.last_run_exit,
            "service_runtime_mode": state.service_runtime_mode,
            "service_run_loop_thread_alive": state.service_run_loop_thread_alive,
            "service_last_loop_tick_at": state.service_last_loop_tick_at,
            "service_loop_exception_count_rolling": state.service_loop_exception_count_rolling,
            "service_restart_backoff_seconds_current": state.service_restart_backoff_seconds_current,
            "service_degraded_mode": state.service_degraded_mode,
        },
        "queue": {
            "queued_reports": queued_count,
        },
        "config": {
            "server_url": cfg.server_url,
            "poll_interval_seconds": cfg.poll_interval_seconds,
            "heartbeat_interval_seconds": cfg.heartbeat_interval_seconds,
            "drift_sweep_interval_seconds": getattr(cfg, "drift_sweep_interval_seconds", 86400),
            "tags": cfg.tags or {},
        },
        "paths": {
            "state_dir": str(sd),
            "config": str(config_path),
            "logs_dir": str(logs_dir),
        },
    }


def format_status_human(data: dict[str, Any]) -> str:
    """Format status data as human-readable text."""
    lines = []

    lines.append("Baseliner Agent Status")
    lines.append("======================")
    lines.append("")

    # Version
    lines.append(f"Version: {data['version']}")
    lines.append("")

    # Service
    svc = data["service"]
    if svc["exists"]:
        state = svc.get("state", "UNKNOWN")
        start_type = svc.get("start_type", "UNKNOWN")
        lines.append(f"Service: {svc['name']}")
        lines.append(f"  State: {state}")
        lines.append(f"  Start Type: {start_type}")
    else:
        lines.append("Service: Not installed")
    lines.append("")

    # Enrollment
    enroll = data["enrollment"]
    if enroll["enrolled"]:
        lines.append("Enrollment: ✓ Enrolled")
        lines.append(f"  Device ID: {enroll.get('device_id') or '(missing)'}")
        lines.append(f"  Device Key: {enroll.get('device_key') or '(missing)'}")
        lines.append(f"  Token Present: {bool(enroll.get('token_present'))}")
        lines.append(f"  Source: {enroll.get('enrollment_source')}")
    else:
        lines.append("Enrollment: ✗ Not enrolled")
    lines.append("")

    # Policy
    policy = data["policy"]
    lines.append("Policy:")
    lines.append(f"  Last Applied Hash: {policy['last_applied_hash'] or 'None'}")
    lines.append(f"  Last Run: {policy['last_run_at'] or 'Never'}")
    lines.append("")

    # Health
    health = data["health"]
    lines.append("Health:")
    lines.append(f"  Last Success: {health['last_success_at'] or 'Never'}")
    if health["consecutive_failures"] > 0:
        lines.append(f"  Consecutive Failures: {health['consecutive_failures']}")
    if health["last_run_status"]:
        lines.append(f"  Last Run Status: {health['last_run_status']}")
    lines.append("")

    # Queue
    queue = data["queue"]
    lines.append(f"Queue: {queue['queued_reports']} queued report(s)")
    lines.append("")

    # Config
    cfg = data["config"]
    lines.append("Configuration:")
    lines.append(f"  Server: {cfg['server_url'] or 'Not configured'}")
    lines.append(f"  Poll Interval: {cfg['poll_interval_seconds']}s")
    if cfg["heartbeat_interval_seconds"] > 0:
        lines.append(f"  Heartbeat Interval: {cfg['heartbeat_interval_seconds']}s")
    if cfg["tags"]:
        lines.append(f"  Tags: {', '.join(f'{k}={v}' for k, v in cfg['tags'].items())}")
    lines.append("")

    # Paths
    paths = data["paths"]
    lines.append("Paths:")
    lines.append(f"  State: {paths['state_dir']}")
    lines.append(f"  Config: {paths['config']}")
    lines.append(f"  Logs: {paths['logs_dir']}")

    return "\n".join(lines)


def run_status(state_dir: str | Path, config_path: Path, json_output: bool = False) -> int:
    """Execute status command."""
    try:
        data = get_status_data(state_dir, config_path)

        if json_output:
            print(json.dumps(data, indent=2, sort_keys=True))
        else:
            print(format_status_human(data))

        return 0
    except Exception as e:
        print(f"[ERROR] Failed to get status: {e}")
        return 1
