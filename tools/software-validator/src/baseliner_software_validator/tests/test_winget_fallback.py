from __future__ import annotations

from pathlib import Path

from baseliner_software_validator.models import CommandResult
from baseliner_software_validator.winget import (
    _build_registry_uninstall_command,
    _extract_path_candidate,
    _match_display_name,
    _tokenize_hint,
    collect_local_install_evidence,
)


def test_tokenize_hint_filters_noise_tokens() -> None:
    tokens = _tokenize_hint("Adobe.Acrobat.Reader.64-bit")
    assert "adobe" in tokens
    assert "acrobat" in tokens
    assert "reader" in tokens
    assert "bit" not in tokens


def test_display_match_requires_multiple_tokens() -> None:
    tokens = ["adobe", "acrobat", "reader"]
    assert _match_display_name("Adobe Acrobat (64-bit)", tokens) is True
    assert _match_display_name("Adobe Photoshop", tokens) is False


def test_build_registry_uninstall_command_msi_guid() -> None:
    cmd = _build_registry_uninstall_command(
        {
            "display_name": "Adobe Acrobat (64-bit)",
            "quiet_uninstall_string": "",
            "uninstall_string": "MsiExec.exe /I{11111111-2222-3333-4444-555555555555}",
        }
    )
    assert cmd == [
        "msiexec.exe",
        "/x",
        "{11111111-2222-3333-4444-555555555555}",
        "/qn",
        "REBOOT=ReallySuppress",
    ]


def test_extract_path_candidate_handles_unquoted_spaces_and_icon_suffix() -> None:
    value = r"C:\Program Files\Mozilla Firefox\firefox.exe,0"
    assert _extract_path_candidate(value) == r"C:\Program Files\Mozilla Firefox\firefox.exe"


def test_collect_local_install_evidence_with_real_footprint(monkeypatch, tmp_path: Path) -> None:
    install_dir = tmp_path / "Firefox"
    install_dir.mkdir(parents=True, exist_ok=True)
    helper = install_dir / "helper.exe"
    helper.write_text("x", encoding="utf-8")

    def fake_entries() -> list[dict[str, str]]:
        return [
            {
                "display_name": "Mozilla Firefox (x64 en-US)",
                "uninstall_string": f'"{helper}" /S',
                "quiet_uninstall_string": "",
                "install_location": str(install_dir),
                "display_version": "148.0",
                "publisher": "Mozilla",
                "display_icon": str(helper),
            }
        ]

    detect_out = CommandResult(
        command=["winget", "list", "--id", "Mozilla.Firefox"],
        exit_code=0,
        duration_ms=10,
        stdout=(
            "Name                        Id              Version\n"
            "Mozilla Firefox (x64 en-US) Mozilla.Firefox 148.0"
        ),
        stderr="",
    )

    monkeypatch.setattr("baseliner_software_validator.winget._iter_uninstall_entries", fake_entries)
    evidence = collect_local_install_evidence(
        package_id="Mozilla.Firefox",
        source="winget",
        detect_result=detect_out,
    )
    assert evidence["detected"] is True
    assert evidence["stale_registration_detected"] is False
    footprint = evidence["local_install_footprint"]
    assert footprint["matched_count"] == 1
    assert footprint["matches"][0]["install_location_has_exe"] is True


def test_collect_local_install_evidence_detects_orphaned_registration(monkeypatch) -> None:
    def fake_entries() -> list[dict[str, str]]:
        return [
            {
                "display_name": "Mozilla Firefox (x64 en-US)",
                "uninstall_string": '"C:\\Nope\\helper.exe" /S',
                "quiet_uninstall_string": "",
                "install_location": "C:\\Nope",
                "display_version": "148.0",
                "publisher": "Mozilla",
                "display_icon": "C:\\Nope\\firefox.exe",
            }
        ]

    detect_out = CommandResult(
        command=["winget", "list", "--id", "Mozilla.Firefox"],
        exit_code=0,
        duration_ms=10,
        stdout=(
            "Name                        Id              Version\n"
            "Mozilla Firefox (x64 en-US) Mozilla.Firefox 148.0"
        ),
        stderr="",
    )

    monkeypatch.setattr("baseliner_software_validator.winget._iter_uninstall_entries", fake_entries)
    evidence = collect_local_install_evidence(
        package_id="Mozilla.Firefox",
        source="winget",
        detect_result=detect_out,
    )
    assert evidence["detected"] is True
    assert evidence["local_install_footprint"]["status"] == "warn"
    assert evidence["stale_registration_detected"] is True


def test_collect_local_install_evidence_ignores_command_token_probe(monkeypatch) -> None:
    def fake_entries() -> list[dict[str, str]]:
        return [
            {
                "display_name": "Cloudflare WARP",
                "uninstall_string": "MsiExec.exe /I{11111111-2222-3333-4444-555555555555}",
                "quiet_uninstall_string": "",
                "install_location": "",
                "display_version": "26.1.150.0",
                "publisher": "Cloudflare, Inc.",
                "display_icon": "",
            }
        ]

    detect_out = CommandResult(
        command=["winget", "list", "--id", "Cloudflare.Warp"],
        exit_code=0,
        duration_ms=10,
        stdout=(
            "Name            Id              Version\nCloudflare WARP Cloudflare.Warp 26.1.150.0"
        ),
        stderr="",
    )

    monkeypatch.setattr("baseliner_software_validator.winget._iter_uninstall_entries", fake_entries)
    evidence = collect_local_install_evidence(
        package_id="Cloudflare.Warp",
        source="winget",
        detect_result=detect_out,
    )
    match = evidence["local_install_footprint"]["matches"][0]
    assert match["has_probe"] is False
    assert evidence["local_install_footprint"]["status"] == "ok"
    assert evidence["stale_registration_detected"] is False
