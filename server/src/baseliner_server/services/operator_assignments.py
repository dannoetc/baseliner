from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.db.models import TenantMembership, User


def list_tenant_member_identities(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_ids: set[str] | None = None,
) -> dict[str, dict[str, str | None]]:
    stmt = (
        select(TenantMembership, User)
        .join(User, User.id == TenantMembership.user_id)
        .where(TenantMembership.tenant_id == tenant_id)
    )
    rows = db.execute(stmt).all()
    identities: dict[str, dict[str, str | None]] = {}
    for membership, user in rows:
        user_id = str(membership.user_id)
        if user_ids is not None and user_id not in user_ids:
            continue
        identities[user_id] = {
            "user_id": user_id,
            "display_name": user.display_name,
            "email": user.email,
        }
    return identities


def require_tenant_member_identity(
    db: Session, *, tenant_id: uuid.UUID, assignee_user_id: str
) -> dict[str, str | None]:
    try:
        assignee_uuid = uuid.UUID(str(assignee_user_id))
    except Exception as exc:
        raise ValueError("assignee_user_id must be a valid UUID") from exc

    row = db.execute(
        select(TenantMembership, User)
        .join(User, User.id == TenantMembership.user_id)
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == assignee_uuid,
        )
    ).first()
    if row is None:
        raise LookupError("assignee_user_id must belong to an active tenant member")
    membership, user = row
    return {
        "user_id": str(membership.user_id),
        "display_name": user.display_name,
        "email": user.email,
    }


def annotate_workflow_assignee(
    workflow: dict[str, Any],
    *,
    identities: dict[str, dict[str, str | None]],
) -> dict[str, Any]:
    out = dict(workflow)
    assignee_user_id = str(out.get("assignee") or "").strip() or None
    identity = identities.get(assignee_user_id or "")
    assignee_display_name = identity.get("display_name") if identity else None
    assignee_email = identity.get("email") if identity else None
    out["assignee_user_id"] = assignee_user_id
    out["assignee_display_name"] = assignee_display_name
    out["assignee_email"] = assignee_email
    out["assignee"] = assignee_display_name or assignee_email or assignee_user_id
    return out
