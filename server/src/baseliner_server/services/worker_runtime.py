from __future__ import annotations

import argparse
import asyncio
import logging
import os
import random
import signal
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from baseliner_server.core.bootstrap import ensure_bootstrap_admin_key
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import ensure_default_tenant
from baseliner_server.db.session import SessionLocal
from baseliner_server.observability.metrics import (
    record_background_worker_cycle,
    set_background_worker_active,
)

logger = logging.getLogger(__name__)


class ManagedWorker(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...


@dataclass(frozen=True)
class WorkerSpec:
    key: str
    factory: Callable[[], ManagedWorker]
    enabled: Callable[[], bool]


def bootstrap_runtime_state() -> None:
    db = SessionLocal()
    try:
        ensure_default_tenant(db)
        ensure_bootstrap_admin_key(db)
    finally:
        try:
            db.close()
        except Exception:
            pass


def configure_runtime_logging() -> None:
    log_level = (os.getenv("LOG_LEVEL") or "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def iter_worker_specs() -> tuple[WorkerSpec, ...]:
    from baseliner_server.services.agent_rollout_worker import AgentRolloutWorker
    from baseliner_server.services.compliance_worker import ComplianceJobWorker
    from baseliner_server.services.device_command_worker import DeviceCommandWorker
    from baseliner_server.services.dynamic_group_worker import DynamicGroupRecomputeWorker
    from baseliner_server.services.integration_worker import IntegrationSyncWorker
    from baseliner_server.services.remediation_worker import RemediationAutomationWorker
    from baseliner_server.services.webhooks import WebhookWorker

    return (
        WorkerSpec("webhook", WebhookWorker, lambda: bool(settings.webhook_worker_enabled)),
        WorkerSpec(
            "compliance", ComplianceJobWorker, lambda: bool(settings.compliance_worker_enabled)
        ),
        WorkerSpec(
            "integration", IntegrationSyncWorker, lambda: bool(settings.integration_worker_enabled)
        ),
        WorkerSpec(
            "remediation",
            RemediationAutomationWorker,
            lambda: bool(settings.remediation_worker_enabled),
        ),
        WorkerSpec(
            "dynamic-group",
            DynamicGroupRecomputeWorker,
            lambda: bool(settings.dynamic_group_recompute_worker_enabled),
        ),
        WorkerSpec(
            "agent-rollout", AgentRolloutWorker, lambda: bool(settings.agent_rollout_worker_enabled)
        ),
        WorkerSpec(
            "device-command",
            DeviceCommandWorker,
            lambda: bool(settings.device_command_worker_enabled),
        ),
    )


def worker_name_set() -> set[str]:
    return {spec.key for spec in iter_worker_specs()}


def normalize_worker_selection(selected: str | Sequence[str] | None) -> list[str]:
    if selected is None:
        return [spec.key for spec in iter_worker_specs()]

    if isinstance(selected, str):
        raw_parts = [part.strip() for part in selected.split(",") if part.strip()]
    else:
        raw_parts = [str(part).strip() for part in selected if str(part).strip()]

    if not raw_parts or raw_parts == ["all"] or "all" in raw_parts:
        return [spec.key for spec in iter_worker_specs()]

    allowed = worker_name_set()
    invalid = [name for name in raw_parts if name not in allowed]
    if invalid:
        raise ValueError(f"Unknown worker role(s): {', '.join(sorted(invalid))}")

    deduped: list[str] = []
    seen: set[str] = set()
    for name in raw_parts:
        if name in seen:
            continue
        seen.add(name)
        deduped.append(name)
    return deduped


def build_workers(
    *, selected: str | Sequence[str] | None = None, include_disabled: bool = False
) -> list[tuple[str, ManagedWorker]]:
    wanted = set(normalize_worker_selection(selected))
    workers: list[tuple[str, ManagedWorker]] = []
    for spec in iter_worker_specs():
        if spec.key not in wanted:
            continue
        if not include_disabled and not spec.enabled():
            logger.info("Skipping disabled worker role '%s'", spec.key)
            continue
        workers.append((spec.key, spec.factory()))
    return workers


async def start_workers(workers: Sequence[tuple[str, ManagedWorker]]) -> None:
    for name, worker in workers:
        await worker.start()
        set_background_worker_active(worker=name, running=True)
        logger.info("Started worker role '%s'", name)


async def stop_workers(workers: Sequence[tuple[str, ManagedWorker]]) -> None:
    for name, worker in reversed(list(workers)):
        try:
            await worker.stop()
        finally:
            set_background_worker_active(worker=name, running=False)
        logger.info("Stopped worker role '%s'", name)


def record_worker_cycle(
    worker: str, *, processed: bool | None = None, outcome: str | None = None
) -> None:
    resolved_outcome = outcome
    if resolved_outcome is None:
        resolved_outcome = "processed" if processed else "idle"
    record_background_worker_cycle(worker=worker, outcome=resolved_outcome)


async def wait_for_next_cycle(stop_event: asyncio.Event, *, poll_seconds: int | float) -> bool:
    delay = max(0.1, float(poll_seconds))
    jitter = max(0.0, float(settings.worker_poll_jitter_seconds))
    if jitter > 0:
        delay += random.uniform(0.0, jitter)
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=delay)
        return True
    except asyncio.TimeoutError:
        return False


async def run_worker_process(selected: str | Sequence[str] | None = None) -> int:
    configure_runtime_logging()
    bootstrap_runtime_state()
    workers = build_workers(selected=selected)
    if not workers:
        logger.warning("No enabled worker roles selected; exiting.")
        return 0

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    await start_workers(workers)
    try:
        await stop_event.wait()
    finally:
        await stop_workers(workers)
    return 0


def build_worker_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Baseliner background worker roles.")
    parser.add_argument(
        "--workers",
        default="all",
        help="Comma-separated worker roles to run. Use 'all' to run every enabled role.",
    )
    parser.add_argument(
        "--list-workers",
        action="store_true",
        help="Print available worker role keys and exit.",
    )
    return parser
