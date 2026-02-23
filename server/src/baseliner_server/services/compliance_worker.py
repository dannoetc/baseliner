from __future__ import annotations

import asyncio
import logging

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.compliance_jobs import (
    enqueue_reporting_daily_snapshots,
    process_pending_jobs,
)

logger = logging.getLogger(__name__)


class ComplianceJobWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="compliance-job-worker")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        await self._task
        self._task = None

    async def _run(self) -> None:
        poll_seconds = max(1, int(settings.compliance_worker_poll_interval_seconds))
        batch_size = max(1, int(settings.compliance_worker_batch_size))
        while not self._stop_event.is_set():
            try:
                processed = await asyncio.to_thread(_process_once, batch_size=batch_size)
                if processed > 0:
                    logger.info("Compliance worker processed %s job(s)", processed)
            except Exception:
                logger.exception("Compliance worker batch failed")

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                continue


def _process_once(*, batch_size: int) -> int:
    db = SessionLocal()
    try:
        if settings.compliance_reporting_daily_enabled:
            enqueue_reporting_daily_snapshots(
                db,
                backfill_days=settings.compliance_reporting_backfill_days,
                max_enqueues_per_cycle=settings.compliance_reporting_max_enqueues_per_cycle,
            )
        return process_pending_jobs(db, max_jobs=batch_size)
    finally:
        db.close()
