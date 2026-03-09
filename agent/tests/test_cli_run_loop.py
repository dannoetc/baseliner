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
        self.subsystem_status: dict[str, dict[str, object]] = {}

    def save(self, _state_dir: str) -> None:
        return

    def record_subsystem_error(self, subsystem: str, error: Exception | str) -> None:
        self.subsystem_status[subsystem] = {"status": "error", "last_error": str(error)}

    def clear_subsystem_error(self, subsystem: str) -> None:
        if subsystem in self.subsystem_status:
            self.subsystem_status[subsystem] = {"status": "ok"}


class _DiskBackedLoopState:
    _disk: dict[str, object] = {
        "last_run_at": "old-run",
        "last_http_ok_at": "old-http",
        "apply_interval_seconds": None,
        "heartbeat_interval_seconds": None,
        "command_poll_interval_seconds": None,
        "jitter_seconds": None,
        "allow_run_library_script_commands": None,
        "next_apply_due_at": None,
        "next_heartbeat_due_at": None,
        "next_command_poll_due_at": None,
        "subsystem_status": {},
    }

    def __init__(self, snapshot: dict[str, object]) -> None:
        self.last_run_at = snapshot.get("last_run_at")
        self.last_http_ok_at = snapshot.get("last_http_ok_at")
        self.apply_interval_seconds = snapshot.get("apply_interval_seconds")
        self.heartbeat_interval_seconds = snapshot.get("heartbeat_interval_seconds")
        self.command_poll_interval_seconds = snapshot.get("command_poll_interval_seconds")
        self.jitter_seconds = snapshot.get("jitter_seconds")
        self.allow_run_library_script_commands = snapshot.get("allow_run_library_script_commands")
        self.next_apply_due_at = snapshot.get("next_apply_due_at")
        self.next_heartbeat_due_at = snapshot.get("next_heartbeat_due_at")
        self.next_command_poll_due_at = snapshot.get("next_command_poll_due_at")
        self.policy_agent_settings: dict[str, object] = {}
        raw_subsystem_status = snapshot.get("subsystem_status")
        self.subsystem_status: dict[str, dict[str, object]] = {}
        if isinstance(raw_subsystem_status, dict):
            self.subsystem_status = {
                str(key): value
                for key, value in raw_subsystem_status.items()
                if isinstance(value, dict)
            }

    @classmethod
    def load(cls, _state_dir: str) -> "_DiskBackedLoopState":
        return cls(dict(cls._disk))

    def save(self, _state_dir: str) -> None:
        self.__class__._disk.update(
            {
                "last_run_at": self.last_run_at,
                "last_http_ok_at": self.last_http_ok_at,
                "apply_interval_seconds": self.apply_interval_seconds,
                "heartbeat_interval_seconds": self.heartbeat_interval_seconds,
                "command_poll_interval_seconds": self.command_poll_interval_seconds,
                "jitter_seconds": self.jitter_seconds,
                "allow_run_library_script_commands": self.allow_run_library_script_commands,
                "next_apply_due_at": self.next_apply_due_at,
                "next_heartbeat_due_at": self.next_heartbeat_due_at,
                "next_command_poll_due_at": self.next_command_poll_due_at,
                "subsystem_status": self.subsystem_status,
            }
        )

    def record_subsystem_error(self, subsystem: str, error: Exception | str) -> None:
        self.subsystem_status[subsystem] = {"status": "error", "last_error": str(error)}

    def clear_subsystem_error(self, subsystem: str) -> None:
        if subsystem in self.subsystem_status:
            self.subsystem_status[subsystem] = {"status": "ok"}


def test_run_loop_continues_after_run_once_exception(monkeypatch) -> None:
    run_once_calls = {"n": 0}
    now = {"t": 0}

    def _fake_time() -> float:
        now["t"] += 1
        return float(now["t"])

    def _fake_run_once(*, server: str, state_dir: str, force: bool, **kwargs) -> None:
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
            drift_sweep_interval=86400,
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
            "drift_sweep_interval_seconds": 43200,
            "command_poll_interval_seconds": 5,
            "jitter_seconds": 2,
            "allow_run_library_script_commands": True,
            "queue_warn_depth": 200,
            "queue_warn_oldest_seconds": 1000,
        },
        apply_interval=900,
        heartbeat_interval=0,
        drift_sweep_interval=86400,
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
    assert resolved["drift_sweep_interval_seconds"] == 43200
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
        drift_sweep_interval=86400,
        command_poll_interval=10,
        jitter=0,
        force=False,
        allow_run_library_script_commands=False,
        stop_event=stop_event,
    )


def test_run_loop_preserves_run_once_state_updates_when_saving_scheduler(monkeypatch) -> None:
    stop_event = threading.Event()
    _DiskBackedLoopState._disk = {
        "last_run_at": "old-run",
        "last_http_ok_at": "old-http",
        "apply_interval_seconds": None,
        "heartbeat_interval_seconds": None,
        "command_poll_interval_seconds": None,
        "jitter_seconds": None,
        "allow_run_library_script_commands": None,
        "next_apply_due_at": None,
        "next_heartbeat_due_at": None,
        "next_command_poll_due_at": None,
        "subsystem_status": {},
    }

    monkeypatch.setattr(cli_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(cli_module.time, "time", lambda: 1.0)
    monkeypatch.setattr(cli_module, "write_health", lambda *args, **kwargs: None)

    def _fake_run_once(*, server: str, state_dir: str, force: bool, **kwargs) -> None:
        _DiskBackedLoopState._disk["last_run_at"] = "fresh-run"
        _DiskBackedLoopState._disk["last_http_ok_at"] = "fresh-http"
        stop_event.set()

    monkeypatch.setattr(cli_module, "run_once", _fake_run_once)
    monkeypatch.setattr(
        cli_module,
        "heartbeat_once",
        lambda **kwargs: {"policy_changed": False, "ok": True},
    )
    monkeypatch.setattr(cli_module.AgentState, "load", _DiskBackedLoopState.load)

    import baseliner_agent.device_commands as dc

    monkeypatch.setattr(dc, "process_device_commands_once", lambda **kwargs: False)

    cli_module._run_loop(
        server="https://example.test",
        state_dir="C:\\ProgramData\\Baseliner",
        apply_interval=60,
        heartbeat_interval=0,
        drift_sweep_interval=86400,
        command_poll_interval=10,
        jitter=0,
        force=False,
        allow_run_library_script_commands=False,
        stop_event=stop_event,
    )

    assert _DiskBackedLoopState._disk["last_run_at"] == "fresh-run"
    assert _DiskBackedLoopState._disk["last_http_ok_at"] == "fresh-http"
    assert _DiskBackedLoopState._disk["next_apply_due_at"] is not None


def test_run_loop_throttles_scheduler_persistence(monkeypatch) -> None:
    stop_event = threading.Event()
    loads = {"n": 0}

    class _PersistState(_LoopState):
        save_calls = 0

        @classmethod
        def load(cls, _state_dir: str) -> "_PersistState":
            loads["n"] += 1
            if loads["n"] >= 3:
                stop_event.set()
            return cls()

        def save(self, _state_dir: str) -> None:
            type(self).save_calls += 1

    times = iter([1.0, 1.0, 2.0, 2.0, 3.0, 3.0])
    monkeypatch.setattr(cli_module.time, "time", lambda: next(times, 3.0))
    monkeypatch.setattr(cli_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(cli_module, "run_once", lambda **kwargs: None)
    monkeypatch.setattr(
        cli_module,
        "heartbeat_once",
        lambda **kwargs: {"policy_changed": False, "ok": True},
    )
    monkeypatch.setattr(cli_module, "write_health", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli_module.AgentState, "load", _PersistState.load)

    import baseliner_agent.device_commands as dc

    monkeypatch.setattr(dc, "process_device_commands_once", lambda **kwargs: False)
    monkeypatch.setattr(dc, "flush_pending_command_completions", lambda **kwargs: None)

    cli_module._run_loop(
        server="https://example.test",
        state_dir="C:\\ProgramData\\Baseliner",
        apply_interval=60,
        heartbeat_interval=0,
        drift_sweep_interval=86400,
        command_poll_interval=10,
        jitter=0,
        force=False,
        allow_run_library_script_commands=False,
        stop_event=stop_event,
    )

    assert _PersistState.save_calls == 1


def test_run_loop_uses_force_apply_when_command_schedules_trigger(monkeypatch) -> None:
    stop_event = threading.Event()
    run_once_calls: list[bool] = []
    command_calls = {"n": 0}

    monkeypatch.setattr(cli_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(cli_module.time, "time", lambda: 1.0)
    monkeypatch.setattr(cli_module, "write_health", lambda *args, **kwargs: None)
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

    def _fake_run_once(*, server: str, state_dir: str, force: bool, **kwargs) -> None:
        run_once_calls.append(force)
        stop_event.set()

    monkeypatch.setattr(cli_module, "run_once", _fake_run_once)

    import baseliner_agent.device_commands as dc

    monkeypatch.setattr(dc, "flush_pending_command_completions", lambda **kwargs: None)

    def _fake_process_device_commands_once(*, trigger_run_fn=None, **kwargs) -> bool:
        command_calls["n"] += 1
        if command_calls["n"] == 1:
            assert callable(trigger_run_fn)
            trigger_run_fn(kwargs["server"], kwargs["state_dir"])
            return True
        return False

    monkeypatch.setattr(dc, "process_device_commands_once", _fake_process_device_commands_once)

    cli_module._run_loop(
        server="https://example.test",
        state_dir="C:\\ProgramData\\Baseliner",
        apply_interval=60,
        heartbeat_interval=0,
        drift_sweep_interval=86400,
        command_poll_interval=10,
        jitter=0,
        force=False,
        allow_run_library_script_commands=False,
        stop_event=stop_event,
    )

    assert run_once_calls == [True]
