from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from baseliner_server.schemas.operator_response import ResponseItemSummary


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class DashboardIncidentEntity(ORMModel):
    device_id: str | None = None
    run_id: str | None = None
    hostname: str | None = None


class DashboardIncidentEvidence(ORMModel):
    event_ts: datetime | None = None
    failed_runs_24h: int = 0
    stale_minutes: int | None = None


class DashboardIncidentWorkflow(ORMModel):
    status: str = "open"
    assignee: str | None = None
    assignee_user_id: str | None = None
    assignee_display_name: str | None = None
    assignee_email: str | None = None
    snoozed_until: datetime | None = None
    note: str | None = None
    last_action_by: str | None = None
    last_action_at: datetime | None = None


class DashboardTriageIncident(ORMModel):
    incident_id: str
    incident_key: str
    incident_type: str
    severity: Literal["Critical", "Warning", "Info"]
    title: str
    detail: str
    priority_score: int
    entity: DashboardIncidentEntity = Field(default_factory=DashboardIncidentEntity)
    evidence: DashboardIncidentEvidence = Field(default_factory=DashboardIncidentEvidence)
    workflow: DashboardIncidentWorkflow = Field(default_factory=DashboardIncidentWorkflow)


class DashboardTriageListResponse(ORMModel):
    items: list[DashboardTriageIncident]
    total: int
    limit: int
    offset: int
    summary: dict[str, int] = Field(default_factory=dict)


class DashboardTriagePatchRequest(ORMModel):
    action: Literal["acknowledge", "snooze", "assign", "resolve", "reopen"]
    assignee_user_id: str | None = None
    snoozed_until: datetime | None = None
    note: str | None = None


class DashboardPulseBand(ORMModel):
    key: str
    label: str
    current: float
    previous: float
    delta: float
    unit: str
    route: str


class DashboardPulsePoint(ORMModel):
    bucket: str
    runs_total: int
    runs_failed: int
    devices_seen: int


class DashboardPulseResponse(ORMModel):
    window: str
    generated_at: datetime
    bands: list[DashboardPulseBand]
    points: list[DashboardPulsePoint]
    response_items: list[ResponseItemSummary] = Field(default_factory=list)
