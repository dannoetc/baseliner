from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from sqlalchemy import asc, select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import DeviceCommand, DeviceCommandStatus, DeviceCommandType
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.device_command_side_effects import (
    apply_rotate_token_terminal_side_effect,
)
from baseliner_server.services.device_commands import append_command_event
from baseliner_server.services.worker_runtime import record_worker_cycle, wait_for_next_cycle

logger = logging.getLogger(__name__)

_PENDING_EXPIRED_ERROR = "Command expired before the device leased it."
_LEASE_EXPIRED_ERROR = (
    "Lease expired before completion acknowledgment; agent may have failed to POST /complete."
)


def process_stale_leased_commands_batch(*, batch_size: int = 200) -> int:
    db = SessionLocal()
    try:
        return _process_stale_leased_commands_batch_with_session(db, batch_size=batch_size)
    finally:
        db.close()


def process_stale_leased_commands_batch_with_session_factory(
    session_factory: Callable[[], Session], *, batch_size: int = 200
) -> int:
    db = session_factory()
    try:
        return _process_stale_leased_commands_batch_with_session(db, batch_size=batch_size)
    finally:
        db.close()


def _process_stale_leased_commands_batch_with_session(db: Session, *, batch_size: int) -> int:
    try:
        now = utcnow()
        limit = max(1, int(batch_size))
        pending_rows = list(
            db.scalars(
                select(DeviceCommand)
                .where(
                    DeviceCommand.status == DeviceCommandStatus.pending,
                    DeviceCommand.expires_at.is_not(None),
                    DeviceCommand.expires_at < now,
                )
                .order_by(asc(DeviceCommand.expires_at))
                .limit(limit)
            ).all()
        )
        remaining = max(0, limit - len(pending_rows))
        leased_rows = list(
            []
            if remaining == 0
            else list(
                db.scalars(
                    select(DeviceCommand)
                    .where(
                        DeviceCommand.status == DeviceCommandStatus.leased,
                        DeviceCommand.lease_expires_at.is_not(None),
                        DeviceCommand.lease_expires_at < now,
                    )
                    .order_by(asc(DeviceCommand.lease_expires_at))
                    .limit(remaining)
                ).all()
            )
        )
        rows = pending_rows + leased_rows
        if not rows:
            return 0

        for row in rows:
            was_pending = row.status == DeviceCommandStatus.pending
            row.status = DeviceCommandStatus.expired
            row.completed_at = row.completed_at or now
            row.started_at = row.started_at or row.leased_at
            row.finished_at = row.finished_at or now
            row.last_progress_at = now
            row.last_progress_message = (
                "Command expired before device lease."
                if was_pending
                else "Command lease expired before completion acknowledgment."
            )
            if not row.error:
                row.error = _PENDING_EXPIRED_ERROR if was_pending else _LEASE_EXPIRED_ERROR
            append_command_event(
                db,
                tenant_id=row.tenant_id,
                command_id=row.id,
                device_id=row.device_id,
                phase="watchdog",
                level="error",
                message=(
                    "Command expired before device lease."
                    if was_pending
                    else "Command lease expired before completion."
                ),
                data={
                    "expires_at": row.expires_at.isoformat() if row.expires_at else None,
                    "lease_expires_at": row.lease_expires_at.isoformat()
                    if row.lease_expires_at
                    else None,
                    "completed_at": now.isoformat(),
                    "reason": (
                        "command_ttl_expired_before_lease"
                        if was_pending
                        else "lease_expired_without_complete"
                    ),
                },
            )
            if row.type == DeviceCommandType.rotate_token:
                apply_rotate_token_terminal_side_effect(db, row=row, status="expired", now=now)
            db.add(row)

        db.commit()
        return len(rows)
    except Exception:
        db.rollback()
        raise


class DeviceCommandWorker:
    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._worker_name = "device-command"

    async def start(self) -> None:
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._run(), name="device-command-worker")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task
            self._task = None

    async def _run(self) -> None:
        poll_seconds = max(5, int(settings.device_command_worker_poll_interval_seconds))
        batch_size = max(1, int(settings.device_command_worker_batch_size))

        while not self._stop.is_set():
            try:
                processed = process_stale_leased_commands_batch(batch_size=batch_size)
                if processed:
                    logger.warning(
                        "Device command worker expired %s stale leased command(s)",
                        processed,
                    )
                record_worker_cycle(self._worker_name, processed=processed > 0)
            except Exception:
                logger.exception("Device command worker batch failed")
                record_worker_cycle(self._worker_name, outcome="error")
            if await wait_for_next_cycle(self._stop, poll_seconds=poll_seconds):
                break
