from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import state as state_module  # noqa: E402


class _ProcResult:
    def __init__(self, returncode: int, stdout: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout


def test_check_device_token_acl_reports_unexpected_principal(monkeypatch, tmp_path: Path) -> None:
    token_path = tmp_path / "device_token.dpapi"
    token_path.write_text("x", encoding="ascii")

    monkeypatch.setattr(state_module, "_is_windows", lambda: True)

    icacls_out = (
        f"{token_path} BUILTIN\\Administrators:(F)\n"
        " NT AUTHORITY\\SYSTEM:(F)\n"
        " BUILTIN\\Users:(RX)\n"
        "Successfully processed 1 files; Failed processing 0 files\n"
    )
    monkeypatch.setattr(
        state_module.subprocess,
        "run",
        lambda *args, **kwargs: _ProcResult(returncode=0, stdout=icacls_out),
    )

    acl = state_module.check_device_token_acl(tmp_path)
    assert acl["exists"] is True
    assert acl["ok"] is False
    assert "builtin\\users" in acl["unexpected"]


def test_check_device_token_acl_accepts_nt_authority_system(monkeypatch, tmp_path: Path) -> None:
    token_path = tmp_path / "device_token.dpapi"
    token_path.write_text("x", encoding="ascii")

    monkeypatch.setattr(state_module, "_is_windows", lambda: True)

    icacls_out = (
        f"{token_path} NT AUTHORITY\\SYSTEM:(F)\n"
        " BUILTIN\\Administrators:(F)\n"
        "Successfully processed 1 files; Failed processing 0 files\n"
    )
    monkeypatch.setattr(
        state_module.subprocess,
        "run",
        lambda *args, **kwargs: _ProcResult(returncode=0, stdout=icacls_out),
    )

    acl = state_module.check_device_token_acl(tmp_path)
    assert acl["exists"] is True
    assert acl["ok"] is True
    assert acl["unexpected"] == []


def test_ensure_queue_dir_applies_restrictive_acl(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[Path, bool]] = []

    def _capture(path: Path, *, is_dir: bool) -> bool:
        calls.append((path, is_dir))
        return True

    monkeypatch.setattr(state_module, "_apply_restrictive_acl", _capture)
    q = state_module.ensure_queue_dir(tmp_path)

    assert q == tmp_path / "queue"
    assert calls
    assert calls[-1] == (q, True)
