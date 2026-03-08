from __future__ import annotations

import asyncio
import logging

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.dynamic_group_scheduler import recompute_due_dynamic_groups
from baseliner_server.services.worker_runtime import record_worker_cycle, wait_for_next_cycle

logger = logging.getLogger(__name__)


class DynamicGroupRecomputeWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._worker_name = "dynamic-group"

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="dynamic-group-recompute-worker")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        await self._task
        self._task = None

    async def _run(self) -> None:
        poll_seconds = max(15, int(settings.dynamic_group_recompute_poll_interval_seconds))
        batch_size = max(1, int(settings.dynamic_group_recompute_batch_size))
        stale_after_seconds = max(60, int(settings.dynamic_group_recompute_interval_seconds))
        while not self._stop_event.is_set():
            try:
                summary = await asyncio.to_thread(
                    _process_once,
                    batch_size=batch_size,
                    stale_after_seconds=stale_after_seconds,
                )
                if summary["processed"] or summary["failed"]:
                    logger.info(
                        "Dynamic group recompute processed=%s failed=%s matched_total=%s",
                        summary["processed"],
                        summary["failed"],
                        summary["matched_total"],
                    )
                record_worker_cycle(
                    self._worker_name,
                    processed=bool(summary["processed"] or summary["failed"]),
                )
            except Exception:
                logger.exception("Dynamic group recompute batch failed")
                record_worker_cycle(self._worker_name, outcome="error")

            if await wait_for_next_cycle(self._stop_event, poll_seconds=poll_seconds):
                break


def _process_once(*, batch_size: int, stale_after_seconds: int) -> dict[str, int]:
    db = SessionLocal()
    try:
        return recompute_due_dynamic_groups(
            db,
            max_groups=batch_size,
            stale_after_seconds=stale_after_seconds,
        )
    finally:
        db.close()
