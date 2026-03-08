from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from baseliner_server.schemas.proof_of_control import ProofRecordSummary


class RunItemDetail(BaseModel):
    id: str
    ordinal: int
    resource_type: str
    resource_id: str
    name: str | None = None

    compliant_before: bool | None = None
    compliant_after: bool | None = None
    changed: bool
    reboot_required: bool

    status_detect: str
    status_remediate: str
    status_validate: str

    started_at: datetime | None = None
    ended_at: datetime | None = None

    evidence: dict[str, Any] = Field(default_factory=dict)
    controls: list[dict[str, Any]] = Field(default_factory=list)
    error: dict[str, Any] = Field(default_factory=dict)


class LogEventDetail(BaseModel):
    id: str
    ts: datetime
    level: str
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    run_item_id: str | None = None


class RunItemPageResponse(BaseModel):
    items: list[RunItemDetail] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    truncated: bool = False


class RunLogPageResponse(BaseModel):
    items: list[LogEventDetail] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    truncated: bool = False


class RunDetailResponse(BaseModel):
    id: str
    device_id: str

    # apply | heartbeat
    kind: str | None = None

    # Correlation id propagated from X-Correlation-ID (agent/server tracing)
    correlation_id: str | None = None

    started_at: datetime
    ended_at: datetime | None = None
    status: str
    agent_version: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    policy_snapshot: dict[str, Any] = Field(default_factory=dict)
    validation_mode: str | None = None
    drift_suspected: bool | None = None
    last_full_sweep_at: datetime | None = None
    last_observed_state_hash: str | None = None

    items: list[RunItemDetail] = Field(default_factory=list)
    logs: list[LogEventDetail] = Field(default_factory=list)
    items_total: int = 0
    logs_total: int = 0
    items_limit: int = 0
    logs_limit: int = 0
    items_truncated: bool = False
    logs_truncated: bool = False
    remediation_timeline: list[dict[str, Any]] = Field(default_factory=list)
    automation_suppressed: bool = False
    proof_records: list[ProofRecordSummary] = Field(default_factory=list)
    proof_summary: dict[str, Any] = Field(default_factory=dict)


# Backwards-compatible alias (older clients/tests referenced this symbol)
RunOutFull = RunDetailResponse
