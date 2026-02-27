from __future__ import annotations

from baseliner_software_validator.winget import (
    _build_registry_uninstall_command,
    _match_display_name,
    _tokenize_hint,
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
