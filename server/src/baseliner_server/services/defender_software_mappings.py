from __future__ import annotations

from dataclasses import dataclass


def _normalize_token(value: str | None) -> str:
    return " ".join(str(value or "").strip().lower().replace("-", " ").split())


@dataclass(frozen=True)
class DefenderSoftwareMapping:
    canonical_key: str
    display_name: str
    winget_package_id: str
    vendor_tokens: tuple[str, ...]
    name_tokens: tuple[str, ...]


_MAPPINGS: tuple[DefenderSoftwareMapping, ...] = (
    DefenderSoftwareMapping(
        canonical_key="google_chrome",
        display_name="Google Chrome",
        winget_package_id="Google.Chrome",
        vendor_tokens=("google",),
        name_tokens=("chrome",),
    ),
    DefenderSoftwareMapping(
        canonical_key="microsoft_edge",
        display_name="Microsoft Edge",
        winget_package_id="Microsoft.Edge",
        vendor_tokens=("microsoft",),
        name_tokens=("edge",),
    ),
    DefenderSoftwareMapping(
        canonical_key="mozilla_firefox",
        display_name="Mozilla Firefox",
        winget_package_id="Mozilla.Firefox",
        vendor_tokens=("mozilla",),
        name_tokens=("firefox",),
    ),
    DefenderSoftwareMapping(
        canonical_key="seven_zip",
        display_name="7-Zip",
        winget_package_id="7zip.7zip",
        vendor_tokens=("igor", "pavlov"),
        name_tokens=("7 zip", "7zip"),
    ),
    DefenderSoftwareMapping(
        canonical_key="notepad_plus_plus",
        display_name="Notepad++",
        winget_package_id="Notepad++.Notepad++",
        vendor_tokens=("don", "ho"),
        name_tokens=("notepad++",),
    ),
)


def match_defender_software(
    *, vendor: str | None, product_name: str | None
) -> DefenderSoftwareMapping | None:
    normalized_vendor = _normalize_token(vendor)
    normalized_name = _normalize_token(product_name)
    if not normalized_name:
        return None
    for item in _MAPPINGS:
        vendor_match = not item.vendor_tokens or any(
            token in normalized_vendor for token in item.vendor_tokens
        )
        name_match = any(token in normalized_name for token in item.name_tokens)
        if vendor_match and name_match:
            return item
    return None
