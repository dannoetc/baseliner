from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from baseliner_server.schemas.remediation import RemediationActionSpec


class UpsertPolicyRequest(BaseModel):
    name: str = Field(..., min_length=3, max_length=200)
    description: str | None = None
    schema_version: str = "1.0"
    document: dict[str, Any]
    is_active: bool = True


class UpsertPolicyResponse(BaseModel):
    policy_id: str
    name: str
    is_active: bool
    compliance_warnings: list[str] = Field(default_factory=list)


# Backwards-compatible aliases (older clients/tests referenced these names)
PolicyUpsertRequest = UpsertPolicyRequest
PolicyUpsertResponse = UpsertPolicyResponse


class PolicySummary(BaseModel):
    id: str
    name: str
    description: str | None = None
    schema_version: str
    is_active: bool
    is_baseline_pack: bool = False
    baseline_frameworks: list[str] = Field(default_factory=list)
    baseline_pack_coverage: dict[str, int | bool] = Field(default_factory=dict)
    baseline_pack_validation: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PoliciesListResponse(BaseModel):
    items: list[PolicySummary]
    limit: int
    offset: int
    total: int


class PolicyDetailResponse(BaseModel):
    id: str
    name: str
    description: str | None = None
    schema_version: str
    is_active: bool
    is_baseline_pack: bool = False
    baseline_frameworks: list[str] = Field(default_factory=list)
    baseline_pack_coverage: dict[str, int | bool] = Field(default_factory=dict)
    baseline_pack_validation: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    document: dict[str, Any]


class PolicyComplianceValidationResponse(BaseModel):
    policy_id: str
    is_baseline_pack: bool
    baseline_frameworks: list[str] = Field(default_factory=list)
    baseline_pack_coverage: dict[str, int | bool] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PolicyOperationsRuleUpsertRequest(BaseModel):
    enabled: bool = True
    actions: list[RemediationActionSpec] = Field(default_factory=list)
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] = Field(default_factory=dict)


class PolicyOperationsPlaybookSummary(BaseModel):
    id: str
    remediation_run_id: str | None = None
    status: str
    terminal_reason: str | None = None
    human_action_required: bool = False
    human_action_hint: str | None = None
    device_id: str
    device_name: str | None = None
    created_at: datetime
    updated_at: datetime
    evidence_run_id: str | None = None
    diagnostic_command_id: str | None = None


class PolicyOperationsRuleSummary(BaseModel):
    id: str
    enabled: bool
    actions: list[RemediationActionSpec] = Field(default_factory=list)
    fix_script_id: str | None = None
    fix_params_json: dict[str, Any] = Field(default_factory=dict)
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class PolicyOperationsResourceSummary(BaseModel):
    resource_key: str
    resource_type: str
    resource_id: str
    display_name: str
    rule: PolicyOperationsRuleSummary | None = None
    recent_runs_24h: int = 0
    failed_runs_24h: int = 0
    open_runs: int = 0
    latest_playbook: PolicyOperationsPlaybookSummary | None = None


class PolicyOperationsSummaryResponse(BaseModel):
    policy_id: str
    policy_name: str
    is_active: bool
    heuristic_threshold_count: int
    heuristic_window_hours: int
    automation_suppressed: bool = False
    suppression_reason: str | None = None
    resources: list[PolicyOperationsResourceSummary] = Field(default_factory=list)


class PolicyAssignmentPlanMatch(BaseModel):
    id: str
    name: str


class PolicyAssignmentSummaryItem(BaseModel):
    assignment_id: str
    policy_id: str
    policy_name: str
    policy_active: bool
    policy_is_baseline_pack: bool
    target_type: Literal["device", "group"]
    target_id: str
    target_name: str | None = None
    mode: str
    priority: int
    active: bool
    created_at: datetime
    updated_at: datetime
    matched_onboarding_plans: list[PolicyAssignmentPlanMatch] = Field(default_factory=list)


class PolicyAssignmentsSummaryResponse(BaseModel):
    items: list[PolicyAssignmentSummaryItem]
    limit: int
    offset: int
    total: int
    total_assignments: int
    device_assignments: int
    group_assignments: int
    baseline_pack_assignments: int


PolicyBulkAction = Literal["activate", "deactivate", "delete"]


class PolicyBulkActionRequest(BaseModel):
    action: PolicyBulkAction
    policy_ids: list[str] = Field(default_factory=list, min_length=1, max_length=500)


class PolicyBulkActionResponse(BaseModel):
    action: PolicyBulkAction
    requested: int
    matched: int
    updated: int = 0
    deleted: int = 0
    not_found_ids: list[str] = Field(default_factory=list)
