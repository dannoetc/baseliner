from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import windows_service as windows_service_module  # noqa: E402


def test_maybe_launch_tray_companion_calls_launcher(monkeypatch) -> None:
    called: dict[str, object] = {}

    def _fake_launcher(*, exe_path, config_path, state_dir, pipe_name, logger=None):
        called["exe_path"] = exe_path
        called["config_path"] = config_path
        called["state_dir"] = state_dir
        called["pipe_name"] = pipe_name
        called["logger"] = logger
        return True

    monkeypatch.setattr(
        windows_service_module,
        "launch_tray_for_active_user_session",
        _fake_launcher,
    )

    logger = logging.getLogger("test.windows_service.tray")
    windows_service_module._maybe_launch_tray_companion(
        exe_path=r"C:\Program Files\Baseliner\baseliner-agent.exe",
        config_override=r"C:\ProgramData\Baseliner\agent.toml",
        state_override=r"C:\ProgramData\Baseliner",
        logger=logger,
    )

    assert called["exe_path"] == r"C:\Program Files\Baseliner\baseliner-agent.exe"
    assert called["config_path"] == r"C:\ProgramData\Baseliner\agent.toml"
    assert called["state_dir"] == r"C:\ProgramData\Baseliner"
    assert str(called["pipe_name"]).startswith("\\\\.\\pipe\\")
    assert called["logger"] is logger


def test_tray_launch_enabled_from_env() -> None:
    assert windows_service_module._tray_launch_enabled_from_env({}) is False
    assert (
        windows_service_module._tray_launch_enabled_from_env(
            {"BASELINER_TRAY_LAUNCH_MODE": "disabled"}
        )
        is False
    )
    assert (
        windows_service_module._tray_launch_enabled_from_env(
            {"BASELINER_TRAY_LAUNCH_MODE": "service"}
        )
        is True
    )
