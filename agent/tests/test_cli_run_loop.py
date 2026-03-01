from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import cli as cli_module  # noqa: E402


class _LoopState:
    def __init__(self) -> None:
        self.apply_interval_seconds = None
        self.heartbeat_interval_seconds = None
        self.next_apply_due_at = None
        self.next_heartbeat_due_at = None
        self.next_command_poll_due_at = None
        self.command_poll_interval_seconds = None
        self.jitter_seconds = None
        self.allow_run_library_script_commands = None
        self.policy_agent_settings: dict[str, object] = {}

    def save(self, _state_dir: str) -> None:
        return


def test_run_loop_continues_after_run_once_exception(monkeypatch) -> None:
    run_once_calls = {"n": 0}
    now = {"t": 0}

    def _fake_time() -> float:
        now["t"] += 1
        return float(now["t"])

    def _fake_run_once(*, server: str, state_dir: str, force: bool) -> None:
        run_once_calls["n"] += 1
        if run_once_calls["n"] == 1:
            raise RuntimeError("boom")
        raise KeyboardInterrupt()

    monkeypatch.setattr(cli_module.time, "time", _fake_time)
    monkeypatch.setattr(cli_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(cli_module, "run_once", _fake_run_once)
    monkeypatch.setattr(
        cli_module,
        "heartbeat_once",
        lambda **kwargs: {"policy_changed": False, "ok": True},
    )
    monkeypatch.setattr(
        cli_module.AgentState,
        "load",
        lambda _state_dir: _LoopState(),
    )
    monkeypatch.setattr(cli_module, "write_health", lambda *args, **kwargs: None)

    import baseliner_agent.device_commands as dc

    monkeypatch.setattr(dc, "process_device_commands_once", lambda **kwargs: False)

    with pytest.raises(KeyboardInterrupt):
        cli_module._run_loop(
            server="https://example.test",
            state_dir="C:\\ProgramData\\Baseliner",
            apply_interval=1,
            heartbeat_interval=0,
            command_poll_interval=1,
            jitter=0,
            force=False,
            allow_run_library_script_commands=False,
        )

    # If exception containment failed, _run_loop would have terminated after the first call.
    assert run_once_calls["n"] >= 2


def test_resolve_policy_runtime_settings_overrides_base_values() -> None:
    resolved = cli_module._resolve_policy_runtime_settings(
        policy_settings={
            "poll_interval_seconds": 120,
            "heartbeat_interval_seconds": 30,
            "command_poll_interval_seconds": 5,
            "jitter_seconds": 2,
            "allow_run_library_script_commands": True,
            "queue_warn_depth": 200,
            "queue_warn_oldest_seconds": 1000,
        },
        apply_interval=900,
        heartbeat_interval=0,
        command_poll_interval=10,
        jitter_seconds=0,
        allow_run_library_script_commands=False,
        command_burst_repoll_limit=2,
        command_burst_repoll_delay_seconds=1,
        queue_warn_depth=100,
        queue_warn_oldest_seconds=7200,
    )
    assert resolved["apply_interval_seconds"] == 120
    assert resolved["heartbeat_interval_seconds"] == 30
    assert resolved["command_poll_interval_seconds"] == 5
    assert resolved["jitter_seconds"] == 2
    assert resolved["allow_run_library_script_commands"] is True
    assert resolved["queue_warn_depth"] == 200
    assert resolved["queue_warn_oldest_seconds"] == 1000


def test_run_loop_returns_immediately_when_stop_event_is_set(monkeypatch) -> None:
    stop_event = threading.Event()
    stop_event.set()

    monkeypatch.setattr(
        cli_module.AgentState,
        "load",
        lambda _state_dir: (_ for _ in ()).throw(RuntimeError("should not load state")),
    )

    cli_module._run_loop(
        server="https://example.test",
        state_dir="C:\\ProgramData\\Baseliner",
        apply_interval=60,
        heartbeat_interval=0,
        command_poll_interval=10,
        jitter=0,
        force=False,
        allow_run_library_script_commands=False,
        stop_event=stop_event,
    )
