from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class CommandResult:
    command: list[str]
    exit_code: int
    duration_ms: int
    stdout: str
    stderr: str


@dataclass(slots=True)
class WingetTarget:
    package_id: str
    source: str = "winget"
    expected_version: str | None = None


@dataclass(slots=True)
class ValidationDecision:
    ready_for_validation_decision: bool
    blocking_reasons: list[str]
