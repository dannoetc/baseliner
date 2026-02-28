from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

dpapi_stub = types.ModuleType("baseliner_agent.security.dpapi")
dpapi_stub.protect_bytes = lambda b, local_machine=None: b  # type: ignore[attr-defined]
dpapi_stub.unprotect_bytes = lambda b: b  # type: ignore[attr-defined]
sys.modules.setdefault("baseliner_agent.security.dpapi", dpapi_stub)

from baseliner_agent.winget import WingetResult, uninstall_package  # noqa: E402


def test_uninstall_override_retries_without_override_when_unsupported(monkeypatch) -> None:
    calls: list[list[str]] = []
    results = [
        WingetResult(
            exit_code=1,
            stdout="",
            stderr="Argument name was not recognized for the current command: '--override'",
        ),
        WingetResult(exit_code=0, stdout="ok", stderr=""),
    ]

    def fake_run(args: list[str], timeout_s: int = 900) -> WingetResult:
        calls.append(args)
        return results.pop(0)

    monkeypatch.setattr("baseliner_agent.winget._run", fake_run)
    monkeypatch.setattr(
        "baseliner_agent.winget._maybe_fix_msstore_geo_and_retry",
        lambda result, retry_args, timeout_s: result,
    )

    result = uninstall_package(
        "Dropbox.Dropbox",
        source="winget",
        override="/S",
        timeout_s=900,
    )

    assert len(calls) == 2
    assert "--override" in calls[0]
    assert "--override" not in calls[1]
    assert result.exit_code == 0
    assert "override unsupported" in result.stderr


def test_uninstall_override_uses_override_when_supported(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout_s: int = 900) -> WingetResult:
        calls.append(args)
        return WingetResult(exit_code=0, stdout="ok", stderr="")

    monkeypatch.setattr("baseliner_agent.winget._run", fake_run)
    monkeypatch.setattr(
        "baseliner_agent.winget._maybe_fix_msstore_geo_and_retry",
        lambda result, retry_args, timeout_s: result,
    )

    result = uninstall_package(
        "Dropbox.Dropbox",
        source="winget",
        override="/S",
        timeout_s=900,
    )

    assert len(calls) == 1
    assert "--override" in calls[0]
    assert result.exit_code == 0


def test_uninstall_without_override_does_not_add_flag(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout_s: int = 900) -> WingetResult:
        calls.append(args)
        return WingetResult(exit_code=0, stdout="ok", stderr="")

    monkeypatch.setattr("baseliner_agent.winget._run", fake_run)
    monkeypatch.setattr(
        "baseliner_agent.winget._maybe_fix_msstore_geo_and_retry",
        lambda result, retry_args, timeout_s: result,
    )

    result = uninstall_package("Dropbox.Dropbox", source="winget", override=None, timeout_s=900)

    assert len(calls) == 1
    assert "--override" not in calls[0]
    assert result.exit_code == 0
