from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ReportFreshnessFields(BaseModel):
    generated_at: datetime
    data_as_of: datetime | None = None
    freshness_state: Literal["fresh", "stale", "building"] = "fresh"
    snapshot_source: Literal["precomputed", "cached", "live_fallback"] | None = None


class OpsSoftwareFailureItem(BaseModel):
    resource_type: str
    resource_id: str
    failure_events: int
    affected_devices: int
    last_seen_at: datetime | None = None
    top_error: str | None = None


class OpsSoftwareFailureReportResponse(ReportFreshnessFields):
    window_days: int
    total: int
    items: list[OpsSoftwareFailureItem] = Field(default_factory=list)


class OpsDriftHotspotItem(BaseModel):
    resource_type: str
    resource_id: str
    drift_events: int
    affected_devices: int
    last_seen_at: datetime | None = None


class OpsDriftHotspotReportResponse(ReportFreshnessFields):
    window_days: int
    total: int
    items: list[OpsDriftHotspotItem] = Field(default_factory=list)


class OpsEndpointInstabilityItem(BaseModel):
    device_id: str
    hostname: str | None = None
    failed_runs: int
    drift_events: int
    remediation_failures: int
    instability_score: int
    last_seen_at: datetime | None = None


class OpsEndpointInstabilityReportResponse(ReportFreshnessFields):
    window_days: int
    total: int
    items: list[OpsEndpointInstabilityItem] = Field(default_factory=list)


class OpsSoftwareFailureErrorBucket(BaseModel):
    error_signature: str
    count: int


class OpsSoftwareFailureDetailItem(BaseModel):
    run_id: str
    device_id: str
    hostname: str | None = None
    resource_type: str
    resource_id: str
    failed_step: str
    error_signature: str
    started_at: datetime | None = None


class OpsSoftwareFailureDetailResponse(ReportFreshnessFields):
    window_days: int
    resource_type: str
    resource_id: str
    total: int
    top_errors: list[OpsSoftwareFailureErrorBucket] = Field(default_factory=list)
    items: list[OpsSoftwareFailureDetailItem] = Field(default_factory=list)


class OpsDriftTrendPoint(BaseModel):
    date: str
    drift_events: int
    remediation_failures: int
    validation_failures: int
    affected_devices: int


class OpsDriftTrendResponse(ReportFreshnessFields):
    window_days: int
    resource_type: str
    resource_id: str
    points: list[OpsDriftTrendPoint] = Field(default_factory=list)


class OpsEndpointInstabilityTimelinePoint(BaseModel):
    period_start: str
    failed_runs: int
    drift_events: int
    remediation_failures: int
    instability_score: int


class OpsEndpointInstabilityTimelineResponse(ReportFreshnessFields):
    window_days: int
    bucket: str
    device_id: str
    hostname: str | None = None
    points: list[OpsEndpointInstabilityTimelinePoint] = Field(default_factory=list)


class InventoryCoverageDistributionItem(BaseModel):
    key: str
    count: int


class InventoryCoverageResponse(ReportFreshnessFields):
    window_days: int
    managed_devices: int
    stale_devices: int
    external_device_assets: int
    unmanaged_estimate: int
    by_os: list[InventoryCoverageDistributionItem] = Field(default_factory=list)
    by_agent_version: list[InventoryCoverageDistributionItem] = Field(default_factory=list)


class EndpointIssueItem(BaseModel):
    device_id: str
    hostname: str | None = None
    failed_runs: int
    drift_events: int
    remediation_failures: int
    issue_score: int
    last_seen_at: datetime | None = None


class EndpointIssueReportResponse(ReportFreshnessFields):
    window_days: int
    total: int
    items: list[EndpointIssueItem] = Field(default_factory=list)
