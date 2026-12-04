from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent.status import _query_service_status, get_status_data  # noqa: E402


def test_service_status_queries_do_not_open_console_windows(monkeypatch) -> None:
    commands: list[list[str]] = []
    no_window = 0x08000000
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", no_window, raising=False)

    def fake_run(command, **kwargs):
        commands.append(command)
        assert kwargs["creationflags"] == no_window
        output = "STATE : 4 RUNNING" if command[1] == "query" else "START_TYPE : 2 AUTO_START"
        return subprocess.CompletedProcess(command, 0, stdout=output, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    status = _query_service_status()

    assert commands == [["sc", "query", "BaselinerAgent"], ["sc", "qc", "BaselinerAgent"]]
    assert status["state"] == "RUNNING"
    assert status["start_type"] == "AUTO_START"


def test_status_enrolled_when_token_exists_without_device_id(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "state.json").write_text(json.dumps({"device_key": "host-a"}), encoding="utf-8")
    (tmp_path / "device_token.dpapi").write_text("token", encoding="ascii")
    config_path = tmp_path / "agent.toml"
    config_path.write_text("", encoding="utf-8")

    monkeypatch.setattr(
        "baseliner_agent.status._query_service_status",
        lambda: {
            "name": "BaselinerAgent",
            "exists": True,
            "state": "RUNNING",
            "start_type": "AUTO_START",
        },
    )

    data = get_status_data(tmp_path, config_path)
    enroll = data["enrollment"]
    assert enroll["enrolled"] is True
    assert enroll["device_id"] is None
    assert enroll["token_present"] is True
    assert enroll["enrollment_source"] == "token_file_only"
