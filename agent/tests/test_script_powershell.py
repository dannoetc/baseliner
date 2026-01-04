from __future__ import annotations

import ctypes
from types import SimpleNamespace


class _DummyWinDLL:
    def __getattr__(self, name: str):
        return None


ctypes.WinDLL = lambda name, use_last_error=None: _DummyWinDLL()  # type: ignore[attr-defined]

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
