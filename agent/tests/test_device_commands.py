from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from baseliner_agent.device_commands import process_device_commands_once
from baseliner_agent.http_client import ApiResponse
from baseliner_agent.state import AgentState


@dataclass
class _FakeClient:
    responses: dict[tuple[str, str], ApiResponse]
    calls: list[tuple[str, str, Any]]

    def request_json(
        self,
        method: str,
        path: str,
        *,
        payload: Any | None = None,
        **_: Any,
    ) -> ApiResponse:
        self.calls.append((method, path, payload))
        return self.responses[(method, path)]


def test_process_device_commands_none(monkeypatch, tmp_path):
    # No command (204)
    (tmp_path / "state.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data=None, status=204, headers={}, request_id=None
            )
        },
        calls=[],
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is False
    assert client.calls == [("GET", "/api/v1/device/commands/next", None)]


def test_process_device_commands_trigger_run(monkeypatch, tmp_path):
    # Setup state + token
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "11111111-1111-1111-1111-111111111111"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "trigger_run", "payload": {"reason": "t"}},
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "succeeded"},
                status=200,
                headers={},
                request_id=None,
            ),
        },
        calls=[],
    )

    called = {"n": 0}

    def _trigger(_server: str, _state_dir: str) -> None:
        called["n"] += 1

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client, trigger_run_fn=_trigger
    )
    assert processed is True
    assert called["n"] == 1

    # Ensure completion posted with succeeded
    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"
    assert "output" in body


def test_process_device_commands_one_off_collect_diagnostics(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps(
            {
                "device_id": "d1",
                "device_key": "k1",
                "agent_version": "0.1.0-dev",
                "last_run_at": "2020-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "22222222-2222-2222-2222-222222222222"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "one_off", "payload": {"op": "collect_diagnostics"}},
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "succeeded"},
                status=200,
                headers={},
                request_id=None,
            ),
        },
        calls=[],
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    out = json.loads(body["output"])
    assert out["device_id"] == "d1"
    assert out["device_key"] == "k1"
