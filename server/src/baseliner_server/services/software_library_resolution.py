from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, cast

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareLibraryVersion,
    SoftwareSourceType,
    SoftwareVersionStatus,
)
from baseliner_server.services.script_library import (
    resolve_visible_script_library_item,
    resolved_script_content,
)


def canonicalize_definition(definition: dict[str, Any]) -> str:
    return json.dumps(definition, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def definition_sha256(definition: dict[str, Any]) -> str:
    return hashlib.sha256(canonicalize_definition(definition).encode("utf-8")).hexdigest()


def item_to_definition(item: SoftwareLibraryItem) -> dict[str, Any]:
    if item.source_type == SoftwareSourceType.winget:
        version_mode = "exact" if item.winget_version else "latest"
        return {
            "install_method": "winget",
            "winget": {
                "package_id": item.winget_id,
                "source": item.winget_source,
                "desired_version_mode": version_mode,
                "desired_version": item.winget_version,
                "install_scope": "machine",
                "extra_install_args": None,
                "allow_prerelease": False,
            },
            "detection": {"mode": "winget", "expected_package_id": item.winget_id},
            "remediation": {"auto_update": True, "allow_downgrade": False},
            "scripts": {
                "pre_install_script_id": str(item.pre_install_script_id)
                if item.pre_install_script_id
                else None,
                "post_install_script_id": str(item.post_install_script_id)
                if item.post_install_script_id
                else None,
            },
        }
    return {
        "install_method": "powershell",
        "powershell": {
            "detect_script": item.detect_script,
            "install_script": item.ps_script,
            "uninstall_script": item.ps_uninstall_script,
        },
        "remediation": {"auto_update": True},
    }


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _raw_session(db: Any) -> Session:
    raw = getattr(db, "db", None)
    if raw is not None and hasattr(raw, "scalar") and hasattr(raw, "execute"):
        return cast(Session, raw)
    return cast(Session, db)


def resolve_visible_software_library_item(
    db: Any, *, tenant_id: uuid.UUID, item_id: uuid.UUID
) -> SoftwareLibraryItem | None:
    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.id == item_id,
        SoftwareLibraryItem.active.is_(True),
        or_(
            SoftwareLibraryItem.scope == SoftwareLibraryScope.global_,
            and_(
                SoftwareLibraryItem.scope.in_(
                    [SoftwareLibraryScope.local, SoftwareLibraryScope.tenant]
                ),
                SoftwareLibraryItem.tenant_id == tenant_id,
            ),
        ),
    )
    session = _raw_session(db)
    return session.scalar(stmt)


def resolved_software_definition(
    db: Any,
    *,
    item: SoftwareLibraryItem,
    version_ref: str | None = None,
) -> tuple[dict[str, Any], str, str]:
    session = _raw_session(db)
    version: SoftwareLibraryVersion | None = None
    if version_ref and version_ref != "latest":
        try:
            version_id = uuid.UUID(str(version_ref))
        except Exception as exc:
            raise ValueError("invalid version_ref") from exc
        version = session.get(SoftwareLibraryVersion, version_id)
        if version is None or version.software_item_id != item.id:
            raise ValueError("software version not found")
        if version.status != SoftwareVersionStatus.published:
            raise ValueError("software version must be published")
    else:
        version = item.latest_published_version

    if version is not None:
        return version.definition_json, version.definition_sha256, str(version.id)

    definition = item_to_definition(item)
    return definition, definition_sha256(definition), str(item.id)


def latest_published_version_for_software(
    db: Any, item_id: uuid.UUID
) -> SoftwareLibraryVersion | None:
    session = _raw_session(db)
    return session.scalar(
        select(SoftwareLibraryVersion)
        .where(
            SoftwareLibraryVersion.software_item_id == item_id,
            SoftwareLibraryVersion.status == SoftwareVersionStatus.published,
        )
        .order_by(SoftwareLibraryVersion.created_at.desc())
        .limit(1)
    )


def validate_policy_software_library_refs(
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

        version_ref = res.get("version_ref")
        if isinstance(version_ref, str) and version_ref.strip() and version_ref != "latest":
            try:
                resolved_software_definition(db, item=item, version_ref=version_ref)
            except ValueError as exc:
                errors.append({"path": f"{path_prefix}.version_ref", "message": str(exc)})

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
                        f"{path_prefix}: powershell software library item has no detect_script; compilation will use a default"
                    )
            if item.latest_published_version is None:
                warnings.append(f"{path_prefix}: powershell item has no published version")

    return errors, warnings


def expand_software_library_resource(
    db: Any, *, tenant_id: uuid.UUID, resource: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[str]]:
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

    version_ref = resource.get("version_ref")
    version_ref_norm = (
        version_ref if isinstance(version_ref, str) and version_ref.strip() else "latest"
    )
    try:
        definition, definition_hash, software_version_id = resolved_software_definition(
            db, item=item, version_ref=version_ref_norm
        )
    except ValueError as exc:
        return [resource], None, [str(exc)]

    ensure = str(resource.get("ensure") or "present").strip().lower()
    if ensure not in ("present", "absent"):
        ensure = "present"

    if item.source_type == SoftwareSourceType.winget:
        winget = definition.get("winget") if isinstance(definition, dict) else None
        winget = winget if isinstance(winget, dict) else {}
        pkg_id = str(winget.get("package_id") or item.winget_id or "").strip()
        desired_mode = str(winget.get("desired_version_mode") or "latest")
        desired_version = winget.get("desired_version")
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
            "software_item_id": str(item.id),
            "software_version_id": software_version_id,
            "definition_sha256": definition_hash,
            "software_scope": item.scope.value,
        }
        source = winget.get("source") or item.winget_source
        if isinstance(source, str) and source.strip():
            expanded["source"] = source.strip()

        version_override = resource.get("version")
        if isinstance(version_override, str) and version_override.strip():
            expanded["version"] = version_override.strip()
        elif (
            desired_mode == "exact" and isinstance(desired_version, str) and desired_version.strip()
        ):
            expanded["version"] = desired_version.strip()
        elif item.winget_version:
            expanded["version"] = item.winget_version

        scripts = definition.get("scripts") if isinstance(definition, dict) else None
        scripts = scripts if isinstance(scripts, dict) else {}
        pre_id = scripts.get("pre_install_script_id") or item.pre_install_script_id
        post_id = scripts.get("post_install_script_id") or item.post_install_script_id
        try:
            pre_uuid = uuid.UUID(str(pre_id)) if pre_id else None
        except Exception:
            pre_uuid = None
        try:
            post_uuid = uuid.UUID(str(post_id)) if post_id else None
        except Exception:
            post_uuid = None

        pre_ref = _script_ref(pre_uuid, "pre_install")
        post_ref = _script_ref(post_uuid, "post_install")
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
                "software_version_id": software_version_id,
                "definition_sha256": definition_hash,
            },
        }
        if expansion_errors:
            return [resource], None, expansion_errors
        return [expanded], meta, []

    timeout = item.install_timeout_seconds or 600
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
        "software_item_id": str(item.id),
        "software_version_id": software_version_id,
        "definition_sha256": definition_hash,
        "software_scope": item.scope.value,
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
            "software_version_id": software_version_id,
            "definition_sha256": definition_hash,
        },
    }
    return [expanded_ps], meta, []
