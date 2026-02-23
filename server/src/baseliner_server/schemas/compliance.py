from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SeverityValue = Literal["critical", "high", "medium", "low"]
ComplianceLevel = Literal["control", "device", "both"]
DeviceControlStatus = Literal["compliant", "noncompliant", "unknown", "waived"]
ClosureStage = Literal[
    "detected",
    "policy_mapped",
    "targeted",
    "enforced",
    "validated",
    "evidenced",
]
ExceptionStatus = Literal["pending", "approved", "revoked"]
WaiverType = Literal["temporary", "indefinite"]


class ControlMetadata(BaseModel):
    framework: str
    control_id: str
    title: str
    severity: SeverityValue
    description: str | None = None
    references: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class ControlSummaryItem(BaseModel):
    framework: str
    control_id: str
    title: str
    severity: SeverityValue
    total_devices: int
    compliant: int
    noncompliant: int
    unknown: int
    exceptions: int
    last_evidence_at: datetime | None = None
    closure_stage: ClosureStage = "detected"
    closure_counts: dict[str, int] = Field(default_factory=dict)


class DeviceControlItem(BaseModel):
    framework: str
    control_id: str
    status: DeviceControlStatus
    last_evidence_at: datetime | None = None
    evidence_id: str | None = None
    title: str | None = None
    severity: SeverityValue | None = None
    closure_stage: ClosureStage = "detected"
    closure_blockers: list[str] = Field(default_factory=list)


class DeviceSummaryItem(BaseModel):
    device_id: str
    controls: list[DeviceControlItem] = Field(default_factory=list)


class ComplianceSnapshotTotals(BaseModel):
    devices_scanned: int
    controls_scanned: int


class ComplianceSnapshotResponse(BaseModel):
    baseline_pack_id: str
    baseline_pack_version: str | None = None
    as_of: datetime
    control_summary: list[ControlSummaryItem] = Field(default_factory=list)
    device_summary: list[DeviceSummaryItem] = Field(default_factory=list)
    totals: ComplianceSnapshotTotals


class CreateExceptionRequest(BaseModel):
    framework: str
    control_id: str
    device_id: str | None = None
    all_devices: bool = False
    resource_type: str | None = None
    resource_id: str | None = None
    reason: str
    attachments: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    waiver_type: WaiverType = "temporary"


class ExceptionSummary(BaseModel):
    exception_id: str
    tenant_id: str
    baseline_pack_id: str
    framework: str
    control_id: str
    device_id: str | None = None
    all_devices: bool
    resource_type: str | None = None
    resource_id: str | None = None
    status: ExceptionStatus
    waiver_type: WaiverType
    created_by: str
    approved_by: str | None = None
    reason: str
    attachments: list[str] = Field(default_factory=list)
    created_at: datetime
    approved_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None


class ExceptionsListResponse(BaseModel):
    items: list[ExceptionSummary]
    total: int
    limit: int
    offset: int


class ExportCreateRequest(BaseModel):
    month: datetime
    include_exceptions: bool = True


class ExportJobResponse(BaseModel):
    export_id: str
    status: Literal["pending", "running", "completed", "failed"]
    download_url: str | None = None
    error: str | None = None


ComplianceJobType = Literal["snapshot", "monthly_export"]
ComplianceJobStatus = Literal["pending", "running", "completed", "failed"]


class ComplianceSnapshotJobCreateRequest(BaseModel):
    baseline_pack_id: str
    as_of: datetime | None = None
    framework: str | None = None
    severity: str | None = None
    include_exceptions: bool = True
    device_group: str | None = None
    device_ids: list[str] = Field(default_factory=list)
    level: ComplianceLevel = "both"
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=50, ge=1, le=500)


class ComplianceExportJobCreateRequest(BaseModel):
    baseline_pack_id: str
    month: datetime
    include_exceptions: bool = True


class ComplianceJobResponse(BaseModel):
    job_id: str
    tenant_id: str
    job_type: ComplianceJobType
    status: ComplianceJobStatus
    requested_by: str
    request_payload: dict = Field(default_factory=dict)
    result_payload: dict = Field(default_factory=dict)
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ComplianceJobListResponse(BaseModel):
    items: list[ComplianceJobResponse] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
