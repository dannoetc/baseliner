from __future__ import annotations

from baseliner_server.services.software_library_resolution import definition_sha256


def test_definition_sha256_is_canonical_for_key_order() -> None:
    a = {
        "install_method": "winget",
        "winget": {"package_id": "Git.Git", "source": "winget", "desired_version_mode": "latest"},
        "detection": {"mode": "winget", "expected_package_id": "Git.Git"},
    }
    b = {
        "detection": {"expected_package_id": "Git.Git", "mode": "winget"},
        "winget": {"desired_version_mode": "latest", "source": "winget", "package_id": "Git.Git"},
        "install_method": "winget",
    }
    assert definition_sha256(a) == definition_sha256(b)
