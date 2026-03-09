from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RemediationActionSpec(BaseModel):
    action_id: str | None = None
    action_type: Literal["script", "api", "command"]
    title: str | None = None
    enabled: bool = True
    timeout_seconds: int | None = None
    script_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    api_action: str | None = None
    api_params: dict[str, Any] = Field(default_factory=dict)
    command_type: str | None = None
    command_payload: dict[str, Any] = Field(default_factory=dict)


class AutomationWindowCreate(BaseModel):
    scope_type: Literal["tenant", "device", "group"] = "tenant"
    scope_id: str | None = None
    mode: Literal["audit_window"] = "audit_window"
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None
    is_active: bool = True


class AutomationWindowPatch(BaseModel):
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    reason: str | None = None
    is_active: bool | None = None


class AutomationWindowOut(BaseModel):
    id: str
    tenant_id: str
    scope_type: str
    scope_id: str | None = None
    mode: str
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None
    is_active: bool
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class AutomationScheduleCreate(BaseModel):
    name: str
    action_type: Literal[
        "trigger_run", "run_library_script", "playbook_scan", "update_scan", "update_install"
    ]
    scope_type: Literal["tenant", "device", "group"] = "tenant"
    scope_id: str | None = None
    interval_seconds: int = Field(default=3600, ge=60, le=60 * 60 * 24 * 30)
    timezone: str = "UTC"
    jitter_seconds: int = Field(default=0, ge=0, le=3600)
    enabled: bool = True
    payload_json: dict[str, Any] = Field(default_factory=dict)


class AutomationSchedulePatch(BaseModel):
    name: str | None = None
    interval_seconds: int | None = Field(default=None, ge=60, le=60 * 60 * 24 * 30)
    jitter_seconds: int | None = Field(default=None, ge=0, le=3600)
    enabled: bool | None = None
    payload_json: dict[str, Any] | None = None


class AutomationScheduleOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    action_type: str
    scope_type: str
    scope_id: str | None = None
    interval_seconds: int
    timezone: str
    jitter_seconds: int
    enabled: bool
    payload_json: dict[str, Any]
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class RemediationPlaybookCreate(BaseModel):
    resource_type: str
    resource_id: str
    actions: list[RemediationActionSpec] = Field(default_factory=list)
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class RemediationPlaybookPatch(BaseModel):
    actions: list[RemediationActionSpec] | None = None
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] | None = None
    enabled: bool | None = None


class RemediationPlaybookOut(BaseModel):
    id: str
    tenant_id: str
    resource_type: str
    resource_id: str
    actions: list[RemediationActionSpec] = Field(default_factory=list)
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any]
    enabled: bool
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class RemediationPlaybookStepOut(BaseModel):
    id: str
    step_ordinal: int
    step_type: str
    status: str
    command_id: str | None = None
    run_id: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    result_json: dict[str, Any] = Field(default_factory=dict)
    error_json: dict[str, Any] = Field(default_factory=dict)


class RemediationPlaybookRunOut(BaseModel):
    id: str
    tenant_id: str
    remediation_id: str | None = None
    playbook_id: str | None = None
    device_id: str
    resource_type: str
    resource_id: str
    trigger_run_id: str | None = None
    trigger_reason: str
    status: str
    started_at: datetime | None = None
    ended_at: datetime | None = None
    evidence_run_id: str | None = None
    diagnostic_command_id: str | None = None
    diagnostic_meta_json: dict[str, Any] = Field(default_factory=dict)
    terminal_reason: str | None = None
    human_action_required: bool = False
    human_action_hint: str | None = None
    last_error: str | None = None
    last_transition_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    steps: list[RemediationPlaybookStepOut] = Field(default_factory=list)
