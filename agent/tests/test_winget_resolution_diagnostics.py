from __future__ import annotations

import subprocess
from pathlib import Path

from baseliner_agent import winget


class _DummyCompleted:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _dummy_run(*_args, **_kwargs):
    return _DummyCompleted()


def test_resolve_winget_diagnostics_configured_path_missing(monkeypatch, tmp_path):
    missing = tmp_path / "missing" / "winget.exe"
    winget.configure_winget(str(missing))
    monkeypatch.setattr(subprocess, "run", _dummy_run)
    monkeypatch.setattr(winget.shutil, "which", lambda *_args, **_kwargs: None)

    diag = winget.resolve_winget_with_diagnostics()

    assert diag.resolved_path is None
    attempt = next(a for a in diag.attempts if a.source == "configured_path")
    assert attempt.exists is False
    assert attempt.skipped_reason == "path_missing"
    winget.configure_winget(None)


def test_resolve_winget_diagnostics_system_alias(monkeypatch):
    winget.configure_winget(
        str(Path("C:/Users/Test/AppData/Local/Microsoft/WindowsApps/winget.exe"))
    )
    monkeypatch.setenv("USERNAME", "SYSTEM")
    monkeypatch.setenv("USERDOMAIN", "NT AUTHORITY")
    monkeypatch.setenv("USERPROFILE", str(Path("C:/Windows/System32/config/systemprofile")))
    monkeypatch.setattr(subprocess, "run", _dummy_run)
    monkeypatch.setattr(winget.shutil, "which", lambda *_args, **_kwargs: None)

    diag = winget.resolve_winget_with_diagnostics()

    attempt = next(a for a in diag.attempts if a.source == "configured_path")
    assert attempt.skipped_reason == "per-user WindowsApps alias is invalid under SYSTEM"
    winget.configure_winget(None)
