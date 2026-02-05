from __future__ import annotations

import hashlib
import uuid
from typing import Any, cast

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import SoftwareLibraryItem, SoftwareLibraryScope, SoftwareSourceType
from baseliner_server.services.script_library import (
    resolve_visible_script_library_item,
    resolved_script_content,
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _raw_session(db: Any) -> Session:
    """Return an unscoped SQLAlchemy Session.

    TenantScopedSession automatically scopes SELECTs by tenant_id. Software library
    lookups must bypass that so global (tenant_id=NULL) items remain visible.
    """
    raw = getattr(db, "db", None)
    if raw is not None and hasattr(raw, "scalar") and hasattr(raw, "execute"):
        return cast(Session, raw)
    return cast(Session, db)


def resolve_visible_software_library_item(
    db: Any, *, tenant_id: uuid.UUID, item_id: uuid.UUID
) -> SoftwareLibraryItem | None:
    """Resolve a software library item visible to a given tenant.

    Visibility rules:
      - global items are visible to all tenants
      - tenant items are only visible to their tenant

    Inactive items are not considered visible.
    """

    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.id == item_id,
        SoftwareLibraryItem.active.is_(True),
        or_(
            SoftwareLibraryItem.scope == SoftwareLibraryScope.global_,
            and_(
                SoftwareLibraryItem.scope == SoftwareLibraryScope.tenant,
                SoftwareLibraryItem.tenant_id == tenant_id,
            ),
        ),
    )
    session = _raw_session(db)
    return session.scalar(stmt)


def validate_policy_software_library_refs(
    db: Any, *, tenant_id: uuid.UUID, document: dict[str, Any]
) -> tuple[list[dict[str, str]], list[str]]:
    """Validate software.library_item resources in a policy document.

    Returns:
      - errors: list of {path, message}
      - warnings: list of warning strings

    This is intentionally offline and safe (no execution / no network).
    """

    errors: list[dict[str, str]] = []
    warnings: list[str] = []

    resources = document.get("resources")
    if not isinstance(resources, list):
        return errors, warnings

    for idx, res in enumerate(resources):
        if not isinstance(res, dict):
            continue
        rtype = str(res.get("type") or "").strip().lower()
        if rtype != "software.library_item":
            continue

        rid = res.get("id")
        path_prefix = f"resources[{idx}]"

        if not isinstance(rid, str) or not rid.strip():
            errors.append({"path": f"{path_prefix}.id", "message": "id is required"})
            continue

        try:
            item_id = uuid.UUID(rid)
        except Exception:
            errors.append({"path": f"{path_prefix}.id", "message": "id must be a UUID"})
            continue

        item = resolve_visible_software_library_item(db, tenant_id=tenant_id, item_id=item_id)
        if item is None:
            errors.append(
                {
                    "path": f"{path_prefix}.id",
                    "message": "software library item not found (or not visible/active)",
                }
            )
            continue

        ensure = str(res.get("ensure") or "present").strip().lower()
        if ensure not in ("present", "absent"):
            errors.append(
                {
                    "path": f"{path_prefix}.ensure",
                    "message": "ensure must be 'present' or 'absent'",
                }
            )
            continue

        if item.source_type == SoftwareSourceType.powershell:
            if ensure == "absent":
                if not item.ps_uninstall_script:
                    errors.append(
                        {
                            "path": f"{path_prefix}.ensure",
                            "message": "ensure=absent requires an uninstall script for powershell software library items",
                        }
                    )
                if not item.detect_script:
                    errors.append(
                        {
                            "path": f"{path_prefix}.ensure",
                            "message": "ensure=absent requires a detect_script for powershell software library items",
                        }
                    )
            else:
                if not item.ps_script:
                    errors.append(
                        {
                            "path": f"{path_prefix}",
                            "message": "powershell software library item missing ps_script",
                        }
                    )
                if not item.detect_script:
                    warnings.append(
                        f"{path_prefix}: powershell software library item has no detect_script; compilation will use a default"  # noqa: E501
                    )

    return errors, warnings


def expand_software_library_resource(
    db: Any, *, tenant_id: uuid.UUID, resource: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    """Expand a single resource.

    If resource is not a software.library_item, returns it unchanged.

    Returns:
      - expanded_resources
      - expansion_meta (or None)
      - errors (strings)
    """

    rtype = str(resource.get("type") or "").strip().lower()
    if rtype != "software.library_item":
        return [resource], None, []

    rid = resource.get("id")
    if not isinstance(rid, str) or not rid.strip():
        return [resource], None, ["software.library_item missing id"]

    try:
        item_id = uuid.UUID(rid)
    except Exception:
        return [resource], None, ["software.library_item id must be UUID"]

    item = resolve_visible_software_library_item(db, tenant_id=tenant_id, item_id=item_id)
    if item is None:
        return [resource], None, ["software library item not found (or not visible/active)"]

    ensure = str(resource.get("ensure") or "present").strip().lower()
    if ensure not in ("present", "absent"):
        ensure = "present"

    if item.source_type == SoftwareSourceType.winget:
        pkg_id = (item.winget_id or "").strip()
        expansion_errors: list[str] = []

        def _script_ref(script_id: uuid.UUID | None, kind: str) -> dict[str, str] | None:
            if not script_id:
                return None
            script = resolve_visible_script_library_item(
                db, tenant_id=tenant_id, item_id=script_id, include_inactive=False
            )
            if script is None:
                expansion_errors.append(
                    f"script library item {script_id} not found (or not visible/active)"
                )
                return None
            _, sha, version_id = resolved_script_content(script)
            return {
                "id": str(script.id),
                "kind": kind,
                "sha256": sha,
                "script_version_id": version_id,
                "scope": getattr(script.scope, "value", script.scope),
            }

        expanded: dict[str, Any] = {
            "type": "winget.package",
            "id": pkg_id.lower() if pkg_id else str(item.id),
            "name": item.name,
            "package_id": pkg_id,
            "ensure": ensure,
        }
        if item.winget_source:
            expanded["source"] = item.winget_source

        # Allow per-resource override of version (while still permitting item-level pinning).
        version_override = resource.get("version")
        if isinstance(version_override, str) and version_override.strip():
            expanded["version"] = version_override.strip()
        elif item.winget_version:
            expanded["version"] = item.winget_version

        pre_ref = _script_ref(item.pre_install_script_id, "pre_install")
        post_ref = _script_ref(item.post_install_script_id, "post_install")
        if pre_ref:
            expanded["pre_install_ref"] = pre_ref
        if post_ref:
            expanded["post_install_ref"] = post_ref

        meta = {
            "from": {"type": "software.library_item", "id": str(item.id)},
            "to": [{"type": "winget.package", "package_id": pkg_id}],
            "item": {
                "id": str(item.id),
                "scope": item.scope.value,
                "source_type": item.source_type.value,
                "name": item.name,
                "winget_id": item.winget_id,
            },
        }
        if expansion_errors:
            return [resource], None, expansion_errors
        return [expanded], meta, []

    # PowerShell: compile into a standard script.powershell resource, but do not inline scripts.
    # The agent will fetch scripts on-demand using device auth.
    timeout = item.install_timeout_seconds or 600

    # Deterministic integrity: embed expected digests in the policy so the agent
    # can verify fetched script bodies.
    detect_script = item.detect_script or "exit 1"
    install_script = (item.ps_script or "").strip()
    uninstall_script = (item.ps_uninstall_script or "").strip()

    expanded_ps: dict[str, Any] = {
        "type": "script.powershell",
        "id": str(item.id),
        "name": item.name,
        "timeout_seconds": timeout,
        "detect_ref": {"id": str(item.id), "kind": "detect", "sha256": _sha256(detect_script)},
        "ensure": ensure,
    }

    if ensure == "absent":
        expanded_ps["remediate_ref"] = {
            "id": str(item.id),
            "kind": "uninstall",
            "sha256": _sha256(uninstall_script),
        }
    else:
        expanded_ps["remediate_ref"] = {
            "id": str(item.id),
            "kind": "install",
            "sha256": _sha256(install_script),
        }

    if uninstall_script:
        expanded_ps["uninstall_ref"] = {
            "id": str(item.id),
            "kind": "uninstall",
            "sha256": _sha256(uninstall_script),
        }

    meta = {
        "from": {"type": "software.library_item", "id": str(item.id)},
        "to": [{"type": "script.powershell", "id": str(item.id)}],
        "item": {
            "id": str(item.id),
            "scope": item.scope.value,
            "source_type": item.source_type.value,
            "name": item.name,
        },
    }
    return [expanded_ps], meta, []
