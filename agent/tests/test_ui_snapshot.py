from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import ui_snapshot as ui_snapshot_module  # noqa: E402


class _StubState:
    def __init__(self, **kwargs) -> None:
        self.last_http_ok_at = kwargs.get("last_http_ok_at")
        self.last_run_at = kwargs.get("last_run_at")
        self.last_heartbeat_at = kwargs.get("last_heartbeat_at")
        self.last_heartbeat_status = kwargs.get("last_heartbeat_status")
        self.last_policy_poll_at = kwargs.get("last_policy_poll_at")
        self.last_server_url = kwargs.get("last_server_url")
        self.agent_version = kwargs.get("agent_version", "0.6.0")
        self.device_id = kwargs.get("device_id")
        self.device_key = kwargs.get("device_key")
        self.last_applied_policy_hash = kwargs.get("last_applied_policy_hash")
        self.last_reported_policy_hash = kwargs.get("last_reported_policy_hash")
        self.last_run_status = kwargs.get("last_run_status")
        self.last_run_exit = kwargs.get("last_run_exit")
        self.apply_interval_seconds = kwargs.get("apply_interval_seconds")
        self.heartbeat_interval_seconds = kwargs.get("heartbeat_interval_seconds")
        self.next_apply_due_at = kwargs.get("next_apply_due_at")
        self.next_heartbeat_due_at = kwargs.get("next_heartbeat_due_at")


def _base_status() -> dict:
    return {
        "version": "0.6.0",
        "service": {
            "name": "BaselinerAgent",
            "exists": True,
            "state": "RUNNING",
            "start_type": "AUTO_START",
        },
        "enrollment": {
            "enrolled": True,
            "device_id": "dev-1",
            "device_key": "DESKTOP-1",
            "token_present": True,
        },
        "policy": {
            "last_applied_hash": "a1",
            "last_reported_hash": "a1",
            "last_run_at": "2026-02-27T12:00:00+00:00",
        },
        "health": {
            "consecutive_failures": 0,
            "last_run_status": "succeeded",
            "last_run_exit": 0,
        },
        "queue": {"queued_reports": 0},
        "config": {
            "server_url": "https://api.example.test",
            "poll_interval_seconds": 900,
            "heartbeat_interval_seconds": 300,
            "tags": {},
        },
        "paths": {
            "state_dir": "C:\\ProgramData\\Baseliner",
            "config": "C:\\ProgramData\\Baseliner\\agent.toml",
            "logs_dir": "C:\\ProgramData\\Baseliner\\logs",
        },
    }


def test_collect_ui_snapshot_reports_healthy(monkeypatch, tmp_path: Path) -> None:
    health = {
        "run": {"last_http_ok_at": "2026-02-27T12:10:00+00:00"},
        "queue": {"files": 0, "bytes": 0, "max_files": 1000, "max_bytes": 104857600},
    }
    (tmp_path / "health.json").write_text(json.dumps(health), encoding="utf-8")

    monkeypatch.setattr(
        ui_snapshot_module, "get_status_data", lambda *_args, **_kwargs: _base_status()
    )
    monkeypatch.setattr(
        ui_snapshot_module.AgentState,
        "load",
        lambda _sd: _StubState(
            last_run_at="2026-02-27T12:05:00+00:00",
            last_heartbeat_at="2026-02-27T12:10:00+00:00",
            last_heartbeat_status="succeeded",
        ),
    )

    snap = ui_snapshot_module.collect_ui_snapshot(
        state_dir=tmp_path,
        config_path=tmp_path / "agent.toml",
        now=datetime(2026, 2, 27, 12, 12, tzinfo=timezone.utc),
    )

    assert snap["tier"] == "healthy"
    assert snap["statistics"]["queued_reports"] == 0
    assert snap["connection"]["last_http_ok_age_seconds"] == 120


def test_collect_ui_snapshot_reports_error_when_service_stopped(
    monkeypatch, tmp_path: Path
) -> None:
    status = _base_status()
    status["service"]["state"] = "STOPPED"

    monkeypatch.setattr(ui_snapshot_module, "get_status_data", lambda *_args, **_kwargs: status)
    monkeypatch.setattr(
        ui_snapshot_module.AgentState,
        "load",
        lambda _sd: _StubState(
            last_http_ok_at="2026-02-27T12:10:00+00:00",
            last_run_at="2026-02-27T12:10:00+00:00",
        ),
    )

    snap = ui_snapshot_module.collect_ui_snapshot(
        state_dir=tmp_path,
        config_path=tmp_path / "agent.toml",
        now=datetime(2026, 2, 27, 12, 12, tzinfo=timezone.utc),
    )

    assert snap["tier"] == "error"
    assert "service_not_running" in snap["issues"]


def test_collect_ui_snapshot_tolerates_corrupt_health_file(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "health.json").write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(
        ui_snapshot_module, "get_status_data", lambda *_args, **_kwargs: _base_status()
    )
    monkeypatch.setattr(
        ui_snapshot_module.AgentState,
        "load",
        lambda _sd: _StubState(
            last_http_ok_at="2026-02-27T12:10:00+00:00",
            last_run_at="2026-02-27T12:10:00+00:00",
        ),
    )

    snap = ui_snapshot_module.collect_ui_snapshot(
        state_dir=tmp_path,
        config_path=tmp_path / "agent.toml",
        now=datetime(2026, 2, 27, 12, 12, tzinfo=timezone.utc),
    )

    assert snap["health_file_error"] is not None
    assert "health_file_parse_error" in snap["issues"]
