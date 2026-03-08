from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ProofRecordSummary(BaseModel):
    proof_record_id: str
    source_run_id: str | None = None
    source_run_item_id: str | None = None
    device_id: str | None = None
    device_key: str | None = None
    hostname: str | None = None
    baseline_pack_id: str | None = None
    baseline_pack_name: str | None = None
    policy_id: str | None = None
    policy_name: str | None = None
    framework: str
    control_id: str
    control_title: str | None = None
    severity: str | None = None
    resource_type: str
    resource_id: str
    status: str
    event_at: datetime
    exposure_window_id: str | None = None
    exposure_window_status: str | None = None
    exposure_duration_seconds: int | None = None
    links: dict[str, Any] = Field(default_factory=dict)


class ProofRecordDetail(ProofRecordSummary):
    source_run_started_at: datetime | None = None
    source_run_ended_at: datetime | None = None
    pre_state: dict[str, Any] = Field(default_factory=dict)
    post_state: dict[str, Any] = Field(default_factory=dict)
    remediation: dict[str, Any] = Field(default_factory=dict)
    validation: dict[str, Any] = Field(default_factory=dict)
    source_evidence: dict[str, Any] = Field(default_factory=dict)


class ExposureWindowSummary(BaseModel):
    exposure_window_id: str
    device_id: str | None = None
    device_key: str | None = None
    hostname: str | None = None
    baseline_pack_id: str | None = None
    baseline_pack_name: str | None = None
    framework: str
    control_id: str
    control_title: str | None = None
    severity: str | None = None
    resource_type: str
    resource_id: str
    status: str
    first_noncompliant_at: datetime
    last_noncompliant_at: datetime
    remediated_at: datetime | None = None
    exposure_duration_seconds: int | None = None
    latest_status: str | None = None
    latest_proof_record_id: str | None = None
    latest_run_id: str | None = None
    links: dict[str, Any] = Field(default_factory=dict)


class ProofRecordListResponse(BaseModel):
    items: list[ProofRecordSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    summary: dict[str, int] = Field(default_factory=dict)


class ExposureWindowListResponse(BaseModel):
    items: list[ExposureWindowSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    summary: dict[str, int] = Field(default_factory=dict)


class ProofExportCreateRequest(BaseModel):
    baseline_pack_id: str
    start_date: datetime
    end_date: datetime
    framework: str | None = None
    device_id: str | None = None
    status: str | None = None

