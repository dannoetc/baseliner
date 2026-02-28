from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PACKAGING = ROOT / "packaging" / "tray_entrypoint.py"
sys.path.insert(0, str(SRC))


def _load_module():
    spec = importlib.util.spec_from_file_location("tray_entrypoint", str(PACKAGING))
    if spec is None or spec.loader is None:
        raise RuntimeError("failed to load tray_entrypoint module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tray_entrypoint_dispatches_to_run_tray(monkeypatch, tmp_path: Path) -> None:
    module = _load_module()
    cfg = tmp_path / "agent.toml"
    cfg.write_text("", encoding="utf-8")

    called: dict[str, object] = {}

    def _fake_run_tray(*, state_dir, config_path, refresh_seconds, pipe_name):
        called["state_dir"] = state_dir
        called["config_path"] = config_path
        called["refresh_seconds"] = refresh_seconds
        called["pipe_name"] = pipe_name
        return 0

    monkeypatch.setattr(module, "run_tray", _fake_run_tray)
    rc = module.main(
        [
            "--config",
            str(cfg),
            "--state-dir",
            str(tmp_path),
            "--refresh-seconds",
            "7",
        ]
    )

    assert rc == 0
    assert called["state_dir"] == str(tmp_path)
    assert called["config_path"] == cfg
    assert called["refresh_seconds"] == 7
    assert str(called["pipe_name"]).startswith("\\\\.\\pipe\\")
