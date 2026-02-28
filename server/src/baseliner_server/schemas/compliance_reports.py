from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ComplianceReportFilters(BaseModel):
    baseline_pack_id: str
    framework: str | None = None
    severity: str | None = None
    include_exceptions: bool = True


class ComplianceScorecardResponse(BaseModel):
    baseline_pack_id: str
    generated_at: datetime
    controls_total: int
    controls_compliant: int
    controls_noncompliant: int
    controls_unknown: int
    controls_waived: int
    control_pass_rate: float
    devices_total: int
    devices_compliant: int
    devices_at_risk: int
    devices_unknown: int


class ComplianceTrendPoint(BaseModel):
    date: str
    devices_compliant: int
    devices_noncompliant: int
    devices_unknown: int
    control_pass_rate: float


class ComplianceDevicePostureTrendResponse(BaseModel):
    baseline_pack_id: str
    generated_at: datetime
    window_days: int
    points: list[ComplianceTrendPoint] = Field(default_factory=list)


class WaiverAgingBucket(BaseModel):
    bucket: str
    count: int


class WaiverControlAgingItem(BaseModel):
    framework: str
    control_id: str
    active: int
    expiring_7d: int
    expiring_30d: int
    expired_open: int


class ComplianceWaiverAgingResponse(BaseModel):
    baseline_pack_id: str
    generated_at: datetime
    active_total: int
    expiring_7d: int
    expiring_30d: int
    expired_open: int
    buckets: list[WaiverAgingBucket] = Field(default_factory=list)
    controls: list[WaiverControlAgingItem] = Field(default_factory=list)


class ComplianceReportExportCreateRequest(BaseModel):
    baseline_pack_id: str
    window_days: int = Field(default=30, ge=1, le=365)
    report_slug: str = "compliance-posture"
    framework: str | None = None
    severity: str | None = None
    include_exceptions: bool = True
    filters_json: dict[str, Any] | None = None


class ComplianceReportExportResponse(BaseModel):
    export_id: str
    status: str
    download_url: str
    content_type: str | None = None
    file_size_bytes: int | None = None
    checksum_sha256: str | None = None
    expires_at: datetime | None = None
    filters_json: dict[str, Any] = Field(default_factory=dict)


class ComplianceReportExportListItem(BaseModel):
    export_id: str
    baseline_pack_id: str
    status: str
    include_exceptions: bool
    requested_by: str
    created_at: datetime
    completed_at: datetime | None = None
    download_url: str
    content_type: str | None = None
    file_size_bytes: int | None = None
    checksum_sha256: str | None = None
    expires_at: datetime | None = None
    filters_json: dict[str, Any] = Field(default_factory=dict)


class ComplianceReportExportListResponse(BaseModel):
    items: list[ComplianceReportExportListItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
