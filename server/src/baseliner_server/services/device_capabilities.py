from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from baseliner_server.db.models import Device

# Canonical resource type aliases.
RESOURCE_TYPE_ALIASES: dict[str, str] = {
    "registry.dword": "windows.registry.value",
}

# Safe fallback when a device has never reported capabilities.
MINIMUM_SUPPORTED_RESOURCE_TYPES: set[str] = {
    "winget.package",
    "script.powershell",
}

MINIMUM_UPDATE_COMMAND_AGENT_VERSION: tuple[int, int, int] = (0, 18, 3)

# Current full Windows capability set (agent >= 0.3.3).
FULL_WINDOWS_SUPPORTED_RESOURCE_TYPES: set[str] = {
    "winget.package",
    "script.powershell",
    "windows.registry.value",
    "windows.registry.key",
    "windows.service",
    "windows.feature",
    "windows.local_user",
    "windows.local_group",
    "windows.local_group_member",
    "windows.firewall.rule",
    "windows.firewall.profile",
    "windows.defender.preference",
    "windows.bitlocker.volume",
    "windows.audit_policy",
    "windows.user_rights_assignment",
}

# Resource types that are expanded server-side and never sent directly to agents.
VIRTUAL_RESOURCE_TYPES: set[str] = {
    "software.library_item",
}


def canonical_resource_type(resource_type: str | None) -> str:
    raw = str(resource_type or "").strip().lower()
    if not raw:
        return ""
    return RESOURCE_TYPE_ALIASES.get(raw, raw)


def canonicalize_resource_types(resource_types: Iterable[Any]) -> set[str]:
    out: set[str] = set()
    for value in resource_types:
        norm = canonical_resource_type(value if isinstance(value, str) else str(value or ""))
        if norm:
            out.add(norm)
    return out


def extract_policy_resource_types(document: dict[str, Any] | None) -> set[str]:
    if not isinstance(document, dict):
        return set()
    resources = document.get("resources")
    if not isinstance(resources, list):
        return set()

    out: set[str] = set()
    for res in resources:
        if not isinstance(res, dict):
            continue
        resource_type = canonical_resource_type(str(res.get("type") or ""))
        if resource_type:
            out.add(resource_type)
    return out


def _version_tuple(version: str | None) -> tuple[int, int, int] | None:
    if not version:
        return None
    cleaned = str(version).strip()
    if not cleaned:
        return None

    digits: list[int] = []
    for part in cleaned.split("."):
        num = ""
        for ch in part:
            if ch.isdigit():
                num += ch
            else:
                break
        if not num:
            break
        digits.append(int(num))
        if len(digits) == 3:
            break

    if not digits:
        return None
    while len(digits) < 3:
        digits.append(0)
    return digits[0], digits[1], digits[2]


def _version_gte(version: str | None, minimum: tuple[int, int, int]) -> bool:
    current = _version_tuple(version)
    if current is None:
        return False
    return current >= minimum


def device_supported_resource_types(device: Device) -> set[str]:
    attrs = device.device_attributes if isinstance(device.device_attributes, dict) else {}
    reported = attrs.get("supported_resource_types")
    if isinstance(reported, list):
        normalized = canonicalize_resource_types(reported)
        if normalized:
            return normalized

    # Version-based fallback for devices that haven't reported capability metadata yet.
    if _version_gte(device.agent_version, (0, 3, 3)):
        return set(FULL_WINDOWS_SUPPORTED_RESOURCE_TYPES)
    return set(MINIMUM_SUPPORTED_RESOURCE_TYPES)


def device_supports_update_command(device: Device, op: str) -> bool:
    normalized_op = str(op or "").strip().lower()
    if normalized_op not in {"update_scan", "update_install"}:
        return False

    attrs = device.device_attributes if isinstance(device.device_attributes, dict) else {}
    reported = attrs.get("supported_device_commands")
    if isinstance(reported, list):
        normalized = {
            str(value or "").strip().lower()
            for value in reported
            if str(value or "").strip()
        }
        if normalized:
            return normalized_op in normalized

    return _version_gte(device.agent_version, MINIMUM_UPDATE_COMMAND_AGENT_VERSION)


def unsupported_policy_resource_types_for_device(
    document: dict[str, Any] | None,
    device: Device,
) -> list[str]:
    policy_types = extract_policy_resource_types(document) - VIRTUAL_RESOURCE_TYPES
    if not policy_types:
        return []
    supported = device_supported_resource_types(device)
    return sorted(policy_types - supported)
