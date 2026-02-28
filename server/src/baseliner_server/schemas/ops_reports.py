from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class OpsSoftwareFailureItem(BaseModel):
    resource_type: str
    resource_id: str
    failure_events: int
    affected_devices: int
    last_seen_at: datetime | None = None
    top_error: str | None = None


class OpsSoftwareFailureReportResponse(BaseModel):
    generated_at: datetime
    window_days: int
    total: int
    items: list[OpsSoftwareFailureItem] = Field(default_factory=list)


class OpsDriftHotspotItem(BaseModel):
    resource_type: str
    resource_id: str
    drift_events: int
    affected_devices: int
    last_seen_at: datetime | None = None


class OpsDriftHotspotReportResponse(BaseModel):
    generated_at: datetime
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


class OpsEndpointInstabilityReportResponse(BaseModel):
    generated_at: datetime
    window_days: int
    total: int
    items: list[OpsEndpointInstabilityItem] = Field(default_factory=list)

