from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EvidenceDevice(BaseModel):
    id: str
    device_key: str
    hostname: str | None = None
    last_seen_at: datetime | None = None
    agent_version: str | None = None


class EvidenceRun(BaseModel):
    id: str
    status: str | None = None
    kind: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    correlation_id: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)


class EvidencePolicy(BaseModel):
    hash: str | None = None
    id: str | None = None
    name: str | None = None


class EvidenceSummary(BaseModel):
    items_total: int | None = None
    items_failed: int | None = None
    items_changed: int | None = None
    duration_ms: int | None = None


class EvidenceItem(BaseModel):
    ordinal: int
    resource_type: str | None = None
    resource_id: str | None = None
    name: str | None = None
    status_detect: str | None = None
    status_remediate: str | None = None
    status_validate: str | None = None
    compliant_before: bool | None = None
    compliant_after: bool | None = None
    changed: bool = False
    reboot_required: bool = False
    observed: Any | None = None
    desired: Any | None = None
    outcome: dict[str, Any] = Field(default_factory=dict)
    evidence: dict[str, Any] = Field(default_factory=dict)
    controls: list[dict[str, Any]] = Field(default_factory=list)
    error: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    ended_at: datetime | None = None


class EvidenceLog(BaseModel):
    ts: datetime | None = None
    level: str
    message: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    run_item_id: str | None = None


class EvidenceLinks(BaseModel):
    run: str | None = None
    logs: str | None = None
    evidence_json: str | None = None
    evidence_txt: str | None = None


class EvidencePayload(BaseModel):
    schema_version: int = 2
    generated_at: datetime
    instance_id: str
    environment: str
    device: EvidenceDevice
    run: EvidenceRun
    policy: EvidencePolicy
    summary: EvidenceSummary
    items: list[EvidenceItem] = Field(default_factory=list)
    items_truncated: bool = False
    remediation: dict[str, Any] = Field(default_factory=dict)
    logs: list[EvidenceLog] = Field(default_factory=list)
    logs_truncated: bool = False
    links: EvidenceLinks
    audit: dict[str, Any] | None = None
