from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import Device, DeviceStatus, Run


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _window_bounds(window: str) -> tuple[datetime, datetime, int]:
    now = utcnow()
    hours = 24 if window == "24h" else 24 * 7
    return now - timedelta(hours=hours), now, hours


def build_pulse(db: Session, *, tenant_id: uuid.UUID, window: str) -> dict:
    start, end, hours = _window_bounds(window)
    prev_start = start - timedelta(hours=hours)
    prev_end = start

    def _runs(start_ts: datetime, end_ts: datetime) -> tuple[int, int]:
        total = int(
            db.scalar(
                select(func.count(Run.id)).where(
                    Run.tenant_id == tenant_id,
                    Run.started_at >= start_ts,
                    Run.started_at < end_ts,
                )
            )
            or 0
        )
        failed = int(
            db.scalar(
                select(func.count(Run.id)).where(
                    Run.tenant_id == tenant_id,
                    Run.started_at >= start_ts,
                    Run.started_at < end_ts,
                    Run.status == "failed",
                )
            )
            or 0
        )
        return total, failed

    def _freshness(start_ts: datetime, end_ts: datetime) -> tuple[int, int]:
        active_devices = list(
            db.scalars(
                select(Device).where(
                    Device.tenant_id == tenant_id,
                    Device.status == DeviceStatus.active,
                )
            ).all()
        )
        total = len(active_devices)
        seen = 0
        for device in active_devices:
            last_seen = _coerce_aware(device.last_seen_at)
            if last_seen is None:
                continue
            if start_ts <= last_seen < end_ts:
                seen += 1
        return total, seen

    total_runs, failed_runs = _runs(start, end)
    prev_total_runs, prev_failed_runs = _runs(prev_start, prev_end)

    devices_total, devices_seen = _freshness(start, end)
    prev_devices_total, prev_devices_seen = _freshness(prev_start, prev_end)

    success_rate = ((total_runs - failed_runs) / total_runs * 100.0) if total_runs else 100.0
    prev_success_rate = (
        ((prev_total_runs - prev_failed_runs) / prev_total_runs * 100.0)
        if prev_total_runs
        else 100.0
    )

    failure_rate = (failed_runs / total_runs * 100.0) if total_runs else 0.0
    prev_failure_rate = (prev_failed_runs / prev_total_runs * 100.0) if prev_total_runs else 0.0

    freshness = (devices_seen / devices_total * 100.0) if devices_total else 100.0
    prev_freshness = (
        (prev_devices_seen / prev_devices_total * 100.0) if prev_devices_total else 100.0
    )

    unhealthy_load = max(0.0, 100.0 - freshness)
    prev_unhealthy_load = max(0.0, 100.0 - prev_freshness)

    step_hours = 4 if window == "24h" else 24
    points = []
    cursor = start
    while cursor < end:
        next_cursor = min(end, cursor + timedelta(hours=step_hours))
        bucket_total, bucket_failed = _runs(cursor, next_cursor)
        _, bucket_seen = _freshness(cursor, next_cursor)
        points.append(
            {
                "bucket": cursor.isoformat(),
                "runs_total": bucket_total,
                "runs_failed": bucket_failed,
                "devices_seen": bucket_seen,
            }
        )
        cursor = next_cursor

    return {
        "window": window,
        "generated_at": utcnow(),
        "bands": [
            {
                "key": "run_success_rate",
                "label": "Run Success Rate",
                "current": round(success_rate, 2),
                "previous": round(prev_success_rate, 2),
                "delta": round(success_rate - prev_success_rate, 2),
                "unit": "%",
                "route": "/logs?tab=runs",
            },
            {
                "key": "failure_burst",
                "label": "Failure Burst",
                "current": round(failure_rate, 2),
                "previous": round(prev_failure_rate, 2),
                "delta": round(failure_rate - prev_failure_rate, 2),
                "unit": "%",
                "route": "/logs?tab=runs&run_status=failed",
            },
            {
                "key": "device_freshness",
                "label": "Device Freshness",
                "current": round(freshness, 2),
                "previous": round(prev_freshness, 2),
                "delta": round(freshness - prev_freshness, 2),
                "unit": "%",
                "route": "/devices",
            },
            {
                "key": "unhealthy_load",
                "label": "Unhealthy Load",
                "current": round(unhealthy_load, 2),
                "previous": round(prev_unhealthy_load, 2),
                "delta": round(unhealthy_load - prev_unhealthy_load, 2),
                "unit": "%",
                "route": "/devices?quick=needs-attention",
            },
        ],
        "points": points,
    }
