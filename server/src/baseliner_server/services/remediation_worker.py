from __future__ import annotations

import asyncio
import logging

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.remediation_automation import (
    process_due_automation_schedules,
    process_pending_playbook_runs,
)
from baseliner_server.services.worker_runtime import record_worker_cycle, wait_for_next_cycle

logger = logging.getLogger(__name__)


class RemediationAutomationWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._worker_name = "remediation"

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="remediation-automation-worker")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        await self._task
        self._task = None

    async def _run(self) -> None:
        poll_seconds = max(5, int(settings.remediation_worker_poll_interval_seconds))
        batch_size = max(1, int(settings.remediation_worker_batch_size))
        while not self._stop_event.is_set():
            try:
                scheduled, processed = await asyncio.to_thread(_process_once, batch_size=batch_size)
                if scheduled or processed:
                    logger.info(
                        "Remediation automation processed schedules=%s playbook_runs=%s",
                        scheduled,
                        processed,
                    )
                record_worker_cycle(self._worker_name, processed=bool(scheduled or processed))
            except Exception:
                logger.exception("Remediation automation worker batch failed")
                record_worker_cycle(self._worker_name, outcome="error")

            if await wait_for_next_cycle(self._stop_event, poll_seconds=poll_seconds):
                break


def _process_once(*, batch_size: int) -> tuple[int, int]:
    db = SessionLocal()
    try:
        scheduled = process_due_automation_schedules(db)
        processed = process_pending_playbook_runs(db, max_runs=batch_size)
        db.commit()
        return scheduled, processed
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
