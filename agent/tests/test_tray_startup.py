from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import tray_startup as tray_startup_module  # noqa: E402


def test_build_tray_startup_command_contains_expected_args(tmp_path: Path) -> None:
    cmd = tray_startup_module.build_tray_startup_command(
        config_path=tmp_path / "agent.toml",
        state_dir=tmp_path,
    )

    assert "tray" in cmd
    assert "--config" in cmd
    assert "--state-dir" in cmd


def test_enable_disable_and_is_enabled(monkeypatch) -> None:
    stored: dict[str, str] = {}

    def _read(name: str) -> str | None:
        return stored.get(name)

    def _write(name: str, value: str) -> bool:
        stored[name] = value
        return True

    def _delete(name: str) -> bool:
        stored.pop(name, None)
        return True

    monkeypatch.setattr(tray_startup_module, "_read_startup_value", _read)
    monkeypatch.setattr(tray_startup_module, "_write_startup_value", _write)
    monkeypatch.setattr(tray_startup_module, "_delete_startup_value", _delete)

    assert tray_startup_module.is_tray_startup_enabled() is False
    assert tray_startup_module.enable_tray_startup("cmd /c baseliner-agent tray") is True
    assert tray_startup_module.is_tray_startup_enabled() is True
    assert tray_startup_module.disable_tray_startup() is True
    assert tray_startup_module.is_tray_startup_enabled() is False
