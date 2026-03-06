from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from baseliner_server.schemas.compliance_reports import (
    ComplianceDevicePostureTrendResponse,
    ComplianceReportExportListItem,
    ComplianceScorecardResponse,
    ComplianceWaiverAgingResponse,
)
from baseliner_server.schemas.ops_reports import (
    EndpointIssueReportResponse,
    InventoryCoverageResponse,
    OpsDriftHotspotReportResponse,
    OpsEndpointInstabilityReportResponse,
    OpsSoftwareFailureReportResponse,
)

ReportRefreshFamily = Literal[
    "ops_software_failures",
    "ops_drift_hotspots",
    "ops_endpoint_instability",
    "inventory_endpoints_with_issues",
    "ops_software_failure_details",
    "ops_drift_hotspot_trend",
    "ops_endpoint_instability_timeline",
    "compliance_scorecard",
    "compliance_device_posture_trend",
]


class ReportRefreshRequest(BaseModel):
    families: list[ReportRefreshFamily] = Field(default_factory=list)
    window_days: int = Field(default=30, ge=1, le=365)
    baseline_pack_id: str | None = None
    framework: str | None = None
    severity: str | None = None
    include_exceptions: bool = True
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
    resource_type: str | None = None
    resource_id: str | None = None
    device_id: str | None = None
    bucket: Literal["day", "week"] = "day"


class ReportRefreshAcceptedResponse(BaseModel):
    scheduled_families: list[ReportRefreshFamily] = Field(default_factory=list)


class ReportsDashboardSummaryResponse(BaseModel):
    generated_at: datetime
    data_as_of: datetime | None = None
    freshness_state: Literal["fresh", "stale", "building"] = "fresh"
    snapshot_source: Literal["precomputed", "cached", "live_fallback"] | None = "live_fallback"
    window_days: int
    software_failures: OpsSoftwareFailureReportResponse
    drift_hotspots: OpsDriftHotspotReportResponse
    endpoint_instability: OpsEndpointInstabilityReportResponse
    inventory_coverage: InventoryCoverageResponse
    endpoints_with_issues: EndpointIssueReportResponse
    scorecard: ComplianceScorecardResponse | None = None
    device_posture_trend: ComplianceDevicePostureTrendResponse | None = None
    waiver_aging: ComplianceWaiverAgingResponse | None = None
    latest_export: ComplianceReportExportListItem | None = None
