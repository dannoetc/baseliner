from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from sqlalchemy import and_, desc, distinct, func, or_, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    Device,
    Run,
    RunItem,
    RunStatus,
    StepStatus,
    TenantIntegrationAsset,
)
from baseliner_server.schemas.ops_reports import (
    EndpointIssueItem,
    EndpointIssueReportResponse,
    InventoryCoverageDistributionItem,
    InventoryCoverageResponse,
    OpsDriftHotspotItem,
    OpsDriftHotspotReportResponse,
    OpsDriftTrendPoint,
    OpsDriftTrendResponse,
    OpsEndpointInstabilityItem,
    OpsEndpointInstabilityReportResponse,
    OpsEndpointInstabilityTimelinePoint,
    OpsEndpointInstabilityTimelineResponse,
    OpsSoftwareFailureDetailItem,
    OpsSoftwareFailureDetailResponse,
    OpsSoftwareFailureErrorBucket,
    OpsSoftwareFailureItem,
    OpsSoftwareFailureReportResponse,
)

SOFTWARE_RESOURCE_TYPES = ("winget.package", "software.library_item")
T = TypeVar("T")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _window_start(window_days: int) -> datetime:
    return _utc_now() - timedelta(days=max(1, int(window_days)))


def _failure_condition():
    return or_(
        RunItem.status_detect == StepStatus.fail,
        RunItem.status_remediate == StepStatus.fail,
        RunItem.status_validate == StepStatus.fail,
    )


def _drift_condition():
    return or_(
        RunItem.compliant_after.is_(False),
        RunItem.status_detect == StepStatus.fail,
        RunItem.status_validate == StepStatus.fail,
    )


def _failed_step(item: RunItem) -> str:
    if item.status_validate == StepStatus.fail:
        return "validate"
    if item.status_remediate == StepStatus.fail:
        return "remediate"
    if item.status_detect == StepStatus.fail:
        return "detect"
    return "unknown"


def _error_signature(item: RunItem) -> str:
    payload = item.error if isinstance(item.error, dict) else {}
    for key in ("message", "detail", "error", "stderr", "reason"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:220]
    if payload:
        rendered = str(payload)
        if rendered:
            return rendered[:220]
    return f"{_failed_step(item)} step failed"


def _paginate(items: list[T], *, limit: int, offset: int) -> list[T]:
    page_size = max(1, min(int(limit), 500))
    start = max(0, int(offset))
    return items[start : start + page_size]


def _serialize_bucket_start(ts: datetime, bucket: str) -> str:
    if bucket == "week":
        start = ts.date() - timedelta(days=ts.weekday())
        return start.isoformat()
    return ts.date().isoformat()


def _report_meta(*, data_as_of: datetime | None = None) -> dict[str, Any]:
    generated_at = _utc_now()
    return {
        "generated_at": generated_at,
        "data_as_of": data_as_of or generated_at,
        "freshness_state": "fresh",
        "snapshot_source": "live_fallback",
    }


def build_software_failures_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int = 30,
    limit: int = 50,
    offset: int = 0,
) -> OpsSoftwareFailureReportResponse:
    start = _window_start(window_days)
    base = (
        select(
            RunItem.resource_type.label("resource_type"),
            RunItem.resource_id.label("resource_id"),
            func.count(RunItem.id).label("failure_events"),
            func.count(distinct(Run.device_id)).label("affected_devices"),
            func.max(Run.started_at).label("last_seen_at"),
        )
        .join(Run, and_(Run.id == RunItem.run_id, Run.tenant_id == tenant_id))
        .where(
            RunItem.tenant_id == tenant_id,
            Run.started_at >= start,
            RunItem.resource_type.in_(SOFTWARE_RESOURCE_TYPES),
            _failure_condition(),
        )
        .group_by(RunItem.resource_type, RunItem.resource_id)
    )
    grouped = base.subquery()
    total = int(db.scalar(select(func.count()).select_from(grouped)) or 0)
    rows = list(
        db.execute(
            select(grouped)
            .order_by(desc(grouped.c.failure_events), desc(grouped.c.last_seen_at))
            .offset(max(0, int(offset)))
            .limit(max(1, min(int(limit), 500)))
        ).all()
    )
    return OpsSoftwareFailureReportResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        total=total,
        items=[
            OpsSoftwareFailureItem(
                resource_type=str(row.resource_type),
                resource_id=str(row.resource_id),
                failure_events=int(row.failure_events or 0),
                affected_devices=int(row.affected_devices or 0),
                last_seen_at=row.last_seen_at,
                top_error=None,
            )
            for row in rows
        ],
    )


def build_software_failure_details_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    resource_type: str,
    resource_id: str,
    window_days: int = 30,
    limit: int = 50,
    offset: int = 0,
) -> OpsSoftwareFailureDetailResponse:
    start = _window_start(window_days)
    rows = list(
        db.execute(
            select(Run, RunItem, Device)
            .join(RunItem, and_(RunItem.run_id == Run.id, RunItem.tenant_id == tenant_id))
            .join(Device, and_(Device.id == Run.device_id, Device.tenant_id == tenant_id))
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= start,
                RunItem.resource_type == resource_type,
                RunItem.resource_id == resource_id,
                _failure_condition(),
            )
            .order_by(Run.started_at.desc())
        ).all()
    )

    buckets: dict[str, int] = defaultdict(int)
    items: list[OpsSoftwareFailureDetailItem] = []
    for run, item, device in rows:
        signature = _error_signature(item)
        buckets[signature] += 1
        items.append(
            OpsSoftwareFailureDetailItem(
                run_id=str(run.id),
                device_id=str(device.id),
                hostname=device.hostname,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                failed_step=_failed_step(item),
                error_signature=signature,
                started_at=run.started_at,
            )
        )

    top_errors = sorted(
        (
            OpsSoftwareFailureErrorBucket(error_signature=signature, count=count)
            for signature, count in buckets.items()
        ),
        key=lambda row: row.count,
        reverse=True,
    )[:8]

    paged = _paginate(items, limit=limit, offset=offset)
    return OpsSoftwareFailureDetailResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        resource_type=resource_type,
        resource_id=resource_id,
        total=len(items),
        top_errors=top_errors,
        items=paged,
    )


def build_drift_hotspots_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int = 30,
    limit: int = 50,
    offset: int = 0,
) -> OpsDriftHotspotReportResponse:
    start = _window_start(window_days)
    base = (
        select(
            RunItem.resource_type.label("resource_type"),
            RunItem.resource_id.label("resource_id"),
            func.count(RunItem.id).label("drift_events"),
            func.count(distinct(Run.device_id)).label("affected_devices"),
            func.max(Run.started_at).label("last_seen_at"),
        )
        .join(Run, and_(Run.id == RunItem.run_id, Run.tenant_id == tenant_id))
        .where(
            RunItem.tenant_id == tenant_id,
            Run.started_at >= start,
            _drift_condition(),
        )
        .group_by(RunItem.resource_type, RunItem.resource_id)
    )
    grouped = base.subquery()
    total = int(db.scalar(select(func.count()).select_from(grouped)) or 0)
    rows = list(
        db.execute(
            select(grouped)
            .order_by(desc(grouped.c.drift_events), desc(grouped.c.last_seen_at))
            .offset(max(0, int(offset)))
            .limit(max(1, min(int(limit), 500)))
        ).all()
    )
    return OpsDriftHotspotReportResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        total=total,
        items=[
            OpsDriftHotspotItem(
                resource_type=str(row.resource_type),
                resource_id=str(row.resource_id),
                drift_events=int(row.drift_events or 0),
                affected_devices=int(row.affected_devices or 0),
                last_seen_at=row.last_seen_at,
            )
            for row in rows
        ],
    )


def build_drift_hotspot_trend_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    resource_type: str,
    resource_id: str,
    window_days: int = 30,
) -> OpsDriftTrendResponse:
    start = _window_start(window_days)
    rows = list(
        db.execute(
            select(Run, RunItem)
            .join(RunItem, and_(RunItem.run_id == Run.id, RunItem.tenant_id == tenant_id))
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= start,
                RunItem.resource_type == resource_type,
                RunItem.resource_id == resource_id,
                _drift_condition(),
            )
            .order_by(Run.started_at.asc())
        ).all()
    )

    by_day: dict[str, dict[str, Any]] = {}
    for run, item in rows:
        if run.started_at is None:
            continue
        key = run.started_at.astimezone(UTC).date().isoformat()
        entry = by_day.setdefault(
            key,
            {
                "drift_events": 0,
                "remediation_failures": 0,
                "validation_failures": 0,
                "device_ids": set(),
            },
        )
        entry["drift_events"] = int(entry["drift_events"]) + 1
        if item.status_remediate == StepStatus.fail:
            entry["remediation_failures"] = int(entry["remediation_failures"]) + 1
        if item.status_validate == StepStatus.fail:
            entry["validation_failures"] = int(entry["validation_failures"]) + 1
        cast_device_ids = entry["device_ids"]
        assert isinstance(cast_device_ids, set)
        cast_device_ids.add(str(run.device_id))

    points: list[OpsDriftTrendPoint] = []
    cursor = start.date()
    today = _utc_now().date()
    while cursor <= today:
        key = cursor.isoformat()
        day_entry = by_day.get(key)
        points.append(
            OpsDriftTrendPoint(
                date=key,
                drift_events=int(day_entry["drift_events"]) if day_entry else 0,
                remediation_failures=int(day_entry["remediation_failures"]) if day_entry else 0,
                validation_failures=int(day_entry["validation_failures"]) if day_entry else 0,
                affected_devices=(
                    len(day_entry["device_ids"])
                    if day_entry and isinstance(day_entry.get("device_ids"), set)
                    else 0
                ),
            )
        )
        cursor += timedelta(days=1)

    return OpsDriftTrendResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        resource_type=resource_type,
        resource_id=resource_id,
        points=points,
    )


def _collect_endpoint_instability_items(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int,
) -> list[OpsEndpointInstabilityItem]:
    start = _window_start(window_days)
    failed_runs_rows = list(
        db.execute(
            select(
                Run.device_id,
                func.count(Run.id).label("failed_runs"),
                func.max(Run.started_at).label("last_seen_at"),
            )
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= start,
                Run.status.in_([RunStatus.failed, RunStatus.partial]),
            )
            .group_by(Run.device_id)
        ).all()
    )
    drift_rows = list(
        db.execute(
            select(
                Run.device_id,
                func.count(RunItem.id).label("drift_events"),
            )
            .join(
                RunItem,
                and_(RunItem.run_id == Run.id, RunItem.tenant_id == tenant_id),
            )
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= start,
                _drift_condition(),
            )
            .group_by(Run.device_id)
        ).all()
    )
    remediation_rows = list(
        db.execute(
            select(
                Run.device_id,
                func.count(RunItem.id).label("remediation_failures"),
            )
            .join(
                RunItem,
                and_(RunItem.run_id == Run.id, RunItem.tenant_id == tenant_id),
            )
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= start,
                RunItem.status_remediate == StepStatus.fail,
            )
            .group_by(Run.device_id)
        ).all()
    )
    by_device: dict[uuid.UUID, dict[str, Any]] = {}
    for row in failed_runs_rows:
        by_device[row.device_id] = {
            "failed_runs": int(row.failed_runs or 0),
            "drift_events": 0,
            "remediation_failures": 0,
            "last_seen_at": row.last_seen_at,
        }
    for row in drift_rows:
        current = by_device.setdefault(
            row.device_id,
            {"failed_runs": 0, "drift_events": 0, "remediation_failures": 0, "last_seen_at": None},
        )
        current["drift_events"] = int(row.drift_events or 0)
    for row in remediation_rows:
        current = by_device.setdefault(
            row.device_id,
            {"failed_runs": 0, "drift_events": 0, "remediation_failures": 0, "last_seen_at": None},
        )
        current["remediation_failures"] = int(row.remediation_failures or 0)

    if not by_device:
        return []

    device_ids = list(by_device.keys())
    device_rows = list(
        db.execute(
            select(Device.id, Device.hostname, Device.last_seen_at).where(
                Device.tenant_id == tenant_id, Device.id.in_(device_ids)
            )
        ).all()
    )
    device_meta = {
        row.id: {"hostname": row.hostname, "last_seen_at": row.last_seen_at} for row in device_rows
    }

    items: list[OpsEndpointInstabilityItem] = []
    for device_id, stats in by_device.items():
        failed_runs = int(stats.get("failed_runs") or 0)
        drift_events = int(stats.get("drift_events") or 0)
        remediation_failures = int(stats.get("remediation_failures") or 0)
        instability_score = failed_runs * 5 + drift_events * 2 + remediation_failures * 3
        if instability_score <= 0:
            continue
        meta = device_meta.get(device_id, {})
        last_seen = stats.get("last_seen_at")
        if meta.get("last_seen_at") and (last_seen is None or meta["last_seen_at"] > last_seen):
            last_seen = meta["last_seen_at"]
        items.append(
            OpsEndpointInstabilityItem(
                device_id=str(device_id),
                hostname=meta.get("hostname"),
                failed_runs=failed_runs,
                drift_events=drift_events,
                remediation_failures=remediation_failures,
                instability_score=instability_score,
                last_seen_at=last_seen,
            )
        )

    items.sort(
        key=lambda item: (
            item.instability_score,
            item.last_seen_at.isoformat() if item.last_seen_at else "",
        ),
        reverse=True,
    )
    return items


def build_endpoint_instability_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int = 30,
    limit: int = 50,
    offset: int = 0,
) -> OpsEndpointInstabilityReportResponse:
    items = _collect_endpoint_instability_items(
        db,
        tenant_id=tenant_id,
        window_days=window_days,
    )
    page = _paginate(items, limit=limit, offset=offset)
    return OpsEndpointInstabilityReportResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        total=len(items),
        items=page,
    )


def build_endpoint_instability_timeline_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    window_days: int = 30,
    bucket: str = "day",
) -> OpsEndpointInstabilityTimelineResponse:
    normalized_bucket = "week" if str(bucket).lower() == "week" else "day"
    start = _window_start(window_days)

    device = db.scalar(select(Device).where(Device.id == device_id, Device.tenant_id == tenant_id))
    hostname = device.hostname if device else None

    run_rows = list(
        db.execute(
            select(Run)
            .where(
                Run.tenant_id == tenant_id,
                Run.device_id == device_id,
                Run.started_at >= start,
            )
            .order_by(Run.started_at.asc())
        ).scalars()
    )

    run_items = list(
        db.execute(
            select(Run, RunItem)
            .join(RunItem, and_(RunItem.run_id == Run.id, RunItem.tenant_id == tenant_id))
            .where(
                Run.tenant_id == tenant_id,
                Run.device_id == device_id,
                Run.started_at >= start,
            )
            .order_by(Run.started_at.asc())
        ).all()
    )

    by_period: dict[str, dict[str, Any]] = {}

    for run in run_rows:
        if run.started_at is None:
            continue
        key = _serialize_bucket_start(run.started_at.astimezone(UTC), normalized_bucket)
        entry = by_period.setdefault(
            key,
            {
                "failed_runs": 0,
                "drift_events": 0,
                "remediation_failures": 0,
                "seen_run_ids": set(),
            },
        )
        if run.status in (RunStatus.failed, RunStatus.partial):
            cast_seen = entry["seen_run_ids"]
            assert isinstance(cast_seen, set)
            run_key = str(run.id)
            if run_key not in cast_seen:
                entry["failed_runs"] = int(entry["failed_runs"]) + 1
                cast_seen.add(run_key)

    for run, item in run_items:
        if run.started_at is None:
            continue
        key = _serialize_bucket_start(run.started_at.astimezone(UTC), normalized_bucket)
        entry = by_period.setdefault(
            key,
            {
                "failed_runs": 0,
                "drift_events": 0,
                "remediation_failures": 0,
                "seen_run_ids": set(),
            },
        )
        if (
            item.compliant_after is False
            or item.status_detect == StepStatus.fail
            or item.status_validate == StepStatus.fail
        ):
            entry["drift_events"] = int(entry["drift_events"]) + 1
        if item.status_remediate == StepStatus.fail:
            entry["remediation_failures"] = int(entry["remediation_failures"]) + 1

    points: list[OpsEndpointInstabilityTimelinePoint] = []
    for period_start in sorted(by_period.keys()):
        entry = by_period[period_start]
        failed_runs = int(entry["failed_runs"])
        drift_events = int(entry["drift_events"])
        remediation_failures = int(entry["remediation_failures"])
        points.append(
            OpsEndpointInstabilityTimelinePoint(
                period_start=period_start,
                failed_runs=failed_runs,
                drift_events=drift_events,
                remediation_failures=remediation_failures,
                instability_score=failed_runs * 5 + drift_events * 2 + remediation_failures * 3,
            )
        )

    return OpsEndpointInstabilityTimelineResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        bucket=normalized_bucket,
        device_id=str(device_id),
        hostname=hostname,
        points=points,
    )


def build_inventory_coverage_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int = 30,
) -> InventoryCoverageResponse:
    stale_cutoff = _utc_now() - timedelta(days=7)

    managed_devices = int(
        db.scalar(select(func.count()).select_from(Device).where(Device.tenant_id == tenant_id))
        or 0
    )
    stale_devices = int(
        db.scalar(
            select(func.count())
            .select_from(Device)
            .where(
                Device.tenant_id == tenant_id,
                or_(Device.last_seen_at.is_(None), Device.last_seen_at < stale_cutoff),
            )
        )
        or 0
    )

    external_device_assets = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationAsset)
            .where(
                TenantIntegrationAsset.tenant_id == tenant_id,
                or_(
                    func.lower(TenantIntegrationAsset.asset_type).like("%device%"),
                    func.lower(TenantIntegrationAsset.asset_type).like("%endpoint%"),
                ),
            )
        )
        or 0
    )

    os_rows = list(
        db.execute(
            select(Device.os, func.count(Device.id).label("count"))
            .where(Device.tenant_id == tenant_id)
            .group_by(Device.os)
            .order_by(desc(func.count(Device.id)))
        ).all()
    )
    agent_rows = list(
        db.execute(
            select(Device.agent_version, func.count(Device.id).label("count"))
            .where(Device.tenant_id == tenant_id)
            .group_by(Device.agent_version)
            .order_by(desc(func.count(Device.id)))
        ).all()
    )

    return InventoryCoverageResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        managed_devices=managed_devices,
        stale_devices=stale_devices,
        external_device_assets=external_device_assets,
        unmanaged_estimate=max(external_device_assets - managed_devices, 0),
        by_os=[
            InventoryCoverageDistributionItem(
                key=str(row.os or "unknown"), count=int(row.count or 0)
            )
            for row in os_rows
        ],
        by_agent_version=[
            InventoryCoverageDistributionItem(
                key=str(row.agent_version or "unknown"),
                count=int(row.count or 0),
            )
            for row in agent_rows
        ],
    )


def build_endpoints_with_issues_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int = 30,
    limit: int = 50,
    offset: int = 0,
) -> EndpointIssueReportResponse:
    items = _collect_endpoint_instability_items(
        db,
        tenant_id=tenant_id,
        window_days=window_days,
    )
    issue_items = [
        EndpointIssueItem(
            device_id=item.device_id,
            hostname=item.hostname,
            failed_runs=item.failed_runs,
            drift_events=item.drift_events,
            remediation_failures=item.remediation_failures,
            issue_score=item.instability_score,
            last_seen_at=item.last_seen_at,
        )
        for item in items
    ]
    page = _paginate(issue_items, limit=limit, offset=offset)
    return EndpointIssueReportResponse(
        **_report_meta(),
        window_days=max(1, int(window_days)),
        total=len(issue_items),
        items=page,
    )
