from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class IncidentEntity(ORMModel):
    device_id: str | None = None
    run_id: str | None = None
    hostname: str | None = None


class IncidentEvidence(ORMModel):
    event_ts: datetime | None = None
    failed_runs_24h: int = 0
    stale_minutes: int | None = None


class IncidentWorkflow(ORMModel):
    status: Literal["open", "acknowledged", "silenced", "resolved"] = "open"
    assignee: str | None = None
    silenced_until: datetime | None = None
    note: str | None = None
    last_action_by: str | None = None
    last_action_at: datetime | None = None


class IncidentItem(ORMModel):
    incident_id: str
    incident_key: str
    incident_type: str
    severity: Literal["Critical", "Warning", "Info"]
    title: str
    detail: str
    priority_score: int
    entity: IncidentEntity = Field(default_factory=IncidentEntity)
    evidence: IncidentEvidence = Field(default_factory=IncidentEvidence)
    workflow: IncidentWorkflow = Field(default_factory=IncidentWorkflow)


class IncidentListResponse(ORMModel):
    items: list[IncidentItem]
    total: int
    limit: int
    offset: int
    summary: dict[str, int] = Field(default_factory=dict)


class IncidentSummaryResponse(ORMModel):
    summary: dict[str, int] = Field(default_factory=dict)


class IncidentPatchRequest(ORMModel):
    action: Literal["acknowledge", "silence", "assign", "resolve", "reopen", "unsilence"]
    assignee: str | None = None
    silenced_until: datetime | None = None
    note: str | None = None
