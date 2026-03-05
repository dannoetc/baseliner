from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .models import ScriptCatalogEntry

_VALID_SUPPORT_TIERS = {"supported", "community", "local"}
_VALID_RISK = {"safe", "moderate", "high"}
_VALID_DEFAULT_MODE = {"detect_only", "apply_opt_in"}
_VALID_PROFILES = {"static", "contract", "integration"}


def load_catalog(catalog_path: str) -> tuple[dict[str, Any], list[ScriptCatalogEntry]]:
    raw = yaml.safe_load(Path(catalog_path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("catalog root must be an object")

    scripts = raw.get("scripts")
    if not isinstance(scripts, list):
        raise ValueError("catalog must include scripts list")

    entries: list[ScriptCatalogEntry] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(scripts):
        if not isinstance(item, dict):
            raise ValueError(f"scripts[{idx}] must be an object")

        sid = str(item.get("id") or "").strip()
        if not sid:
            raise ValueError(f"scripts[{idx}].id is required")
        if sid in seen_ids:
            raise ValueError(f"duplicate script id: {sid}")
        seen_ids.add(sid)

        display_name = str(item.get("displayName") or "").strip()
        if not display_name:
            raise ValueError(f"{sid}: displayName is required")

        category = str(item.get("category") or "").strip().lower()
        if not category:
            raise ValueError(f"{sid}: category is required")

        purpose = str(item.get("purpose") or "").strip()
        if not purpose:
            raise ValueError(f"{sid}: purpose is required")

        script_path_raw = str(item.get("scriptPath") or "").strip()
        if not script_path_raw:
            raise ValueError(f"{sid}: scriptPath is required")

        support_tier = str(item.get("supportTier") or "supported").strip().lower()
        if support_tier not in _VALID_SUPPORT_TIERS:
            raise ValueError(f"{sid}: supportTier must be one of {_VALID_SUPPORT_TIERS}")

        risk_level = str(item.get("riskLevel") or "safe").strip().lower()
        if risk_level not in _VALID_RISK:
            raise ValueError(f"{sid}: riskLevel must be one of {_VALID_RISK}")

        default_mode = str(item.get("defaultMode") or "detect_only").strip().lower()
        if default_mode not in _VALID_DEFAULT_MODE:
            raise ValueError(f"{sid}: defaultMode must be one of {_VALID_DEFAULT_MODE}")

        reboot_behavior = str(item.get("rebootBehavior") or "none").strip().lower()
        if reboot_behavior not in {"none", "optional", "required"}:
            raise ValueError(f"{sid}: rebootBehavior must be one of none|optional|required")

        params_schema = (
            item.get("paramsSchema") if isinstance(item.get("paramsSchema"), dict) else {}
        )

        expected_output_keys: list[str] = []
        raw_keys = item.get("expectedOutputKeys")
        if isinstance(raw_keys, list):
            expected_output_keys = [str(v).strip() for v in raw_keys if str(v).strip()]

        validation_profiles: list[str] = []
        raw_profiles = item.get("validationProfiles")
        if not isinstance(raw_profiles, list) or not raw_profiles:
            raise ValueError(f"{sid}: validationProfiles must be a non-empty list")
        for profile in raw_profiles:
            p = str(profile).strip().lower()
            if p not in _VALID_PROFILES:
                raise ValueError(f"{sid}: validation profile {p!r} is not supported")
            validation_profiles.append(p)

        tags: list[str] = []
        raw_tags = item.get("tags")
        if isinstance(raw_tags, list):
            tags = [str(v).strip().lower() for v in raw_tags if str(v).strip()]

        entries.append(
            ScriptCatalogEntry(
                id=sid,
                display_name=display_name,
                category=category,
                purpose=purpose,
                script_path=Path(script_path_raw),
                support_tier=support_tier,  # type: ignore[arg-type]
                risk_level=risk_level,  # type: ignore[arg-type]
                default_mode=default_mode,  # type: ignore[arg-type]
                requires_elevation=bool(item.get("requiresElevation", False)),
                reboot_behavior=reboot_behavior,
                params_schema=params_schema,
                expected_output_keys=expected_output_keys,
                validation_profiles=validation_profiles,
                tags=tags,
            )
        )

    return raw, entries
