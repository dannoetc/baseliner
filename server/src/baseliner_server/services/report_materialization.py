from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy.orm import Session

from baseliner_server.db.session import SessionLocal
from baseliner_server.schemas.compliance_reports import (
    ComplianceDevicePostureTrendResponse,
    ComplianceScorecardResponse,
)
from baseliner_server.schemas.ops_reports import (
    EndpointIssueReportResponse,
    OpsDriftTrendResponse,
    OpsEndpointInstabilityReportResponse,
    OpsEndpointInstabilityTimelineResponse,
    OpsSoftwareFailureDetailResponse,
    OpsSoftwareFailureReportResponse,
)
from baseliner_server.schemas.report_summary import ReportRefreshFamily
from baseliner_server.services.compliance_reports import (
    build_compliance_scorecard,
    build_device_posture_trend,
)
from baseliner_server.services.ops_reports import (
    build_drift_hotspot_trend_report,
    build_endpoint_instability_report,
    build_endpoint_instability_timeline_report,
    build_endpoints_with_issues_report,
    build_software_failure_details_report,
    build_software_failures_report,
)
from baseliner_server.services.report_cache import (
    build_report_cache_key,
    store_cached_report,
)


def _require_uuid(value: str | None, *, name: str) -> uuid.UUID:
    if not value:
        raise ValueError(f"{name} is required")
    return uuid.UUID(value)


def canonical_report_filters(*, family: ReportRefreshFamily, filters: dict) -> dict:
    if family in {
        "ops_software_failures",
        "ops_endpoint_instability",
        "inventory_endpoints_with_issues",
    }:
        return {
            "window_days": int(filters.get("window_days", 30)),
            "limit": int(filters.get("limit", 100)),
            "offset": int(filters.get("offset", 0)),
        }
    if family == "ops_software_failure_details":
        return {
            "resource_type": str(filters.get("resource_type") or ""),
            "resource_id": str(filters.get("resource_id") or ""),
            "window_days": int(filters.get("window_days", 30)),
            "limit": int(filters.get("limit", 100)),
            "offset": int(filters.get("offset", 0)),
        }
    if family == "ops_drift_hotspot_trend":
        return {
            "resource_type": str(filters.get("resource_type") or ""),
            "resource_id": str(filters.get("resource_id") or ""),
            "window_days": int(filters.get("window_days", 30)),
        }
    if family == "ops_endpoint_instability_timeline":
        return {
            "device_id": str(filters.get("device_id") or ""),
            "window_days": int(filters.get("window_days", 30)),
            "bucket": str(filters.get("bucket") or "day"),
        }
    if family in {"compliance_scorecard", "compliance_device_posture_trend"}:
        base: dict[str, object] = {
            "baseline_pack_id": str(filters.get("baseline_pack_id") or ""),
            "framework": (str(filters.get("framework")).strip() or None)
            if filters.get("framework") is not None
            else None,
            "severity": (str(filters.get("severity")).strip() or None)
            if filters.get("severity") is not None
            else None,
            "include_exceptions": bool(filters.get("include_exceptions", True)),
        }
        if family == "compliance_device_posture_trend":
            base["window_days"] = int(filters.get("window_days", 30))
        return base
    raise ValueError(f"unsupported report family: {family}")


def materialize_report_family(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    family: ReportRefreshFamily,
    filters: dict,
) -> BaseModel:
    filters = canonical_report_filters(family=family, filters=filters)
    payload: BaseModel
    if family == "ops_software_failures":
        payload = build_software_failures_report(
            db,
            tenant_id=tenant_id,
            window_days=int(filters.get("window_days", 30)),
            limit=int(filters.get("limit", 100)),
            offset=int(filters.get("offset", 0)),
        )
    elif family == "ops_endpoint_instability":
        payload = build_endpoint_instability_report(
            db,
            tenant_id=tenant_id,
            window_days=int(filters.get("window_days", 30)),
            limit=int(filters.get("limit", 100)),
            offset=int(filters.get("offset", 0)),
        )
    elif family == "inventory_endpoints_with_issues":
        payload = build_endpoints_with_issues_report(
            db,
            tenant_id=tenant_id,
            window_days=int(filters.get("window_days", 30)),
            limit=int(filters.get("limit", 100)),
            offset=int(filters.get("offset", 0)),
        )
    elif family == "ops_software_failure_details":
        payload = build_software_failure_details_report(
            db,
            tenant_id=tenant_id,
            resource_type=str(filters.get("resource_type") or ""),
            resource_id=str(filters.get("resource_id") or ""),
            window_days=int(filters.get("window_days", 30)),
            limit=int(filters.get("limit", 100)),
            offset=int(filters.get("offset", 0)),
        )
    elif family == "ops_drift_hotspot_trend":
        payload = build_drift_hotspot_trend_report(
            db,
            tenant_id=tenant_id,
            resource_type=str(filters.get("resource_type") or ""),
            resource_id=str(filters.get("resource_id") or ""),
            window_days=int(filters.get("window_days", 30)),
        )
    elif family == "ops_endpoint_instability_timeline":
        payload = build_endpoint_instability_timeline_report(
            db,
            tenant_id=tenant_id,
            device_id=_require_uuid(str(filters.get("device_id") or ""), name="device_id"),
            window_days=int(filters.get("window_days", 30)),
            bucket=str(filters.get("bucket") or "day"),
        )
    elif family == "compliance_scorecard":
        payload = build_compliance_scorecard(
            db,
            tenant_id=tenant_id,
            baseline_pack_id=_require_uuid(
                str(filters.get("baseline_pack_id") or ""), name="baseline_pack_id"
            ),
            framework=(str(filters.get("framework")).strip() or None)
            if filters.get("framework") is not None
            else None,
            severity=(str(filters.get("severity")).strip() or None)
            if filters.get("severity") is not None
            else None,
            include_exceptions=bool(filters.get("include_exceptions", True)),
        )
    elif family == "compliance_device_posture_trend":
        payload = build_device_posture_trend(
            db,
            tenant_id=tenant_id,
            baseline_pack_id=_require_uuid(
                str(filters.get("baseline_pack_id") or ""), name="baseline_pack_id"
            ),
            window_days=int(filters.get("window_days", 30)),
            framework=(str(filters.get("framework")).strip() or None)
            if filters.get("framework") is not None
            else None,
            severity=(str(filters.get("severity")).strip() or None)
            if filters.get("severity") is not None
            else None,
            include_exceptions=bool(filters.get("include_exceptions", True)),
        )
    else:
        raise ValueError(f"unsupported report family: {family}")

    store_cached_report(
        db,
        tenant_id=tenant_id,
        family=family,
        report_key=build_report_cache_key(family=family, filters=filters),
        filters=filters,
        payload=payload,
    )
    return payload


def materialize_report_family_in_new_session(
    *, tenant_id: uuid.UUID, family: ReportRefreshFamily, filters: dict
) -> None:
    db = SessionLocal()
    try:
        materialize_report_family(db, tenant_id=tenant_id, family=family, filters=filters)
    finally:
        db.close()


def build_empty_report_placeholder(*, family: ReportRefreshFamily, filters: dict) -> BaseModel:
    now = datetime.now(tz=UTC)
    common = {
        "generated_at": now,
        "data_as_of": None,
        "freshness_state": "building",
        "snapshot_source": None,
    }
    if family == "ops_endpoint_instability":
        return OpsEndpointInstabilityReportResponse(
            **common,
            window_days=int(filters.get("window_days", 30)),
            total=0,
            items=[],
        )
    if family == "inventory_endpoints_with_issues":
        return EndpointIssueReportResponse(
            **common,
            window_days=int(filters.get("window_days", 30)),
            total=0,
            items=[],
        )
    if family == "ops_software_failures":
        return OpsSoftwareFailureReportResponse(
            **common,
            window_days=int(filters.get("window_days", 30)),
            total=0,
            items=[],
        )
    if family == "ops_software_failure_details":
        return OpsSoftwareFailureDetailResponse(
            **common,
            window_days=int(filters.get("window_days", 30)),
            resource_type=str(filters.get("resource_type") or ""),
            resource_id=str(filters.get("resource_id") or ""),
            total=0,
            top_errors=[],
            items=[],
        )
    if family == "ops_drift_hotspot_trend":
        return OpsDriftTrendResponse(
            **common,
            window_days=int(filters.get("window_days", 30)),
            resource_type=str(filters.get("resource_type") or ""),
            resource_id=str(filters.get("resource_id") or ""),
            points=[],
        )
    if family == "ops_endpoint_instability_timeline":
        return OpsEndpointInstabilityTimelineResponse(
            **common,
            window_days=int(filters.get("window_days", 30)),
            bucket=str(filters.get("bucket") or "day"),
            device_id=str(filters.get("device_id") or ""),
            hostname=None,
            points=[],
        )
    if family == "compliance_scorecard":
        return ComplianceScorecardResponse(
            **common,
            baseline_pack_id=str(filters.get("baseline_pack_id") or ""),
            controls_total=0,
            controls_compliant=0,
            controls_noncompliant=0,
            controls_unknown=0,
            controls_waived=0,
            control_pass_rate=0.0,
            devices_total=0,
            devices_compliant=0,
            devices_at_risk=0,
            devices_unknown=0,
        )
    if family == "compliance_device_posture_trend":
        return ComplianceDevicePostureTrendResponse(
            **common,
            baseline_pack_id=str(filters.get("baseline_pack_id") or ""),
            window_days=int(filters.get("window_days", 30)),
            points=[],
        )
    raise ValueError(f"unsupported report family: {family}")
