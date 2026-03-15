from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AgentRelease,
    AgentReleaseRollout,
    AgentReleaseRolloutTarget,
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroupMembership,
)
from baseliner_server.services.device_commands import append_command_event

logger = logging.getLogger(__name__)


def _refresh_target_status_from_command(
    target: AgentReleaseRolloutTarget, cmd: DeviceCommand
) -> None:
    if cmd.status == DeviceCommandStatus.succeeded:
        target.status = "succeeded"
        target.last_error = None
        return
    if cmd.status in {
        DeviceCommandStatus.failed,
        DeviceCommandStatus.expired,
        DeviceCommandStatus.canceled,
    }:
        target.attempts = int(target.attempts or 0) + 1
        target.last_error = cmd.error or f"command status={cmd.status.value}"
        target.command_id = None
        target.status = "pending"


def _recompute_rollout_summary(db: Session, rollout: AgentReleaseRollout) -> dict[str, Any]:
    counts = {
        "total": 0,
        "pending": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
    }
    rows = db.scalars(
        select(AgentReleaseRolloutTarget).where(
            AgentReleaseRolloutTarget.rollout_id == rollout.id,
            AgentReleaseRolloutTarget.tenant_id == rollout.tenant_id,
        )
    ).all()
    counts["total"] = len(rows)
    max_attempts = int((rollout.strategy_json or {}).get("max_attempts") or 1)

    for row in rows:
        status = str(row.status or "pending")
        if status == "succeeded":
            counts["succeeded"] += 1
            continue
        if status in {"leased", "running"}:
            counts["running"] += 1
            continue
        if int(row.attempts or 0) >= max_attempts:
            row.status = "failed"
            counts["failed"] += 1
            continue
        if status == "failed":
            counts["failed"] += 1
        else:
            counts["pending"] += 1

    rollout.summary_json = counts
    if counts["total"] > 0 and counts["succeeded"] == counts["total"]:
        rollout.status = "completed"
        rollout.ended_at = utcnow()
    elif counts["failed"] > 0 and (counts["failed"] + counts["succeeded"]) == counts["total"]:
        rollout.status = "failed"
        rollout.ended_at = utcnow()
    elif rollout.status in {"pending", "running"}:
        rollout.status = "running"
        if rollout.started_at is None:
            rollout.started_at = utcnow()
    return counts


def _select_rollouts_for_processing(db: Session, *, limit: int) -> list[AgentReleaseRollout]:
    now = utcnow()
    return db.scalars(
        select(AgentReleaseRollout)
        .where(
            AgentReleaseRollout.status.in_(["pending", "running"]),
            or_(
                AgentReleaseRollout.next_wave_at.is_(None), AgentReleaseRollout.next_wave_at <= now
            ),
        )
        .order_by(AgentReleaseRollout.created_at.asc())
        .limit(limit)
    ).all()


def _lease_target_commands(db: Session, rollout: AgentReleaseRollout, release: AgentRelease) -> int:
    strategy = rollout.strategy_json or {}
    max_parallel = max(1, int(strategy.get("max_parallel") or 25))
    max_attempts = max(1, int(strategy.get("max_attempts") or 2))

    in_progress = int(
        db.scalar(
            select(func.count())
            .select_from(AgentReleaseRolloutTarget)
            .where(
                AgentReleaseRolloutTarget.rollout_id == rollout.id,
                AgentReleaseRolloutTarget.tenant_id == rollout.tenant_id,
                AgentReleaseRolloutTarget.status.in_(["leased", "running"]),
            )
        )
        or 0
    )
    available_slots = max(0, max_parallel - in_progress)
    if available_slots <= 0:
        return 0

    candidates = db.scalars(
        select(AgentReleaseRolloutTarget)
        .where(
            AgentReleaseRolloutTarget.rollout_id == rollout.id,
            AgentReleaseRolloutTarget.tenant_id == rollout.tenant_id,
            AgentReleaseRolloutTarget.status == "pending",
            AgentReleaseRolloutTarget.attempts < max_attempts,
        )
        .order_by(AgentReleaseRolloutTarget.wave.asc(), AgentReleaseRolloutTarget.created_at.asc())
        .limit(available_slots)
    ).all()

    queued = 0
    for target in candidates:
        cmd = DeviceCommand(
            tenant_id=rollout.tenant_id,
            device_id=target.device_id,
            type=DeviceCommandType.agent_update,
            payload={
                "source": "agent_rollout",
                "rollout_id": str(rollout.id),
                "release_id": str(release.id),
                "version": release.version,
                "download_url": release.artifact_storage_key,
                "sha256": release.sha256,
                "installer_kind": release.installer_kind,
                "install_args": [],
                "timeout_seconds": 900,
            },
            priority=40,
            status=DeviceCommandStatus.pending,
            created_at=utcnow(),
            expires_at=utcnow() + timedelta(hours=2),
        )
        db.add(cmd)
        db.flush()
        append_command_event(
            db,
            tenant_id=rollout.tenant_id,
            command_id=cmd.id,
            device_id=target.device_id,
            phase="enqueue",
            level="info",
            message="Command created (agent_update).",
            data={
                "source": "agent_rollout",
                "rollout_id": str(rollout.id),
                "release_id": str(release.id),
                "version": release.version,
            },
        )

        target.command_id = cmd.id
        target.status = "leased"
        target.updated_at = utcnow()
        queued += 1

    return queued


def process_agent_rollout_batch(db: Session, *, max_rollouts: int = 10) -> int:
    processed = 0
    rollouts = _select_rollouts_for_processing(db, limit=max_rollouts)
    now = utcnow()

    for rollout in rollouts:
        if rollout.status not in {"pending", "running"}:
            continue

        release = db.get(AgentRelease, rollout.release_id)
        if release is None or release.tenant_id != rollout.tenant_id or not bool(release.active):
            rollout.status = "failed"
            rollout.pause_reason = "release_missing_or_inactive"
            rollout.ended_at = now
            processed += 1
            continue

        targets = db.scalars(
            select(AgentReleaseRolloutTarget).where(
                AgentReleaseRolloutTarget.rollout_id == rollout.id,
                AgentReleaseRolloutTarget.tenant_id == rollout.tenant_id,
            )
        ).all()

        for target in targets:
            if not target.command_id:
                continue
            cmd = db.get(DeviceCommand, target.command_id)
            if cmd is None:
                target.command_id = None
                target.status = "pending"
                continue
            if cmd.status in {DeviceCommandStatus.pending, DeviceCommandStatus.leased}:
                target.status = "running" if cmd.status == DeviceCommandStatus.leased else "leased"
                continue
            _refresh_target_status_from_command(target, cmd)

        _lease_target_commands(db, rollout, release)
        _recompute_rollout_summary(db, rollout)
        processed += 1

    if processed:
        db.commit()
    return processed


def resolve_rollout_device_ids(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    device_ids: list[uuid.UUID],
    group_ids: list[uuid.UUID],
) -> list[uuid.UUID]:
    out: set[uuid.UUID] = set(device_ids)

    if group_ids:
        group_rows = db.scalars(
            select(DeviceGroupMembership.device_id)
            .where(
                DeviceGroupMembership.tenant_id == tenant_id,
                DeviceGroupMembership.group_id.in_(group_ids),
                DeviceGroupMembership.matched.is_(True),
            )
            .distinct()
        ).all()
        out.update(group_rows)

    if not out:
        return []

    active_rows = db.scalars(
        select(Device.id).where(
            Device.tenant_id == tenant_id,
            Device.id.in_(list(out)),
        )
    ).all()
    return sorted(set(active_rows), key=lambda item: str(item))
