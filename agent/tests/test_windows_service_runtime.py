from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import windows_service as windows_service_module  # noqa: E402


def test_service_run_mode_defaults_to_inproc() -> None:
    assert (
        windows_service_module._service_run_mode_from_env({})
        == windows_service_module.SERVICE_RUN_MODE_INPROC
    )


def test_service_run_mode_allows_childproc_aliases() -> None:
    assert (
        windows_service_module._service_run_mode_from_env(
            {windows_service_module.SERVICE_RUN_MODE_ENV: "childproc"}
        )
        == windows_service_module.SERVICE_RUN_MODE_CHILDPROC
    )
    assert (
        windows_service_module._service_run_mode_from_env(
            {windows_service_module.SERVICE_RUN_MODE_ENV: "legacy"}
        )
        == windows_service_module.SERVICE_RUN_MODE_CHILDPROC
    )


def test_env_int_clamps_and_falls_back() -> None:
    env = {"TEST_INT": "5000"}
    old = dict(windows_service_module.os.environ)
    try:
        windows_service_module.os.environ.update(env)
        assert windows_service_module._env_int("TEST_INT", 10, min_value=1, max_value=100) == 100
        windows_service_module.os.environ["TEST_INT"] = "-5"
        assert windows_service_module._env_int("TEST_INT", 10, min_value=1, max_value=100) == 1
        windows_service_module.os.environ["TEST_INT"] = "bad"
        assert windows_service_module._env_int("TEST_INT", 10, min_value=1, max_value=100) == 10
    finally:
        windows_service_module.os.environ.clear()
        windows_service_module.os.environ.update(old)


def test_run_inproc_loop_passes_drift_sweep_interval(monkeypatch) -> None:
    captured: dict[str, object] = {}

    import baseliner_agent.cli as cli_module

    monkeypatch.setattr(cli_module, "_run_loop", lambda **kwargs: captured.update(kwargs))

    class _Cfg:
        poll_interval_seconds = 900
        heartbeat_interval_seconds = 60
        drift_sweep_interval_seconds = 43200
        command_poll_interval_seconds = 10
        command_burst_repoll_limit = 2
        command_burst_repoll_delay_seconds = 1
        jitter_seconds = 5
        allow_run_library_script_commands = True

    class _StubService:
        def __init__(self) -> None:
            self.run_loop_stop_event = object()

        def _record_loop_tick(self, payload=None) -> None:
            _ = payload

    service = _StubService()
    windows_service_module.BaselinerService._run_inproc_loop(
        service,
        server="https://example.test",
        state_dir=r"C:\ProgramData\Baseliner",
        cfg=_Cfg(),
    )

    assert captured["server"] == "https://example.test"
    assert captured["state_dir"] == r"C:\ProgramData\Baseliner"
    assert captured["drift_sweep_interval"] == 43200
