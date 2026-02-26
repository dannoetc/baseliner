"""Admin schemas for onboarding plan workflows."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class OnboardingPlanSummary(BaseModel):
    id: str
    tenant_id: str
    name: str
    description: str | None = None
    mode: str
    rollout_strategy: str
    policy_ids: list[str] = Field(default_factory=list)
    target_group_ids: list[str] = Field(default_factory=list)
    canary_group_ids: list[str] = Field(default_factory=list)
    paused: bool = False
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class OnboardingPlanListResponse(BaseModel):
    items: list[OnboardingPlanSummary]
    total: int
    limit: int
    offset: int


class CreateOnboardingPlanRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    mode: str = Field(default="audit", pattern="^(audit|enforce)$")
    rollout_strategy: str = Field(default="canary", pattern="^(canary|staged|immediate)$")
    policy_ids: list[str] = Field(default_factory=list)
    target_group_ids: list[str] = Field(default_factory=list)
    canary_group_ids: list[str] = Field(default_factory=list)


class UpdateOnboardingPlanRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    mode: str | None = Field(default=None, pattern="^(audit|enforce)$")
    rollout_strategy: str | None = Field(default=None, pattern="^(canary|staged|immediate)$")
    policy_ids: list[str] | None = None
    target_group_ids: list[str] | None = None
    canary_group_ids: list[str] | None = None
    paused: bool | None = None


class OnboardingPlanResponse(BaseModel):
    plan: OnboardingPlanSummary


class OnboardingPlanAssignmentRequest(BaseModel):
    mode: str | None = Field(default=None, pattern="^(audit|enforce)$")
    priority: int = Field(default=100, ge=1, le=1000)
    reason: str | None = None


class OnboardingPlanAssignmentResult(BaseModel):
    plan_id: str
    tenant_id: str
    assignment_mode: str
    priority: int
    assigned: int
    updated: int
    skipped_existing: int
    targets: dict[str, list[str]] = Field(default_factory=dict)

