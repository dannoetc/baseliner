from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import asc, or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.time import utcnow
from baseliner_server.db.models import DeviceGroup, DeviceGroupMembershipMode
from baseliner_server.dynamic_groups.services import recompute_group

logger = logging.getLogger(__name__)


def recompute_due_dynamic_groups(
    db: Session,
    *,
    max_groups: int,
    stale_after_seconds: int,
) -> dict[str, int]:
    now = utcnow()
    stale_cutoff = now - timedelta(seconds=max(60, int(stale_after_seconds)))
    due_groups = db.scalars(
        select(DeviceGroup)
        .where(
            DeviceGroup.membership_mode == DeviceGroupMembershipMode.dynamic,
            DeviceGroup.active.is_(True),
            or_(
                DeviceGroup.last_evaluated_at.is_(None),
                DeviceGroup.last_evaluated_at < stale_cutoff,
            ),
        )
        .order_by(DeviceGroup.last_evaluated_at.asc().nullsfirst(), asc(DeviceGroup.updated_at))
        .limit(max(1, int(max_groups)))
    ).all()

    processed = 0
    failed = 0
    matched_total = 0

    for group in due_groups:
        try:
            matched_total += int(recompute_group(db, group))
            processed += 1
        except Exception:
            db.rollback()
            failed += 1
            logger.exception(
                "dynamic_group_recompute_failed",
                extra={"group_id": str(group.id), "tenant_id": str(group.tenant_id)},
            )

    return {
        "processed": processed,
        "failed": failed,
        "matched_total": matched_total,
    }
