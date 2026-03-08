from __future__ import annotations

import asyncio
import logging
import os
import socket

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.observability.metrics import (
    record_integration_worker_batch,
    set_integration_worker_queue_depth,
)
from baseliner_server.services.integration_sync import (
    integration_queue_depth,
    process_pending_sync_jobs,
)
from baseliner_server.services.worker_runtime import record_worker_cycle, wait_for_next_cycle

logger = logging.getLogger(__name__)


class IntegrationSyncWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._worker_id = f"{socket.gethostname()}:{os.getpid()}"
        self._worker_name = "integration"

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="integration-sync-worker")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        await self._task
        self._task = None

    async def _run(self) -> None:
        poll_seconds = max(1, int(settings.integration_worker_poll_interval_seconds))
        batch_size = max(1, int(settings.integration_worker_batch_size))
        while not self._stop_event.is_set():
            try:
                processed, pending, running = await asyncio.to_thread(
                    _process_once,
                    batch_size=batch_size,
                    worker_id=self._worker_id,
                )
                set_integration_worker_queue_depth(pending=pending, running=running)
                if processed > 0:
                    logger.info("Integration sync worker processed %s job(s)", processed)
                    record_integration_worker_batch(outcome="ok")
                else:
                    record_integration_worker_batch(outcome="idle")
                record_worker_cycle(self._worker_name, processed=processed > 0)
            except Exception:
                logger.exception("Integration sync worker batch failed")
                record_integration_worker_batch(outcome="error")
                record_worker_cycle(self._worker_name, outcome="error")

            if await wait_for_next_cycle(self._stop_event, poll_seconds=poll_seconds):
                break


def _process_once(*, batch_size: int, worker_id: str) -> tuple[int, int, int]:
    db = SessionLocal()
    try:
        processed = process_pending_sync_jobs(db, max_jobs=batch_size, lease_owner=worker_id)
        pending, running = integration_queue_depth(db)
        return processed, pending, running
    finally:
        db.close()
