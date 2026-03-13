from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from baseliner_server.core.time import utcnow
from baseliner_server.db.models import PolicyDependencyRef

SCRIPT_ITEM_DEPENDENCY = "script_item"
SOFTWARE_ITEM_DEPENDENCY = "software_item"
_SCRIPT_REF_KEYS = (
    "pre_install_ref",
    "post_install_ref",
    "detect_ref",
    "remediate_ref",
    "uninstall_ref",
)


def _normalize_dependency_id(value: Any) -> str | None:
    raw = str(value or "").strip().lower()
    return raw or None


def policy_dependency_index_available(db: Session) -> bool:
    try:
        return inspect(db.connection()).has_table("policy_dependency_refs")
    except Exception:
        return False


def extract_policy_dependency_refs(document: dict[str, Any] | None) -> list[tuple[str, str]]:
    if not isinstance(document, dict):
        return []
    resources = document.get("resources")
    if not isinstance(resources, list):
        return []

    refs: set[tuple[str, str]] = set()
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        if str(resource.get("type") or "").strip().lower() == "software.library_item":
            software_id = _normalize_dependency_id(resource.get("id"))
            if software_id:
                refs.add((SOFTWARE_ITEM_DEPENDENCY, software_id))
        for key in _SCRIPT_REF_KEYS:
            ref = resource.get(key)
            if not isinstance(ref, dict):
                continue
            script_id = _normalize_dependency_id(ref.get("id"))
            if script_id:
                refs.add((SCRIPT_ITEM_DEPENDENCY, script_id))
    return sorted(refs)


def sync_policy_dependency_refs(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    policy_id: uuid.UUID,
    document: dict[str, Any] | None,
) -> None:
    if not policy_dependency_index_available(db):
        return
    db.execute(
        delete(PolicyDependencyRef).where(
            PolicyDependencyRef.tenant_id == tenant_id,
            PolicyDependencyRef.policy_id == policy_id,
        )
    )
    now = utcnow()
    for dependency_type, dependency_id in extract_policy_dependency_refs(document):
        db.add(
            PolicyDependencyRef(
                tenant_id=tenant_id,
                policy_id=policy_id,
                dependency_type=dependency_type,
                dependency_id=dependency_id,
                created_at=now,
            )
        )
    db.flush()


def policy_ids_for_dependency(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    dependency_type: str,
    dependency_id: uuid.UUID | str,
) -> list[uuid.UUID] | None:
    if not policy_dependency_index_available(db):
        return None
    normalized_id = _normalize_dependency_id(dependency_id)
    if not normalized_id:
        return []
    return list(
        db.scalars(
            select(PolicyDependencyRef.policy_id).where(
                PolicyDependencyRef.tenant_id == tenant_id,
                PolicyDependencyRef.dependency_type == dependency_type,
                PolicyDependencyRef.dependency_id == normalized_id,
            )
        ).all()
    )
