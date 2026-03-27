from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from baseliner_server.schemas.remediation import RemediationActionSpec


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class IncidentCenterEntity(ORMModel):
    device_id: str | None = None
    run_id: str | None = None
    hostname: str | None = None


class IncidentCenterEvidence(ORMModel):
    event_ts: datetime | None = None
    failed_runs_24h: int = 0
    stale_minutes: int | None = None
    exposure_opened_at: datetime | None = None
    exposure_duration_seconds: int | None = None
    latest_proof_record_id: str | None = None
    proof_record_count: int = 0


class IncidentCenterWorkflow(ORMModel):
    status: str
    assignee: str | None = None
    assignee_user_id: str | None = None
    assignee_display_name: str | None = None
    assignee_email: str | None = None
    silenced_until: datetime | None = None
    note: str | None = None
    last_action_by: str | None = None
    last_action_at: datetime | None = None


class IncidentCenterIncident(ORMModel):
    incident_id: str
    incident_key: str
    incident_type: str
    incident_class: str
    state: str
    severity: Literal["Critical", "Warning", "Info"]
    priority_score: int
    confidence_score: int
    title: str
    detail: str
    entity: IncidentCenterEntity = Field(default_factory=IncidentCenterEntity)
    evidence: IncidentCenterEvidence = Field(default_factory=IncidentCenterEvidence)
    workflow: IncidentCenterWorkflow


class IncidentCenterEvidencePack(ORMModel):
    source: str
    title: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)


class IncidentCenterRemediationRecommendation(ORMModel):
    remediation_id: str
    resource_type: str
    resource_id: str
    title: str
    reason: str
    binding_source: str = "fallback"
    confidence: int = 50


class IncidentCenterTimelineEvent(ORMModel):
    ts: datetime
    type: str
    actor: str | None = None
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class IncidentCenterActionRecord(ORMModel):
    action_id: str
    incident_id: str
    action_type: str
    actor_id: str | None = None
    actor_type: str
    reason: str | None = None
    note: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    remediation_run_id: str | None = None
    playbook_run_id: str | None = None
    created_at: datetime


class IncidentCenterIncidentListResponse(ORMModel):
    items: list[IncidentCenterIncident] = Field(default_factory=list)
    total: int = 0
    limit: int = 50
    offset: int = 0
    summary: dict[str, int] = Field(default_factory=dict)


class IncidentCenterIncidentDetailResponse(ORMModel):
    incident: IncidentCenterIncident
    evidence_packs: list[IncidentCenterEvidencePack] = Field(default_factory=list)
    recommendations: list[IncidentCenterRemediationRecommendation] = Field(default_factory=list)
    action_history: list[IncidentCenterActionRecord] = Field(default_factory=list)


class IncidentCenterActionRequest(ORMModel):
    action_type: Literal[
        "acknowledge",
        "assign",
        "suppress",
        "resolve",
        "reopen",
        "add_note",
        "execute_remediation",
    ]
    assignee_user_id: str | None = None
    note: str | None = None
    suppress_until: datetime | None = None
    remediation_id: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class IncidentCenterActionResponse(ORMModel):
    incident: IncidentCenterIncident
    queued_remediation_run_id: str | None = None
    queued_playbook_run_id: str | None = None
    message: str


class IncidentCenterTimelineResponse(ORMModel):
    items: list[IncidentCenterTimelineEvent] = Field(default_factory=list)


class IncidentCenterActionQueueItem(ORMModel):
    item_id: str
    item_type: Literal["approval", "human_action", "critical_incident"]
    title: str
    severity: str
    status: str
    incident_id: str | None = None
    remediation_run_id: str | None = None
    playbook_run_id: str | None = None
    device_id: str | None = None
    target_label: str | None = None
    assignee: str | None = None
    requested_by: str | None = None
    created_at: datetime
    updated_at: datetime
    reason: str | None = None


class IncidentCenterActionQueueResponse(ORMModel):
    items: list[IncidentCenterActionQueueItem] = Field(default_factory=list)
    total: int = 0


class IncidentCenterQueueDecisionRequest(ORMModel):
    note: str | None = None


class IncidentCenterQueueDecisionResponse(ORMModel):
    item: IncidentCenterActionQueueItem
    message: str


class RemediationCatalogItem(ORMModel):
    remediation_id: str
    resource_type: str
    resource_id: str
    title: str
    enabled: bool
    actions: list[RemediationActionSpec] = Field(default_factory=list)
    executor_type: str = "device_script"
    risk_level: str = "medium"
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] = Field(default_factory=dict)
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class RemediationCatalogCreate(ORMModel):
    resource_type: str
    resource_id: str
    actions: list[RemediationActionSpec] = Field(default_factory=list)
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class RemediationCatalogPatch(ORMModel):
    actions: list[RemediationActionSpec] | None = None
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] | None = None
    enabled: bool | None = None


class RemediationCatalogListResponse(ORMModel):
    items: list[RemediationCatalogItem] = Field(default_factory=list)
    total: int = 0


class RemediationBinding(ORMModel):
    binding_id: str
    trigger_type: str
    trigger_value: str
    remediation_id: str
    resource_type: str
    resource_id: str
    enabled: bool
    priority: int = 100
    conditions: dict[str, Any] = Field(default_factory=dict)


class RemediationBindingPatch(ORMModel):
    enabled: bool | None = None
    actions: list[RemediationActionSpec] | None = None
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] | None = None
    priority: int | None = None


class RemediationBindingListResponse(ORMModel):
    items: list[RemediationBinding] = Field(default_factory=list)
    total: int = 0


class RemediationExecuteRequest(ORMModel):
    incident_id: str | None = None
    remediation_id: str
    device_id: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    note: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class RemediationExecuteResponse(ORMModel):
    remediation_run_id: str
    playbook_run_id: str
    status: str
    message: str
