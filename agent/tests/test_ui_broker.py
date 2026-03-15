from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import ui_broker as broker_module  # noqa: E402


def test_handle_ui_broker_request_ping() -> None:
    resp = broker_module.handle_ui_broker_request(
        {"request_id": "r1", "method": "Ping", "params": {}},
        state_dir="C:\\ProgramData\\Baseliner",
        config_path="C:\\ProgramData\\Baseliner\\agent.toml",
    )
    assert resp["ok"] is True
    assert resp["request_id"] == "r1"
    result = resp["result"]
    assert isinstance(result, dict)
    assert result["protocol_version"] == broker_module.UI_BROKER_PROTOCOL_VERSION


def test_handle_ui_broker_request_unknown_method() -> None:
    resp = broker_module.handle_ui_broker_request(
        {"request_id": "r2", "method": "DeleteEverything"},
        state_dir="C:\\ProgramData\\Baseliner",
        config_path="C:\\ProgramData\\Baseliner\\agent.toml",
    )
    assert resp["ok"] is False
    err = resp["error"] or {}
    assert err.get("code") == "unknown_method"


def test_handle_ui_broker_request_snapshot_uses_provider(monkeypatch) -> None:
    payload = {"tier": "healthy", "issues": []}
    monkeypatch.setattr(broker_module, "collect_ui_snapshot", lambda **_kwargs: payload)

    resp = broker_module.handle_ui_broker_request(
        {"request_id": "r3", "method": "GetSnapshot"},
        state_dir="C:\\ProgramData\\Baseliner",
        config_path="C:\\ProgramData\\Baseliner\\agent.toml",
    )
    assert resp["ok"] is True
    assert resp["result"] == payload


def test_handle_ui_broker_request_ping_lists_supported_methods() -> None:
    resp = broker_module.handle_ui_broker_request(
        {"request_id": "r4", "method": "Ping", "params": {}},
        state_dir="C:\\ProgramData\\Baseliner",
        config_path="C:\\ProgramData\\Baseliner\\agent.toml",
    )
    assert resp["ok"] is True
    result = resp["result"]
    assert isinstance(result, dict)
    assert "CreateSupportBundle" in (result.get("methods") or [])


def test_handle_ui_broker_request_create_support_bundle_uses_service_helper(monkeypatch) -> None:
    payload = {
        "path": r"C:\ProgramData\Baseliner\support-bundle-host.zip",
        "file_name": "support-bundle-host.zip",
        "exists": True,
        "generated_at": "2026-03-14T00:00:00+00:00",
    }

    monkeypatch.setattr(
        broker_module,
        "_create_support_bundle_result",
        lambda **_kwargs: payload,
    )

    resp = broker_module.handle_ui_broker_request(
        {
            "request_id": "r5",
            "method": "CreateSupportBundle",
            "params": {"since_hours": 12, "max_run_logs": 10, "include_queue": False},
        },
        state_dir="C:\\ProgramData\\Baseliner",
        config_path="C:\\ProgramData\\Baseliner\\agent.toml",
    )
    assert resp["ok"] is True
    assert resp["result"] == payload
