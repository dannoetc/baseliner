from datetime import datetime
from typing import Any

from pydantic import BaseModel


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

    evidence: dict[str, Any] = {}
    controls: list[dict[str, Any]] = []
    error: dict[str, Any] = {}


class LogEventDetail(BaseModel):
    id: str
    ts: datetime
    level: str
    message: str
    data: dict[str, Any] = {}
    run_item_id: str | None = None


class RunItemPageResponse(BaseModel):
    items: list[RunItemDetail] = []
    total: int
    limit: int
    offset: int
    truncated: bool = False


class RunLogPageResponse(BaseModel):
    items: list[LogEventDetail] = []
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
    summary: dict[str, Any] = {}
    policy_snapshot: dict[str, Any] = {}

    items: list[RunItemDetail] = []
    logs: list[LogEventDetail] = []
    items_total: int = 0
    logs_total: int = 0
    items_limit: int = 0
    logs_limit: int = 0
    items_truncated: bool = False
    logs_truncated: bool = False
    remediation_timeline: list[dict[str, Any]] = []
    automation_suppressed: bool = False


# Backwards-compatible alias (older clients/tests referenced this symbol)
RunOutFull = RunDetailResponse
