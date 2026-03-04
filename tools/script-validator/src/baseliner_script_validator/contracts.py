from __future__ import annotations

from typing import Any

REQUIRED_OUTPUT_KEYS = (
    "script_id",
    "script_version",
    "started_at",
    "finished_at",
    "mode",
    "what_if",
    "compliant",
    "changed",
    "outcome",
    "summary",
    "evidence",
    "errors",
)


def validate_exit_code(code: int) -> list[str]:
    if code in {0, 1, 2}:
        return []
    return [f"exit code must be one of 0,1,2 (got {code})"]


def validate_output_contract(payload: dict[str, Any] | None) -> list[str]:
    if payload is None:
        return ["stdout does not contain parseable JSON object"]

    errors: list[str] = []
    for key in REQUIRED_OUTPUT_KEYS:
        if key not in payload:
            errors.append(f"missing required output key: {key}")

    mode = str(payload.get("mode") or "").strip()
    if mode not in {"Detect", "Apply"}:
        errors.append("mode must be Detect or Apply")

    if not isinstance(payload.get("what_if"), bool):
        errors.append("what_if must be boolean")
    if not isinstance(payload.get("compliant"), bool):
        errors.append("compliant must be boolean")
    if not isinstance(payload.get("changed"), bool):
        errors.append("changed must be boolean")
    if not isinstance(payload.get("summary"), str):
        errors.append("summary must be string")
    if not isinstance(payload.get("evidence"), dict):
        errors.append("evidence must be object")
    if not isinstance(payload.get("errors"), list):
        errors.append("errors must be array")
    return errors
