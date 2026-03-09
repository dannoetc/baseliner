from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "packaging" / "Build-Agent.ps1"
INSTALL_SCRIPT = ROOT / "packaging" / "Install-BaselinerAgent.ps1"


def test_build_agent_bootstraps_venv_without_ensurepip_creation() -> None:
    text = BUILD_SCRIPT.read_text(encoding="utf-8")

    assert "--without-pip" in text
    assert '"--python"' in text
    assert "Bootstrapping build venv pip via host pip" in text


def test_install_script_stops_running_agent_before_copy() -> None:
    text = INSTALL_SCRIPT.read_text(encoding="utf-8")

    stop_call = 'Stop-InstalledAgentForUpgrade -ServiceName $svcName -ProcessNames @("baseliner-agent", "baseliner-tray")'
    copy_call = "Copy-AgentPayload -PayloadExe $payloadExe -InstallDir $installDir"

    assert stop_call in text
    assert copy_call in text
    assert text.index(stop_call) < text.index(copy_call)
