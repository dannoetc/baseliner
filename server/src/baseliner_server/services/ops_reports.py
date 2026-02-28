from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, desc, distinct, func, or_, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import Device, Run, RunItem, RunStatus, StepStatus
from baseliner_server.schemas.ops_reports import (
    OpsDriftHotspotItem,
    OpsDriftHotspotReportResponse,
    OpsEndpointInstabilityItem,
    OpsEndpointInstabilityReportResponse,
    OpsSoftwareFailureItem,
    OpsSoftwareFailureReportResponse,
)

SOFTWARE_RESOURCE_TYPES = ("winget.package", "software.library_item")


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
        generated_at=_utc_now(),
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
        generated_at=_utc_now(),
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


def build_endpoint_instability_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    window_days: int = 30,
    limit: int = 50,
    offset: int = 0,
) -> OpsEndpointInstabilityReportResponse:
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
    by_device: dict[uuid.UUID, dict[str, int | datetime | None]] = {}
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
        return OpsEndpointInstabilityReportResponse(
            generated_at=_utc_now(),
            window_days=max(1, int(window_days)),
            total=0,
            items=[],
        )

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
        if meta.get("last_seen_at") and (
            last_seen is None or meta["last_seen_at"] > last_seen
        ):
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
    total = len(items)
    start_offset = max(0, int(offset))
    page_size = max(1, min(int(limit), 500))
    page = items[start_offset : start_offset + page_size]
    return OpsEndpointInstabilityReportResponse(
        generated_at=_utc_now(),
        window_days=max(1, int(window_days)),
        total=total,
        items=page,
    )
