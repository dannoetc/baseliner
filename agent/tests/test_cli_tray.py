from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import cli as cli_module  # noqa: E402


def test_cli_tray_dispatches_to_run_tray(monkeypatch, tmp_path: Path) -> None:
    cfg_path = tmp_path / "agent.toml"
    cfg_path.write_text(
        """
[agent]
state_dir = "__STATE_DIR__"
""".strip().replace("__STATE_DIR__", str(tmp_path).replace("\\", "\\\\")),
        encoding="utf-8",
    )

    called: dict[str, object] = {}

    def _fake_run_tray(
        *,
        state_dir: str,
        config_path: Path,
        refresh_seconds: int,
        pipe_name: str,
    ) -> int:
        called["state_dir"] = state_dir
        called["config_path"] = config_path
        called["refresh_seconds"] = refresh_seconds
        called["pipe_name"] = pipe_name
        return 0

    monkeypatch.setattr("baseliner_agent.tray_app.run_tray", _fake_run_tray)

    rc = cli_module.main(
        ["--config", str(cfg_path), "--state-dir", str(tmp_path), "tray", "--refresh-seconds", "9"]
    )

    assert rc == 0
    assert called["state_dir"] == str(tmp_path)
    assert called["config_path"] == cfg_path
    assert called["refresh_seconds"] == 9
    assert str(called["pipe_name"]).startswith("\\\\.\\pipe\\")


def test_cli_tray_status_outputs_json(monkeypatch, tmp_path: Path, capsys) -> None:
    cfg_path = tmp_path / "agent.toml"
    cfg_path.write_text("", encoding="utf-8")

    payload = {"tier": "healthy", "generated_at": "2026-02-27T00:00:00+00:00"}
    monkeypatch.setattr(
        "baseliner_agent.ui_snapshot.collect_ui_snapshot", lambda **_kwargs: payload
    )

    rc = cli_module.main(["--config", str(cfg_path), "--state-dir", str(tmp_path), "tray-status"])
    out = capsys.readouterr().out

    assert rc == 0
    assert json.loads(out)["tier"] == "healthy"


def test_cli_ui_broker_outputs_json(monkeypatch, capsys) -> None:
    payload = {"request_id": "x1", "ok": True, "result": {"protocol_version": "v1"}, "error": None}
    monkeypatch.setattr(
        "baseliner_agent.ui_broker_client.request_ui_broker", lambda **_kwargs: payload
    )

    rc = cli_module.main(["ui-broker", "--method", "Ping"])
    out = capsys.readouterr().out

    assert rc == 0
    assert json.loads(out)["ok"] is True


def test_cli_ui_broker_create_support_bundle_passes_params(monkeypatch, capsys) -> None:
    captured: dict[str, object] = {}

    def _fake_request_ui_broker(**kwargs):
        captured.update(kwargs)
        return {
            "request_id": "x2",
            "ok": True,
            "result": {"path": r"C:\ProgramData\Baseliner\support-bundle.zip"},
            "error": None,
        }

    monkeypatch.setattr(
        "baseliner_agent.ui_broker_client.request_ui_broker",
        _fake_request_ui_broker,
    )

    rc = cli_module.main(
        [
            "ui-broker",
            "--method",
            "CreateSupportBundle",
            "--since-hours",
            "6",
            "--max-run-logs",
            "12",
            "--no-queue",
        ]
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert json.loads(out)["ok"] is True
    assert captured["method"] == "CreateSupportBundle"
    assert captured["params"] == {
        "since_hours": 6,
        "max_run_logs": 12,
        "include_queue": False,
    }
