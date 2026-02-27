from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITY_ORDER = {"S1": 1, "S2": 2, "S3": 3, "S4": 4}


@dataclass(slots=True)
class Finding:
    tool: str
    rule_id: str
    severity: str
    component: str
    file: str | None
    line: int | None
    confidence: str
    description: str
    recommendation: str
    soc2_controls: list[str]
    status: str = "new"
    fingerprint: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_fingerprint(
    *,
    tool: str,
    rule_id: str,
    component: str,
    file: str | None,
    line: int | None,
    description: str,
) -> str:
    material = "|".join(
        [
            tool.strip().lower(),
            rule_id.strip().lower(),
            component.strip().lower(),
            str(file or "").strip().lower(),
            str(line or ""),
            description.strip().lower(),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def severity_sort_key(finding: Finding) -> tuple[int, str]:
    return (SEVERITY_ORDER.get(finding.severity, 9), finding.fingerprint)

