from __future__ import annotations

from baseliner_agent.engine import _normalize_legacy_resource


def test_registry_dword_alias_normalizes_to_windows_registry_value() -> None:
    resource = {
        "type": "registry.dword",
        "id": "reg-1",
        "path": r"HKLM\SOFTWARE\Baseliner",
        "name": "DisableGuest",
        "value": 1,
        "ensure": "present",
    }

    normalized = _normalize_legacy_resource(resource)

    assert normalized["type"] == "windows.registry.value"
    assert normalized["id"] == "reg-1"
    assert normalized["hive"] == "HKLM"
    assert normalized["key_path"] == r"SOFTWARE\Baseliner"
    assert normalized["value_name"] == "DisableGuest"
    assert normalized["data"] == 1
    assert normalized["value_type"] == "DWord"


def test_registry_dword_alias_preserves_explicit_registry_fields() -> None:
    resource = {
        "type": "registry.dword",
        "id": "reg-2",
        "hive": "HKCU",
        "key_path": r"SOFTWARE\Test",
        "value_name": "Enabled",
        "data": 0,
        "value_type": "DWord",
    }

    normalized = _normalize_legacy_resource(resource)

    assert normalized["type"] == "windows.registry.value"
    assert normalized["hive"] == "HKCU"
    assert normalized["key_path"] == r"SOFTWARE\Test"
    assert normalized["value_name"] == "Enabled"
    assert normalized["data"] == 0
    assert normalized["value_type"] == "DWord"
