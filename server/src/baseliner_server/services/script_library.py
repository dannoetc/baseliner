from __future__ import annotations

import hashlib
import uuid
from typing import Any, cast

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibraryVersion,
    ScriptVersionStatus,
)


def script_sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _raw_session(db: Any) -> Session:
    """Return an unscoped Session (bypass tenant scoping wrappers)."""
    raw = getattr(db, "db", None)
    if raw is not None and hasattr(raw, "execute"):
        return cast(Session, raw)
    return cast(Session, db)


def resolve_visible_script_library_item(
    db: Any, *, tenant_id: uuid.UUID, item_id: uuid.UUID, include_inactive: bool = False
) -> ScriptLibraryItem | None:
    stmt = select(ScriptLibraryItem).where(
        ScriptLibraryItem.id == item_id,
        or_(
            ScriptLibraryItem.scope == ScriptLibraryScope.global_,
            and_(
                ScriptLibraryItem.scope == ScriptLibraryScope.local,
                ScriptLibraryItem.tenant_id == tenant_id,
            ),
        ),
    )
    if not include_inactive:
        stmt = stmt.where(ScriptLibraryItem.active.is_(True))
    session = _raw_session(db)
    return session.scalar(stmt)


def resolved_script_content(item: ScriptLibraryItem) -> tuple[str, str, str | None]:
    version = item.latest_published_version
    if version is not None:
        return version.content, version.content_sha256, str(version.id)
    return item.body, (item.sha256 or script_sha256(item.body)), None


def latest_published_version_for_item(db: Any, item_id: uuid.UUID) -> ScriptLibraryVersion | None:
    session = _raw_session(db)
    return session.scalar(
        select(ScriptLibraryVersion)
        .where(
            ScriptLibraryVersion.script_item_id == item_id,
            ScriptLibraryVersion.status == ScriptVersionStatus.published,
        )
        .order_by(ScriptLibraryVersion.created_at.desc())
        .limit(1)
    )


def validate_policy_script_library_refs(
    db: Any, *, tenant_id: uuid.UUID, document: dict[str, Any]
) -> tuple[list[dict[str, str]], list[str]]:
    errors: list[dict[str, str]] = []
    warnings: list[str] = []

    resources = document.get("resources")
    if not isinstance(resources, list):
        return errors, warnings

    for idx, res in enumerate(resources):
        if not isinstance(res, dict):
            continue
        rtype = str(res.get("type") or "").strip().lower()
        if rtype != "winget.package":
            continue

        def _validate_ref(key: str, expected_kind: str) -> None:
            ref = res.get(key)
            if not isinstance(ref, dict):
                return
            path_prefix = f"resources[{idx}].{key}"
            rid = ref.get("id")
            if not isinstance(rid, str) or not rid.strip():
                errors.append({"path": f"{path_prefix}.id", "message": "id is required"})
                return
            try:
                ref_id = uuid.UUID(rid)
            except Exception:
                errors.append({"path": f"{path_prefix}.id", "message": "id must be a UUID"})
                return

            kind_val = str(ref.get("kind") or "").strip().lower()
            if kind_val and kind_val != expected_kind:
                errors.append(
                    {"path": f"{path_prefix}.kind", "message": f"kind must be '{expected_kind}'"}
                )

            item = resolve_visible_script_library_item(
                db, tenant_id=tenant_id, item_id=ref_id, include_inactive=False
            )
            if item is None:
                errors.append(
                    {
                        "path": f"{path_prefix}.id",
                        "message": "script library item not found (or not visible/active)",
                    }
                )
                return

            expected_sha = ref.get("sha256")
            expected_sha_str = str(expected_sha).strip() if expected_sha else ""
            _, actual_sha, _ = resolved_script_content(item)
            if expected_sha_str and expected_sha_str != actual_sha:
                errors.append(
                    {"path": f"{path_prefix}.sha256", "message": "sha256 mismatch for script body"}
                )

            if (item.language or "").lower() != "powershell":
                errors.append(
                    {
                        "path": f"{path_prefix}.language",
                        "message": "script library item must be PowerShell",
                    }
                )

        _validate_ref("pre_install_ref", "pre_install")
        _validate_ref("post_install_ref", "post_install")

    return errors, warnings
