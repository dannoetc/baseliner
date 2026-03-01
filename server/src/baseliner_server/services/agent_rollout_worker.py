from __future__ import annotations

import asyncio
import logging

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.agent_rollouts import process_agent_rollout_batch

logger = logging.getLogger(__name__)


class AgentRolloutWorker:
    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._run(), name="agent-rollout-worker")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task
            self._task = None

    async def _run(self) -> None:
        poll_seconds = max(5, int(settings.agent_rollout_worker_poll_interval_seconds))
        batch_size = max(1, int(settings.agent_rollout_worker_batch_size))

        while not self._stop.is_set():
            try:
                processed = _process_once(batch_size=batch_size)
                if processed:
                    logger.info("Agent rollout worker processed %s rollout(s)", processed)
            except Exception:
                logger.exception("Agent rollout worker batch failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                continue


def _process_once(*, batch_size: int) -> int:
    db = SessionLocal()
    try:
        return process_agent_rollout_batch(db, max_rollouts=batch_size)
    finally:
        db.close()
