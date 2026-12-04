from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

UpdateScopeType = Literal["tenant", "device", "group"]
UpdateSource = Literal["winget", "windows_update"]


class UpdateApprovalUpsertRequest(BaseModel):
    scope_type: UpdateScopeType = "tenant"
    scope_id: str | None = None
    status: Literal["approved", "paused"] = "approved"
    sources: list[UpdateSource] = Field(default_factory=lambda: ["winget", "windows_update"])
    windows_classifications: list[Literal["security", "quality"]] = Field(
        default_factory=lambda: ["security", "quality"]
    )
    reboot_policy: Literal["defer", "allow"] = "defer"
    approval_required: bool = True
    reason: str | None = None


class UpdateApprovalRecord(BaseModel):
    id: str
    tenant_id: str
    scope_type: str
    scope_id: str | None = None
    status: str
    sources: list[str] = Field(default_factory=list)
    windows_classifications: list[str] = Field(default_factory=list)
    reboot_policy: str
    approval_required: bool
    reason: str | None = None
    created_by: str | None = None
    approved_at: datetime | None = None
    paused_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DeviceUpdateOfferRecord(BaseModel):
    id: str
    tenant_id: str
    device_id: str
    device_hostname: str | None = None
    source: str
    update_key: str
    title: str
    classification: str | None = None
    kb_ids: list[str] = Field(default_factory=list)
    current_version: str | None = None
    available_version: str | None = None
    reboot_required: bool
    status: str
    raw: dict[str, Any] = Field(default_factory=dict)
    detected_at: datetime
    last_seen_at: datetime
    # Server-computed enrichment
    freshness_state: str | None = None  # "fresh" | "aging" | "stale"
    freshness_age_hours: float | None = None
    ownership_state: str | None = (
        None  # "windows_update" | "managed_by_policy" | "library_managed" | "ad_hoc"
    )
    ownership_library_item_id: str | None = None
    ownership_library_item_name: str | None = None


class UpdateActionRequest(BaseModel):
    scope_type: UpdateScopeType = "tenant"
    scope_id: str | None = None
    sources: list[UpdateSource] = Field(default_factory=lambda: ["winget", "windows_update"])
    windows_classifications: list[Literal["security", "quality"]] = Field(
        default_factory=lambda: ["security", "quality"]
    )
    reboot_policy: Literal["defer", "allow"] = "defer"
    reason: str | None = None


class UpdateActionResponse(BaseModel):
    queued_count: int
    device_ids: list[str] = Field(default_factory=list)


class UpdateCommandHistoryRecord(BaseModel):
    command_id: str
    device_id: str
    device_hostname: str | None = None
    action: str
    trigger: str
    status: str
    lifecycle_state: str
    failure_class: str | None = None
    summary: str | None = None
    created_at: datetime
    finished_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class UpdatesSummaryResponse(BaseModel):
    total_available: int
    winget_available: int
    windows_update_available: int
    reboot_required_devices: int
    approved_scopes: int
    paused_scopes: int
    intune_open_insights: int
    stale_offer_count: int = 0
    stale_device_count: int = 0
    aging_offer_count: int = 0
