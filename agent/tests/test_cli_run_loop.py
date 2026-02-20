from __future__ import annotations

import sys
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
