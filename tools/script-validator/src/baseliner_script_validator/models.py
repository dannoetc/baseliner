from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

RiskLevel = Literal["safe", "moderate", "high"]
DefaultMode = Literal["detect_only", "apply_opt_in"]
SupportTier = Literal["supported", "community", "local"]


@dataclass(slots=True)
class ScriptCatalogEntry:
    id: str
    display_name: str
    category: str
    purpose: str
    script_path: Path
    support_tier: SupportTier
    risk_level: RiskLevel
    default_mode: DefaultMode
    requires_elevation: bool
    reboot_behavior: str
    params_schema: dict[str, Any]
    expected_output_keys: list[str]
    validation_profiles: list[str]
    tags: list[str]


@dataclass(slots=True)
class ScriptCommandResult:
    script_id: str
    command: list[str]
    exit_code: int
    duration_ms: int
    stdout: str
    stderr: str
    output_json: dict[str, Any] | None
    contract_errors: list[str]


@dataclass(slots=True)
class PublishResult:
    script_id: str
    item_id: str | None
    version_id: str | None
    published: bool
    dry_run: bool
    actions: list[str]
