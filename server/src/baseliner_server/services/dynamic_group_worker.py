from __future__ import annotations

import asyncio
import logging

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.dynamic_group_scheduler import recompute_due_dynamic_groups

logger = logging.getLogger(__name__)


class DynamicGroupRecomputeWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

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
            except Exception:
                logger.exception("Dynamic group recompute batch failed")

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                continue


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
