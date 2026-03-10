from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from baseliner_server.core.time import utcnow
from baseliner_server.db.models import DeviceCommand, DeviceCommandEvent, DeviceCommandStatus

COMMAND_PROGRESS_STALE_SECONDS = 120


def as_utc_naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _lock_command_event_sequence_source(db: Session, *, command_id) -> None:
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        return
    db.execute(
        select(DeviceCommand.id)
        .where(DeviceCommand.id == command_id)
        .with_for_update()
    ).scalar_one_or_none()


def next_command_event_sequence(db: Session, *, command_id) -> int:
    _lock_command_event_sequence_source(db, command_id=command_id)
    current = db.scalar(
        select(func.max(DeviceCommandEvent.sequence)).where(
            DeviceCommandEvent.command_id == command_id
        )
    )
    return int(current or 0) + 1


def append_command_event(
    db: Session,
    *,
    tenant_id,
    command_id,
    device_id,
    phase: str,
    level: str,
    message: str,
    data: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> DeviceCommandEvent:
    row = DeviceCommandEvent(
        tenant_id=tenant_id,
        command_id=command_id,
        device_id=device_id,
        sequence=next_command_event_sequence(db, command_id=command_id),
        phase=(phase or "execute")[:32],
        level=(level or "info")[:16].lower(),
        message=message[:4000],
        data=data or {},
        created_at=as_utc_naive(created_at) or utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def command_progress_state(command: DeviceCommand, *, now: datetime | None = None) -> str:
    state = str(
        command.status.value if hasattr(command.status, "value") else command.status or ""
    ).lower()
    if state in {
        DeviceCommandStatus.succeeded.value,
        DeviceCommandStatus.failed.value,
        DeviceCommandStatus.canceled.value,
        DeviceCommandStatus.expired.value,
    }:
        return "completed"
    if state == DeviceCommandStatus.pending.value:
        return "pending"
    if state != DeviceCommandStatus.leased.value:
        return "pending"

    current = as_utc_naive(now) or utcnow()
    last_progress_at = as_utc_naive(command.last_progress_at)
    if last_progress_at is not None:
        age = max(0, int((current - last_progress_at).total_seconds()))
        if age > COMMAND_PROGRESS_STALE_SECONDS:
            return "stalled"
        return "executing"

    leased_at = as_utc_naive(command.leased_at)
    if leased_at is not None:
        age = max(0, int((current - leased_at).total_seconds()))
        if age > COMMAND_PROGRESS_STALE_SECONDS:
            return "stalled"
    return "executing"
