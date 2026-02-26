from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class CatalogEntry:
    display_name: str
    winget_id: str
    category: str
    priority: str
    support_tier: str = "supported"
    validation_profile: str = "winget-install-v1"
    source: str = "winget"
    version: str = "latest"
    status: str = "draft"
    notes: str | None = None

    def definition_json(self) -> dict[str, Any]:
        return {
            "winget": {
                "package_id": self.winget_id,
                "source": self.source,
            }
        }


def load_catalog(catalog_path: str) -> list[CatalogEntry]:
    raw = yaml.safe_load(Path(catalog_path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("catalog root must be an object")
    entries = raw.get("software")
    if not isinstance(entries, list):
        raise ValueError("catalog must contain 'software' list")
    out: list[CatalogEntry] = []
    for idx, item in enumerate(entries):
        if not isinstance(item, dict):
            raise ValueError(f"catalog entry #{idx + 1} must be an object")
        out.append(
            CatalogEntry(
                display_name=str(item.get("displayName") or "").strip(),
                winget_id=str(item.get("wingetId") or "").strip(),
                category=str(item.get("category") or "").strip().lower(),
                priority=str(item.get("priority") or "").strip().upper(),
                support_tier=str(item.get("supportTier") or "supported").strip() or "supported",
                validation_profile=str(item.get("validationProfile") or "winget-install-v1").strip()
                or "winget-install-v1",
                source=str(item.get("source") or "winget").strip() or "winget",
                version=str(item.get("version") or "latest").strip() or "latest",
                status=str(item.get("status") or "draft").strip() or "draft",
                notes=(
                    str(item.get("notes")).strip()
                    if item.get("notes") is not None and str(item.get("notes")).strip()
                    else None
                ),
            )
        )
    for entry in out:
        if not entry.display_name:
            raise ValueError("displayName is required for each catalog entry")
        if not entry.winget_id:
            raise ValueError(f"wingetId is required for '{entry.display_name}'")
    return out
