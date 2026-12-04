from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from baseliner_agent.device_commands import (
    _execute_update_action,
    _update_install_script,
    _update_scan_script,
    flush_pending_command_completions,
    process_device_commands_once,
)
from baseliner_agent.http_client import ApiResponse
from baseliner_agent.powershell import PowerShellResult
from baseliner_agent.state import AgentState
from baseliner_agent.winget import parse_upgrade_output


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
        if (method, path) not in self.responses and path.endswith("/progress"):
            return ApiResponse(data={"ok": True}, status=200, headers={}, request_id=None)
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


def test_update_scripts_quote_json_arrays_for_powershell():
    scan_script = _update_scan_script(
        winget_path="C:\\Windows\\System32\\winget.exe",
        sources=["winget", "windows_update"],
        windows_classes=["security", "quality"],
    )
    install_script = _update_install_script(
        winget_path="C:\\Windows\\System32\\winget.exe",
        sources=["winget", "windows_update"],
        windows_classes=["security", "quality"],
        reboot_policy="defer",
    )

    assert '$sources = \'["winget", "windows_update"]\' | ConvertFrom-Json' in scan_script
    assert '$windowsClasses = \'["security", "quality"]\' | ConvertFrom-Json' in scan_script
    assert '$sources = \'["winget", "windows_update"]\' | ConvertFrom-Json' in install_script
    assert '$windowsClasses = \'["security", "quality"]\' | ConvertFrom-Json' in install_script
    assert "--output json" not in scan_script
    assert "--output json" not in install_script
    assert "Get-BaselinerWingetUpgradeItems" in scan_script
    assert "Get-BaselinerWingetUpgradeItems" in install_script


def test_parse_upgrade_output_handles_fixed_width_rows():
    output = "\n".join(
        [
            "Name                                                   Id                            Version       Available     Source",
            "-----------------------------------------------------------------------------------------------------------------------",
            "7-Zip 25.01 (x64)                                      7zip.7zip                     25.01         26.00         winget",
            "Webex                                                  Cisco.Webex                   45.12.0.33709 46.2.1.34187  winget",
            "Wireshark 4.6.2 x64                                    WiresharkFoundation.Wireshark 4.6.2         4.6.3         winget",
            "Microsoft Visual C++ 2013 Redistributable (x86) - 12... Microsoft.VCRedist.2013.x86   12.0.40660.0  12.0.40664.0  winget",
            "4 upgrades available.",
        ]
    )
    offers = parse_upgrade_output(output)
    assert [item["update_key"] for item in offers] == [
        "7zip.7zip",
        "Cisco.Webex",
        "WiresharkFoundation.Wireshark",
        "Microsoft.VCRedist.2013.x86",
    ]
    assert offers[1]["current_version"] == "45.12.0.33709"
    assert offers[1]["available_version"] == "46.2.1.34187"
    assert offers[2]["title"] == "Wireshark 4.6.2 x64"
    assert len(offers) == 4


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

    state = AgentState.load(tmp_path)
    assert state.force_full_sweep_pending is True

    # Ensure completion posted with succeeded
    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"
    assert "output" in body
    assert json.loads(body["output"])["message"] == "trigger_run queued"


def test_process_device_commands_force_full_sweep_sets_pending_and_runs(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "11111111-1111-1111-1111-111111111112"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "force_full_sweep", "payload": {"source": "test"}},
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

    called: list[tuple[str, str, bool]] = []

    import baseliner_agent.agent as agent_module

    monkeypatch.setattr(
        agent_module,
        "run_once",
        lambda *, server, state_dir, force=False, **kwargs: called.append(
            (server, state_dir, force)
        ),
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True
    assert called == [("http://example", str(tmp_path), True)]

    state = AgentState.load(tmp_path)
    assert state.force_full_sweep_pending is True
    assert state.drift_suspected is True
    assert "force_full_sweep_requested" in state.drift_reasons


def test_process_device_commands_force_full_sweep_queues_when_trigger_fn_provided(
    monkeypatch, tmp_path
):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "11111111-1111-1111-1111-111111111113"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "force_full_sweep", "payload": {"source": "test"}},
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
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
        trigger_run_fn=_trigger,
    )
    assert processed is True
    assert called["n"] == 1

    state = AgentState.load(tmp_path)
    assert state.force_full_sweep_pending is True
    assert state.drift_suspected is True
    assert "force_full_sweep_requested" in state.drift_reasons

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"
    assert json.loads(body["output"])["message"] == "force_full_sweep queued"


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


def test_process_device_commands_queues_completion_when_post_fails(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "trigger_run", "payload": {}},
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
        },
        calls=[],
    )

    processed = process_device_commands_once(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
        trigger_run_fn=lambda *_: None,
    )
    assert processed is True

    queued = list((tmp_path / "queue" / "command-completions").glob("*.json"))
    assert len(queued) == 1
    payload = json.loads(queued[0].read_text(encoding="utf-8"))
    assert payload["command_id"] == cmd_id
    assert payload["body"]["status"] == "succeeded"


def test_flush_pending_command_completions_replays_and_deletes(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")
    cmd_id = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    queue_dir = tmp_path / "queue" / "command-completions"
    queue_dir.mkdir(parents=True, exist_ok=True)
    queued = queue_dir / "queued.json"
    queued.write_text(
        json.dumps(
            {
                "queued_at": "2026-03-05T00:00:00Z",
                "command_id": cmd_id,
                "correlation_id": "cmd-replay-test",
                "reason": "test",
                "body": {"status": "failed", "started_at": "2026-03-05T00:00:00Z"},
            }
        ),
        encoding="utf-8",
    )

    client = _FakeClient(
        responses={
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "failed"},
                status=200,
                headers={},
                request_id=None,
            )
        },
        calls=[],
    )

    stats = flush_pending_command_completions(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
    )
    assert stats["attempted"] == 1
    assert stats["flushed"] == 1
    assert not queued.exists()


def test_process_device_commands_run_library_script_success(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "33333333-3333-3333-3333-333333333333"
    script_id = "script-123"
    script_body = "Write-Output 'ok'"
    script_sha = hashlib.sha256(script_body.encode("utf-8")).hexdigest()
    captured_timeout = {"value": None}
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={
                    "id": cmd_id,
                    "type": "run_library_script",
                    "payload": {
                        "script_id": script_id,
                        "script_sha256": script_sha,
                        "script_version_id": "ver-1",
                        "timeout_seconds": 99999,
                        "params": {"foo": "bar"},
                    },
                },
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("GET", f"/api/v1/device/script-library/{script_id}/body"): ApiResponse(
                data={"body": script_body, "sha256": script_sha},
                status=200,
                headers={},
                request_id=None,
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

    class _Res:
        def __init__(self):
            self.exit_code = 0
            self.stdout = "ok"
            self.stderr = ""
            self.engine = "pwsh"

    def _run_ps_file(path, *, timeout_s=300, args=None):
        assert args is None
        wrapper = Path(path).read_text(encoding="utf-8")
        assert "$BaselinerParamsJson = @'" in wrapper
        assert '"foo": "bar"' in wrapper
        assert "& '" in wrapper and "script.ps1" in wrapper
        captured_timeout["value"] = timeout_s
        return _Res()

    monkeypatch.setattr("baseliner_agent.device_commands.run_ps_file", _run_ps_file)

    processed = process_device_commands_once(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
        allow_run_library_script_commands=True,
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"
    out = json.loads(body["output"])
    assert out["script_id"] == script_id
    assert out["script_sha256"] == script_sha
    assert out["script_version_id"] == "ver-1"
    assert out["timeout_seconds"] == 1800
    assert out["exit_code"] == 0
    assert captured_timeout["value"] == 1800


def test_process_device_commands_run_library_script_supports_cmdletbinding(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "33333333-3333-3333-3333-333333333334"
    script_id = "script-124"
    script_body = "[CmdletBinding()]\nparam()\nWrite-Output 'ok'"
    script_sha = hashlib.sha256(script_body.encode("utf-8")).hexdigest()

    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={
                    "id": cmd_id,
                    "type": "run_library_script",
                    "payload": {
                        "script_id": script_id,
                        "script_sha256": script_sha,
                        "script_version_id": "ver-2",
                    },
                },
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("GET", f"/api/v1/device/script-library/{script_id}/body"): ApiResponse(
                data={"body": script_body, "sha256": script_sha},
                status=200,
                headers={},
                request_id=None,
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

    class _Res:
        def __init__(self):
            self.exit_code = 0
            self.stdout = "ok"
            self.stderr = ""
            self.engine = "pwsh"

    def _run_ps_file(path, *, timeout_s=300, args=None):
        del timeout_s, args
        wrapper = Path(path).read_text(encoding="utf-8")
        script_path = wrapper.split("& '", 1)[1].split("'\n", 1)[0]
        script = Path(script_path).read_text(encoding="utf-8")
        assert script.startswith("[CmdletBinding()]")
        return _Res()

    monkeypatch.setattr("baseliner_agent.device_commands.run_ps_file", _run_ps_file)

    processed = process_device_commands_once(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
        allow_run_library_script_commands=True,
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"


def test_process_device_commands_run_library_script_not_found(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "44444444-4444-4444-4444-444444444444"
    script_id = "missing"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={
                    "id": cmd_id,
                    "type": "run_library_script",
                    "payload": {
                        "script_id": script_id,
                        "script_sha256": "0" * 64,
                        "script_version_id": "ver-missing",
                    },
                },
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("GET", f"/api/v1/device/script-library/{script_id}/body"): ApiResponse(
                data=None, status=404, headers={}, request_id=None
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "failed"}, status=200, headers={}, request_id=None
            ),
        },
        calls=[],
    )

    processed = process_device_commands_once(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
        allow_run_library_script_commands=True,
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "failed"
    assert "not found" in body.get("error", "")


def test_process_device_commands_run_library_script_disabled_by_default(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "44444444-4444-4444-4444-444444444440"
    script_id = "script-1"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={
                    "id": cmd_id,
                    "type": "run_library_script",
                    "payload": {
                        "script_id": script_id,
                        "script_sha256": "0" * 64,
                        "script_version_id": "ver-1",
                    },
                },
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "failed"}, status=200, headers={}, request_id=None
            ),
        },
        calls=[],
    )

    processed = process_device_commands_once(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "failed"
    assert "disabled" in body.get("error", "")
    assert not any("/device/script-library/" in c[1] for c in client.calls)


def test_process_device_commands_run_library_script_hash_mismatch(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.1.0-dev"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "44444444-4444-4444-4444-444444444441"
    script_id = "script-1"
    script_body = "Write-Output 'hello'"
    server_sha = hashlib.sha256(script_body.encode("utf-8")).hexdigest()
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={
                    "id": cmd_id,
                    "type": "run_library_script",
                    "payload": {
                        "script_id": script_id,
                        "script_sha256": "f" * 64,
                        "script_version_id": "ver-1",
                    },
                },
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("GET", f"/api/v1/device/script-library/{script_id}/body"): ApiResponse(
                data={"body": script_body, "sha256": server_sha},
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "failed"}, status=200, headers={}, request_id=None
            ),
        },
        calls=[],
    )

    processed = process_device_commands_once(
        server="http://example",
        state_dir=str(tmp_path),
        client=client,
        allow_run_library_script_commands=True,
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "failed"
    assert "sha256 mismatch" in body.get("error", "")


def test_process_device_commands_one_off_preflight_summary(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps(
            {
                "device_id": "d1",
                "device_key": "k1",
                "agent_version": "0.3.0",
                "last_run_at": "2020-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "55555555-5555-5555-5555-555555555555"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "one_off", "payload": {"op": "preflight_summary"}},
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

    # Mock winget resolution
    from baseliner_agent.winget import WingetResolutionAttempt, WingetResolutionDiagnostics

    fake_diag = WingetResolutionDiagnostics(
        resolved_path="C:\\winget.exe",
        final_error=None,
        system_context=False,
        configured_path=None,
        verbose=False,
        attempts=[
            WingetResolutionAttempt(
                candidate_path="C:\\winget.exe",
                source="test",
                exists=True,
                exec_test_ran=True,
                exec_test_exit_code=0,
            )
        ],
        scan_details=None,
    )

    monkeypatch.setattr(
        "baseliner_agent.device_commands.resolve_winget_with_diagnostics", lambda: fake_diag
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands.needs_winget_bootstrap", lambda diag: (False, diag)
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands.get_installed_software",
        lambda max_items: {
            "method": "registry",
            "total_found": 10,
            "returned": 10,
            "truncated": False,
            "items": [{"name": "TestApp", "version": "1.0"}],
        },
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands.get_network_info",
        lambda max_items: {
            "adapters": [{"name": "Ethernet", "status": "Up"}],
            "ip_addresses": [{"interface_alias": "Ethernet", "ip_address": "192.168.1.1"}],
            "dns_servers": [],
            "errors": [],
        },
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._collect_windows_update_status",
        lambda **kwargs: {
            "scan_exit_code": 0,
            "available_count": 2,
            "reboot_pending": False,
            "scan_result": {"counts": {"available": 2}},
        },
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"

    # Verify output is valid JSON
    out = json.loads(body["output"])
    assert "collected_at" in out
    assert "diagnostics" in out
    assert out["diagnostics"]["device_id"] == "d1"

    assert "winget" in out
    assert out["winget"]["available"] is True
    assert out["winget"]["needs_bootstrap"] is False

    assert "installed_software" in out
    assert out["installed_software"]["method"] == "registry"

    assert "network" in out
    assert len(out["network"]["adapters"]) > 0
    assert out["windows_update"]["available_count"] == 2


def test_process_device_commands_preflight_summary_truncation(monkeypatch, tmp_path):
    """Test that huge preflight_summary output is truncated but remains valid JSON"""
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.3.0"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "66666666-6666-6666-6666-666666666666"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "one_off", "payload": {"op": "preflight_summary"}},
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

    from baseliner_agent.winget import WingetResolutionAttempt, WingetResolutionDiagnostics

    fake_diag = WingetResolutionDiagnostics(
        resolved_path="C:\\winget.exe",
        final_error=None,
        system_context=False,
        configured_path=None,
        verbose=False,
        attempts=[
            WingetResolutionAttempt(candidate_path="C:\\winget.exe", source="test", exists=True)
        ],
        scan_details=None,
    )

    # Create huge software list (2000 items)
    huge_software = {
        "method": "registry",
        "total_found": 2000,
        "returned": 2000,
        "truncated": False,
        "items": [
            {"name": f"App{i}", "version": "1.0.0", "publisher": f"Pub{i}"} for i in range(2000)
        ],
    }

    monkeypatch.setattr(
        "baseliner_agent.device_commands.resolve_winget_with_diagnostics", lambda: fake_diag
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands.needs_winget_bootstrap", lambda diag: (False, diag)
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands.get_installed_software", lambda max_items: huge_software
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._collect_windows_update_status",
        lambda **kwargs: {
            "scan_exit_code": 0,
            "available_count": 0,
            "reboot_pending": False,
            "scan_result": {},
        },
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands.get_network_info",
        lambda max_items: {"adapters": [], "ip_addresses": [], "dns_servers": [], "errors": []},
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"

    # Verify output is valid JSON and under limit
    output_text = body["output"]
    assert len(output_text.encode("utf-8")) <= 64 * 1024

    out = json.loads(output_text)
    # Should have truncated installed_software
    if "installed_software" in out:
        assert out["installed_software"]["truncated"] is True
        assert out["installed_software"]["returned"] < 2000


def test_process_device_commands_one_off_update_scan(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.3.0"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "77777777-7777-7777-7777-777777777777"
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={
                    "id": cmd_id,
                    "type": "one_off",
                    "payload": {"op": "update_scan", "source": "updates"},
                },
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

    monkeypatch.setattr(
        "baseliner_agent.device_commands._execute_update_action",
        lambda payload, install, progress=None: (
            progress("prepare", "info", "Resolving update sources and policy.", None)
            if progress
            else None,
            progress("execute", "info", "Scanning winget upgrades.", None) if progress else None,
            progress("collect", "info", "Winget scan complete: 1 offer(s) found.", None)
            if progress
            else None,
            progress("collect", "info", "Update scan summarized: 1 available update(s).", None)
            if progress
            else None,
            {
                "counts": {"available": 1, "installed": 0, "failed": 0, "remaining": 1},
                "offers_by_source": {
                    "winget": [
                        {
                            "update_key": "Vendor.App",
                            "title": "Vendor App",
                            "classification": "software",
                            "kb_ids": [],
                            "current_version": "1.0",
                            "available_version": "1.1",
                            "reboot_required": False,
                            "status": "available",
                        }
                    ],
                    "windows_update": [],
                },
            },
        )[-1],
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"
    out = json.loads(body["output"])
    assert out["counts"]["available"] == 1
    assert out["offers_by_source"]["winget"][0]["update_key"] == "Vendor.App"

    progress_calls = [
        payload
        for method, path, payload in client.calls
        if method == "POST" and path.endswith("/progress")
    ]
    assert [item["phase"] for item in progress_calls] == [
        "prepare",
        "prepare",
        "execute",
        "collect",
        "collect",
        "upload",
    ]
    assert progress_calls[1]["message"] == "Resolving update sources and policy."
    assert progress_calls[2]["message"] == "Scanning winget upgrades."
    assert progress_calls[3]["message"] == "Winget scan complete: 1 offer(s) found."
    assert progress_calls[4]["message"] == "Update scan summarized: 1 available update(s)."


def test_execute_update_action_install_reports_source_progress(monkeypatch):
    progress_calls: list[tuple[str, str, dict[str, Any] | None]] = []

    monkeypatch.setattr(
        "baseliner_agent.device_commands.resolve_winget_with_diagnostics",
        lambda: SimpleNamespace(resolved_path=r"C:\Windows\System32\winget.exe"),
    )

    def _fake_run_ps(script: str, timeout_s: int = 300) -> PowerShellResult:
        assert timeout_s == 1800
        if "'[\"winget\"]' | ConvertFrom-Json" in script:
            return PowerShellResult(
                exit_code=0,
                stdout=json.dumps(
                    {
                        "counts": {"available": 2, "installed": 1, "failed": 0, "remaining": 2},
                        "reboot_required": False,
                        "reboot_policy": "defer",
                        "offers_by_source": {
                            "winget": [
                                {"update_key": "Vendor.App1"},
                                {"update_key": "Vendor.App2"},
                            ]
                        },
                    }
                ),
                stderr="",
                engine="powershell",
            )
        if "'[\"windows_update\"]' | ConvertFrom-Json" in script:
            return PowerShellResult(
                exit_code=0,
                stdout=json.dumps(
                    {
                        "counts": {"available": 1, "installed": 3, "failed": 0, "remaining": 1},
                        "reboot_required": True,
                        "reboot_policy": "defer",
                        "offers_by_source": {
                            "windows_update": [
                                {"update_key": "KB5030219"},
                            ]
                        },
                    }
                ),
                stderr="",
                engine="powershell",
            )
        raise AssertionError(f"unexpected script: {script}")

    monkeypatch.setattr("baseliner_agent.device_commands.run_ps", _fake_run_ps)

    result = _execute_update_action(
        {
            "sources": ["winget", "windows_update"],
            "windows_classifications": ["security", "quality"],
            "reboot_policy": "defer",
        },
        install=True,
        progress=lambda phase, level, message, data=None: progress_calls.append(
            (phase, message, data)
        ),
    )

    assert result["counts"] == {"available": 3, "installed": 4, "failed": 0, "remaining": 3}
    assert result["reboot_required"] is True
    assert result["reboot_deferred"] is True
    assert result["offers_by_source"]["winget"][0]["update_key"] == "Vendor.App1"
    assert result["offers_by_source"]["windows_update"][0]["update_key"] == "KB5030219"
    assert [item[1] for item in progress_calls] == [
        "Resolving update sources and policy.",
        "Installing updates from Winget.",
        "Winget install phase complete: 1 installed, 0 failed, 2 remaining.",
        "Installing updates from Windows Update.",
        "Windows Update install phase complete: 3 installed, 0 failed, 1 remaining.",
        "Install results collected: 4 installed, 0 failed, 3 remaining.",
    ]


def test_execute_update_action_install_timeout_includes_source_and_output_tails(monkeypatch):
    monkeypatch.setattr(
        "baseliner_agent.device_commands.resolve_winget_with_diagnostics",
        lambda: SimpleNamespace(resolved_path=r"C:\Windows\System32\winget.exe"),
    )

    def _fake_run_ps(script: str, timeout_s: int = 300) -> PowerShellResult:
        assert "'[\"winget\"]' | ConvertFrom-Json" in script
        assert timeout_s == 1800
        return PowerShellResult(
            exit_code=124,
            stdout="winget stdout line 1\n|\n/\nwinget stdout line 2",
            stderr=(
                ("x" * 700) + "\n|\n/\n-\n\\\ntimeout after 1800s; killed process tree pid=13536"
            ),
            engine="powershell",
        )

    monkeypatch.setattr("baseliner_agent.device_commands.run_ps", _fake_run_ps)

    with pytest.raises(RuntimeError) as excinfo:
        _execute_update_action(
            {
                "sources": ["winget", "windows_update"],
                "windows_classifications": ["security", "quality"],
                "reboot_policy": "defer",
            },
            install=True,
        )

    msg = str(excinfo.value)
    assert "update_install source=winget exit_code=124" in msg
    assert "timeout after 1800s; killed process tree pid=13536" in msg
    assert "stderr_tail=" in msg
    assert "stdout_tail=winget stdout line 1" in msg
    assert "\n|\n" not in msg
    assert "\n/\n" not in msg
    assert "\n-\n" not in msg


def test_process_device_commands_agent_update_success(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.3.0"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "77777777-7777-7777-7777-777777777777"
    payload = {
        "version": "1.2.3",
        "download_url": "https://example.com/agent-1.2.3.ps1",
        "sha256": "a" * 64,
        "installer_kind": "powershell_installer",
        "install_args": ["-Quiet"],
        "timeout_seconds": 1800,
    }
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "agent_update", "payload": payload},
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

    monkeypatch.setattr(
        "baseliner_agent.device_commands._download_file",
        lambda url, dest, timeout_s: 1024,
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._sha256_file",
        lambda path: "a" * 64,
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._run_agent_update_installer",
        lambda **kwargs: {
            "exit_code": 0,
            "stdout": "ok",
            "stderr": "",
            "engine": "pwsh",
            "reboot_required": False,
            "succeeded": True,
        },
    )
    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "succeeded"
    out = json.loads(body["output"])
    assert out["version"] == "1.2.3"
    assert out["exit_code"] == 0
    assert out["install_args"] == ["-Quiet"]
    assert out["update_transcript_path"] is None
    assert out["installer_transcript_path"] is None
    assert out["stdout"] == "ok"
    assert out["stdout_truncated"] is False


def test_process_device_commands_agent_update_hash_mismatch(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.3.0"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "88888888-8888-8888-8888-888888888888"
    payload = {
        "version": "1.2.3",
        "download_url": "https://example.com/agent-1.2.3.ps1",
        "sha256": "a" * 64,
        "installer_kind": "powershell_installer",
    }
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "agent_update", "payload": payload},
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "failed"},
                status=200,
                headers={},
                request_id=None,
            ),
        },
        calls=[],
    )

    monkeypatch.setattr(
        "baseliner_agent.device_commands._download_file",
        lambda url, dest, timeout_s: 1024,
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._sha256_file",
        lambda path: "b" * 64,
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "failed"
    assert "sha256 mismatch" in body.get("error", "")


def test_process_device_commands_agent_update_preserves_failure_tail(monkeypatch, tmp_path):
    (tmp_path / "state.json").write_text(
        json.dumps({"device_id": "d1", "device_key": "k1", "agent_version": "0.3.0"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(AgentState, "load_device_token", lambda self, sd: "tok")

    cmd_id = "99999999-9999-9999-9999-999999999999"
    payload = {
        "version": "1.2.3",
        "download_url": "https://example.com/agent-1.2.3.ps1",
        "sha256": "a" * 64,
        "installer_kind": "powershell_installer",
        "install_args": ["-ServerUrl", "https://example.com", "-SkipEnroll"],
        "timeout_seconds": 1800,
    }
    client = _FakeClient(
        responses={
            ("GET", "/api/v1/device/commands/next"): ApiResponse(
                data={"id": cmd_id, "type": "agent_update", "payload": payload},
                status=200,
                headers={},
                request_id=None,
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/lease"): ApiResponse(
                data={"id": cmd_id, "status": "leased"}, status=200, headers={}, request_id=None
            ),
            ("POST", f"/api/v1/device/commands/{cmd_id}/complete"): ApiResponse(
                data={"id": cmd_id, "status": "failed"},
                status=200,
                headers={},
                request_id=None,
            ),
        },
        calls=[],
    )

    huge_stderr = "\n".join(
        [
            "[INFO] Update transcript: C:\\ProgramData\\Baseliner\\logs\\update-20260402-134153.log",
            *[f"[INFO] Downloading component-{idx:04d}.bin" for idx in range(600)],
            "[FAIL] EnrollToken or BulkTokenId/BulkSecret is required for initial enrollment (or ReEnroll).",
        ]
    )

    monkeypatch.setattr(
        "baseliner_agent.device_commands._download_file",
        lambda url, dest, timeout_s: 1024,
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._sha256_file",
        lambda path: "a" * 64,
    )
    monkeypatch.setattr(
        "baseliner_agent.device_commands._run_agent_update_installer",
        lambda **kwargs: {
            "exit_code": 1,
            "stdout": "",
            "stderr": huge_stderr,
            "engine": "pwsh",
            "reboot_required": False,
            "succeeded": False,
        },
    )

    processed = process_device_commands_once(
        server="http://example", state_dir=str(tmp_path), client=client
    )
    assert processed is True

    complete_call = [c for c in client.calls if c[1].endswith("/complete")][0]
    body = complete_call[2]
    assert body["status"] == "failed"
    assert len(body["output"].encode("utf-8")) < 64 * 1024

    out = json.loads(body["output"])
    assert out["stderr_truncated"] is True
    assert (
        out["update_transcript_path"]
        == "C:\\ProgramData\\Baseliner\\logs\\update-20260402-134153.log"
    )
    assert "component-0000.bin" in out["stderr"]
    assert "BulkTokenId/BulkSecret is required for initial enrollment" in out["stderr"]
    assert "BulkTokenId/BulkSecret is required for initial enrollment" in out["stderr_tail"]
