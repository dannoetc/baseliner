from __future__ import annotations

import ctypes
from types import SimpleNamespace


class _DummyWinDLL:
    def __getattr__(self, name: str):
        return None


def _dummy_windll(*_args, **_kwargs) -> _DummyWinDLL:
    return _DummyWinDLL()


ctypes.WinDLL = _dummy_windll  # type: ignore[misc,assignment,attr-defined]

from baseliner_agent.resources.script_powershell import PowerShellScriptHandler  # noqa: E402


class _Result(SimpleNamespace):
    engine: str = "stub"
    stdout: str = ""
    stderr: str = ""


def test_script_powershell_absent_compliance(monkeypatch) -> None:
    results = iter(
        [
            _Result(exit_code=0),
            _Result(exit_code=0),
            _Result(exit_code=1),
        ]
    )

    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps",
        lambda script, timeout_s: next(results),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps_file",
        lambda path, timeout_s: next(results),
    )

    handler = PowerShellScriptHandler()
    res = {
        "id": "abc",
        "detect": "detect-script",
        "remediate": "uninstall-script",
        "ensure": "absent",
    }

    result = handler.run(res, ordinal=1, mode="enforce")

    assert result.success is True
    assert result.item["compliant_before"] is False
    assert result.item["compliant_after"] is True
    assert result.item["status_detect"] == "fail"
    assert result.item["status_validate"] == "ok"


def test_script_powershell_missing_detect_uses_canonical_fields() -> None:
    handler = PowerShellScriptHandler()
    result = handler.run({"id": "abc", "name": "Test Script"}, ordinal=1, mode="enforce")

    assert result.success is False
    assert result.item["status"] == "skipped"
    assert result.item["name"] == "Test Script"
    assert "resource_name" not in result.item


def test_script_powershell_compliant_marks_steps_as_skipped(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps",
        lambda script, timeout_s: _Result(exit_code=0),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps_file",
        lambda path, timeout_s: _Result(exit_code=0),
    )

    handler = PowerShellScriptHandler()
    result = handler.run(
        {"id": "abc", "name": "Script", "detect": "exit 0"}, ordinal=1, mode="enforce"
    )

    assert result.success is True
    assert result.item["status_remediate"] == "skipped"
    assert result.item["status_validate"] == "skipped"
    assert result.item["name"] == "Script"
    assert "resource_name" not in result.item


def test_script_powershell_absent_uninstall_retries_then_succeeds(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=0),  # detect: present
            _Result(exit_code=1, stderr="busy"),  # rem attempt 1
            _Result(exit_code=0),  # rem attempt 2
            _Result(exit_code=1),  # validate: absent
        ]
    )
    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    monkeypatch.setattr("baseliner_agent.uninstall_hardening.time.sleep", lambda _s: None)
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps",
        lambda script, timeout_s: next(sequence),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps_file",
        lambda path, timeout_s: next(sequence),
    )

    handler = PowerShellScriptHandler()
    result = handler.run(
        {
            "id": "abc",
            "detect": "detect-script",
            "remediate": "uninstall-script",
            "ensure": "absent",
            "uninstall_retry_max_attempts": 2,
            "uninstall_retry_backoff_seconds": 1,
            "uninstall_retry_jitter_seconds": 0,
        },
        ordinal=2,
        mode="enforce",
    )

    assert result.success is True
    summary = result.item["evidence"]["uninstall_summary"]
    assert summary["attempts_total"] == 2
    assert summary["final_exit_code"] == 0


def test_script_powershell_absent_retry_exhausted(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=0),  # detect: present
            _Result(exit_code=1, stderr="busy"),  # rem attempt 1
            _Result(exit_code=1, stderr="busy"),  # rem attempt 2
        ]
    )
    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    monkeypatch.setattr("baseliner_agent.uninstall_hardening.time.sleep", lambda _s: None)
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps",
        lambda script, timeout_s: next(sequence),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.script_powershell.run_ps_file",
        lambda path, timeout_s: next(sequence),
    )

    handler = PowerShellScriptHandler()
    result = handler.run(
        {
            "id": "abc",
            "detect": "detect-script",
            "remediate": "uninstall-script",
            "ensure": "absent",
            "uninstall_retry_max_attempts": 2,
            "uninstall_retry_backoff_seconds": 1,
            "uninstall_retry_jitter_seconds": 0,
        },
        ordinal=3,
        mode="enforce",
    )

    assert result.success is False
    assert result.item["error"]["type"] == "uninstall_retry_exhausted"
