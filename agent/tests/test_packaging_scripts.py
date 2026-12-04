from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
BUILD_SCRIPT = ROOT / "packaging" / "Build-Agent.ps1"
INSTALL_SCRIPT = ROOT / "packaging" / "Install-BaselinerAgent.ps1"
UNINSTALL_SCRIPT = ROOT / "packaging" / "Uninstall-BaselinerAgent.ps1"
SMOKE_SCRIPT = ROOT / "scripts" / "smoke-agent-lifecycle.ps1"
UPDATE_SCRIPT = REPO_ROOT / "scripts" / "agent" / "Update-BaselinerAgent.ps1"
PREPARE_RELEASE_SCRIPT = REPO_ROOT / "scripts" / "agent" / "prepare-agent-release.sh"
UPDATE_SMOKE_SCRIPT = ROOT / "scripts" / "smoke-agent-update.ps1"
RUST_TRAY_MANIFEST = ROOT / "desktop" / "baseliner-tray" / "manifest.xml"


def test_build_agent_bootstraps_venv_without_ensurepip_creation() -> None:
    text = BUILD_SCRIPT.read_text(encoding="utf-8")

    assert "--without-pip" in text
    assert '"--python"' in text
    assert "Bootstrapping build venv pip via host pip" in text
    assert ".cargo\\bin\\cargo.exe" in text
    assert "cargo build" in text
    assert ".dotnet\\dotnet.exe" in text
    assert "dotnet publish" in text
    assert "Copy-TrayAssets" in text
    assert 'Update-BaselinerAgent.ps1") -Destination' in text
    assert 'Repair-BaselinerAgent.ps1") -Destination' in text


def test_install_script_stops_running_agent_before_copy() -> None:
    text = INSTALL_SCRIPT.read_text(encoding="utf-8")

    stop_call = 'Stop-InstalledAgentForUpgrade -ServiceName $svcName -ProcessNames @("baseliner-agent", "baseliner-tray")'
    copy_call = "Copy-AgentPayload -PayloadExe $payloadExe -InstallDir $installDir"

    assert stop_call in text
    assert copy_call in text
    assert text.index(stop_call) < text.index(copy_call)


def test_install_and_uninstall_scripts_write_transcripts() -> None:
    install_text = INSTALL_SCRIPT.read_text(encoding="utf-8")
    uninstall_text = UNINSTALL_SCRIPT.read_text(encoding="utf-8")

    assert "Start-InstallerTranscriptIfPossible" in install_text
    assert "installer-" in install_text
    assert "Transcript:" in install_text

    assert "Start-UninstallTranscriptIfPossible" in uninstall_text
    assert "uninstall-" in uninstall_text
    assert "transcript:" in uninstall_text


def test_smoke_script_checks_broker_and_support_bundle() -> None:
    text = SMOKE_SCRIPT.read_text(encoding="utf-8")

    assert "CreateSupportBundle" in text
    assert "GetSnapshot" in text
    assert 'Get-Service -Name "BaselinerAgent"' in text
    assert "Agent lifecycle smoke passed" in text


def test_update_script_supports_local_payload_hashes_and_transcript() -> None:
    text = UPDATE_SCRIPT.read_text(encoding="utf-8")

    assert "LocalPayloadDir" in text
    assert "baseliner-agent-bundle.zip" in text
    assert "Try-Expand-RemoteBundlePayload" in text
    assert "Expand-Archive" in text
    assert "Get-PowerShellHostPath" in text
    assert "Invoke-InstallerScript" in text
    assert "manifest.sha256" in text
    assert "Assert-ManifestHashes" in text
    assert '$_ -notin @("manifest.txt", "manifest.sha256")' in text
    assert "Update transcript" in text
    assert "BulkTokenId" in text
    assert "device_token.dpapi" in text
    assert "[switch]$SkipEnroll" in text
    assert "-SkipEnroll and -ReEnroll cannot be used together." in text
    assert "bootstrap enrollment mode" in text
    assert "Scheduling deferred service update to avoid self-update file locking." in text
    assert "Start-DeferredServiceUpdateTask" in text
    assert "schtasks.exe" in text
    assert "deferred-update-" in text
    assert 'Join-Path $programData "Baseliner\\updates"' in text
    assert 'Join-Path $WorkDir "Continue-BaselinerAgentUpdate.ps1"' in text
    assert (
        "$installerArgsJsonLiteral = Quote-PowerShellSingleQuoted -Value $installerArgsJson" in text
    )
    assert "`$installerArgsJson = $installerArgsJsonLiteral" in text
    assert "foreach (`$value in @((`$installerArgsJson | ConvertFrom-Json)))" in text


def test_prepare_release_script_generates_hash_manifest() -> None:
    text = PREPARE_RELEASE_SCRIPT.read_text(encoding="utf-8")

    assert 'hash_manifest_path="${payload_dir}/manifest.sha256"' in text
    assert '! -name "manifest.sha256"' in text
    assert 'sha256sum "${rel}"' in text
    assert (
        'create_bundle_zip "${versioned_dir}" "${versioned_dir}/baseliner-agent-bundle.zip"' in text
    )
    assert (
        'create_bundle_zip "${latest_stage_dir}" "${latest_stage_dir}/baseliner-agent-bundle.zip"'
        in text
    )
    assert 'latest_bundle_url="${latest_payload_base_url}/baseliner-agent-bundle.zip"' in text
    assert 'cp -f "${repair_path}" "${versioned_dir}/Repair-BaselinerAgent.ps1"' in text
    assert 'cp -f "${repair_path}" "${latest_stage_dir}/Repair-BaselinerAgent.ps1"' in text


def test_update_smoke_script_exercises_updater() -> None:
    text = UPDATE_SMOKE_SCRIPT.read_text(encoding="utf-8")

    assert "Update-BaselinerAgent.ps1" in text
    assert "LocalPayloadDir" in text
    assert "Agent update smoke passed" in text


def test_rust_tray_manifest_is_well_formed_xml() -> None:
    text = RUST_TRAY_MANIFEST.read_text(encoding="utf-8")
    root = ET.fromstring(text)

    assert root.tag.endswith("assembly")
