from __future__ import annotations

import hashlib

from baseliner_agent.winget import WingetResolutionDiagnostics
from baseliner_agent.winget_bootstrap import (
    WingetBootstrapConfig,
    execute_winget_bootstrap,
    plan_winget_bootstrap,
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_plan_winget_bootstrap_includes_commands():
    cfg = WingetBootstrapConfig(
        mode="admin_approve",
        url="https://example.com/DesktopAppInstaller.msixbundle",
        sha256="abc123",
        local_path=None,
        allow_insecure=False,
    )
    plan = plan_winget_bootstrap(cfg)
    assert plan.source_url == cfg.url
    assert plan.download_command is not None
    assert "Invoke-WebRequest" in plan.download_command
    assert plan.signature_required is True


def test_execute_winget_bootstrap_modes(monkeypatch, tmp_path):
    pkg = tmp_path / "DesktopAppInstaller.msixbundle"
    pkg.write_text("winget")
    sha = _sha256_text("winget")

    diag = WingetResolutionDiagnostics(
        resolved_path=None,
        attempts=[],
        final_error="missing",
        system_context=True,
        configured_path=None,
    )

    def _fake_resolve():
        return diag

    def _fake_run_powershell(command: str, *, timeout_s: int):
        if "Get-AuthenticodeSignature" in command:
            return 0, '{"Status":"Valid"}', ""
        return 0, "", ""

    monkeypatch.setattr(
        "baseliner_agent.winget_bootstrap.resolve_winget_with_diagnostics", _fake_resolve
    )
    monkeypatch.setattr("baseliner_agent.winget_bootstrap._run_powershell", _fake_run_powershell)

    cfg_never = WingetBootstrapConfig(
        mode="never",
        url=None,
        sha256=sha,
        local_path=str(pkg),
        allow_insecure=False,
    )
    res_never = execute_winget_bootstrap(cfg=cfg_never, allow_execute=True)
    assert res_never["attempted"] is False
    assert res_never["status"] == "skipped"

    cfg_admin = WingetBootstrapConfig(
        mode="admin_approve",
        url=None,
        sha256=sha,
        local_path=str(pkg),
        allow_insecure=False,
    )
    res_admin = execute_winget_bootstrap(cfg=cfg_admin, allow_execute=True)
    assert res_admin["attempted"] is False
    assert res_admin["status"] == "pending_approval"

    cfg_always = WingetBootstrapConfig(
        mode="always",
        url=None,
        sha256=sha,
        local_path=str(pkg),
        allow_insecure=False,
    )
    res_always = execute_winget_bootstrap(cfg=cfg_always, allow_execute=True)
    assert res_always["attempted"] is True
    assert res_always["success"] is True
