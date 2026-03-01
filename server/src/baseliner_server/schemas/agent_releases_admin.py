from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AgentReleaseSummary(BaseModel):
    id: str
    tenant_id: str
    version: str
    channel: str
    artifact_storage_key: str
    sha256: str
    size_bytes: int
    installer_kind: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    active: bool
    created_at: datetime
    updated_at: datetime
    created_by: str | None = None


class AgentReleaseListResponse(BaseModel):
    items: list[AgentReleaseSummary]
    total: int
    limit: int
    offset: int


class CreateAgentReleaseRequest(BaseModel):
    version: str = Field(min_length=1, max_length=64)
    channel: str = Field(default="stable", min_length=1, max_length=32)
    artifact_storage_key: str = Field(min_length=1, max_length=4096)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(default=0, ge=0)
    installer_kind: str = Field(default="powershell_installer", min_length=1, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)
    active: bool = True


class UpdateAgentReleaseRequest(BaseModel):
    channel: str | None = Field(default=None, min_length=1, max_length=32)
    artifact_storage_key: str | None = Field(default=None, min_length=1, max_length=4096)
    sha256: str | None = Field(default=None, min_length=64, max_length=64)
    size_bytes: int | None = Field(default=None, ge=0)
    installer_kind: str | None = Field(default=None, min_length=1, max_length=64)
    metadata: dict[str, Any] | None = None
    active: bool | None = None


class AgentReleaseResponse(BaseModel):
    release: AgentReleaseSummary


class AgentReleaseRolloutTargetSummary(BaseModel):
    id: str
    rollout_id: str
    device_id: str
    wave: int
    status: str
    command_id: str | None = None
    attempts: int
    last_error: str | None = None
    updated_at: datetime
    created_at: datetime


class AgentReleaseRolloutSummary(BaseModel):
    id: str
    tenant_id: str
    release_id: str
    status: str
    strategy_json: dict[str, Any] = Field(default_factory=dict)
    summary_json: dict[str, Any] = Field(default_factory=dict)
    current_wave: int
    next_wave_at: datetime | None = None
    pause_reason: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_by: str | None = None


class AgentReleaseRolloutListResponse(BaseModel):
    items: list[AgentReleaseRolloutSummary]
    total: int
    limit: int
    offset: int


class AgentReleaseRolloutDetailResponse(BaseModel):
    rollout: AgentReleaseRolloutSummary
    targets: list[AgentReleaseRolloutTargetSummary] = Field(default_factory=list)


class CreateAgentReleaseRolloutRequest(BaseModel):
    release_id: str
    device_ids: list[str] = Field(default_factory=list)
    group_ids: list[str] = Field(default_factory=list)
    max_parallel: int = Field(default=25, ge=1, le=500)
    max_attempts: int = Field(default=2, ge=1, le=10)
    wave_delay_seconds: int = Field(default=30, ge=0, le=86400)


class UpdateAgentReleaseRolloutRequest(BaseModel):
    status: str | None = None
    pause_reason: str | None = None


class AgentReleaseRolloutResponse(BaseModel):
    rollout: AgentReleaseRolloutSummary


class AgentReleaseRolloutActionResponse(BaseModel):
    rollout: AgentReleaseRolloutSummary
    changed: bool
