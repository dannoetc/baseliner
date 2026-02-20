from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, object_session, selectinload
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_db,
    get_principal,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.principals import AdminPrincipal, ServiceKeyPrincipal, UserPrincipal
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, TenantContext
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    Policy,
    ScriptLibraryScope,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareLibrarySupportTier,
    SoftwareLibraryVersion,
    SoftwareSourceType,
    SoftwareVersionStatus,
)
from baseliner_server.schemas.software_library import (
    SoftwareLibraryCloneRequest,
    SoftwareLibraryItemDetail,
    SoftwareLibraryItemResponse,
    SoftwareLibraryItemsListResponse,
    SoftwareLibraryItemSummary,
    SoftwareLibrarySetLatestRequest,
    SoftwareLibraryValidateResponse,
    SoftwareLibraryValidationResult,
    SoftwareLibraryVersionResponse,
    SoftwareLibraryVersionsListResponse,
    SoftwareLibraryVersionSummary,
    SoftwareVersionCreateRequest,
    SoftwareVersionPublishResponse,
    SoftwareWhereUsedPolicyRef,
    SoftwareWhereUsedResponse,
    UpsertSoftwareLibraryItemRequest,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.script_library import resolve_visible_script_library_item
from baseliner_server.services.software_library_resolution import (
    definition_sha256,
    item_to_definition,
    latest_published_version_for_software,
)

from ._common import (
    _audit_actor,
    _get_tenant_or_404_with_service_scope,
    _invalidate_policies_for_software_item,
)

router = APIRouter(tags=["admin"])


# ---------------------------------------------------------------------------
# Software library (global catalog + tenant items)
# ---------------------------------------------------------------------------

_SOFTWARE_SCRIPT_MAX_BYTES = 64 * 1024


def _script_size_ok(script: str) -> bool:
    try:
        return len(script.encode("utf-8")) <= _SOFTWARE_SCRIPT_MAX_BYTES
    except Exception:
        return False


def _detect_secret_warnings(script: str) -> list[str]:
    # Heuristic warnings only (do NOT block; avoid false positives).
    s = script.lower()
    warnings: list[str] = []
    if "password" in s or "apikey" in s or "api_key" in s or "clientsecret" in s:
        warnings.append("Script may contain secrets; avoid embedding credentials.")
    if "bearer " in s or "authorization" in s:
        warnings.append("Script may contain tokens/Authorization headers; avoid embedding secrets.")
    if "invoke-expression" in s or "iex" in s:
        warnings.append("Script uses Invoke-Expression (IEX); prefer safer invocation patterns.")
    return warnings


def _validate_and_normalize_payload(
    payload: UpsertSoftwareLibraryItemRequest,
    *,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    scope: SoftwareLibraryScope | None = None,
) -> tuple[dict, SoftwareLibraryValidationResult]:
    errors: list[str] = []
    warnings: list[str] = []

    name = (payload.name or "").strip()
    if not name:
        errors.append("name is required")

    if payload.install_timeout_seconds is not None and payload.install_timeout_seconds <= 0:
        errors.append("install_timeout_seconds must be positive")

    source_type = str(payload.source_type)

    data: dict = {
        "name": name,
        "publisher": (payload.publisher or "").strip() or None,
        "description": payload.description,
        "category": (payload.category or "").strip() or None,
        "source_type": source_type,
        "winget_id": (payload.winget_id or "").strip() or None,
        "winget_source": (payload.winget_source or "").strip() or None,
        "winget_version": (payload.winget_version or "").strip() or None,
        "ps_script": payload.ps_script,
        "ps_uninstall_script": payload.ps_uninstall_script,
        "detect_script": payload.detect_script,
        "install_timeout_seconds": payload.install_timeout_seconds,
        "active": bool(payload.active),
        "pre_install_script_id": payload.pre_install_script_id,
        "post_install_script_id": payload.post_install_script_id,
    }

    normalized_tenant_id = tenant_id
    if normalized_tenant_id is None:
        normalized_tenant_id = DEFAULT_TENANT_ID

    def _normalize_script_id(raw: str | None, field: str) -> uuid.UUID | None:
        if raw is None:
            return None
        try:
            return uuid.UUID(str(raw))
        except Exception:
            errors.append(f"{field} must be a UUID when provided")
            return None

    pre_script_id = _normalize_script_id(payload.pre_install_script_id, "pre_install_script_id")
    post_script_id = _normalize_script_id(payload.post_install_script_id, "post_install_script_id")
    data["pre_install_script_id"] = pre_script_id
    data["post_install_script_id"] = post_script_id

    if source_type == "winget":
        if not data["winget_id"]:
            errors.append("winget_id is required for source_type=winget")
        if data.get("ps_script"):
            errors.append("ps_script must be empty for source_type=winget")
        # Default winget source if unset.
        if not data.get("winget_source"):
            data["winget_source"] = "winget"
        if db is not None and normalized_tenant_id is not None:

            def _validate_script_ref(field: str, script_id: uuid.UUID | None) -> None:
                if script_id is None:
                    return
                script = resolve_visible_script_library_item(
                    db, tenant_id=normalized_tenant_id, item_id=script_id, include_inactive=False
                )
                if script is None:
                    errors.append(f"{field} not found (or not visible/active)")
                    return
                if (script.language or "").lower() != "powershell":
                    errors.append(f"{field} must reference a PowerShell script")
                if (
                    scope == SoftwareLibraryScope.global_
                    and script.scope != ScriptLibraryScope.global_
                ):
                    errors.append(f"{field} must reference a global script for global items")

            _validate_script_ref("pre_install_script_id", pre_script_id)
            _validate_script_ref("post_install_script_id", post_script_id)

    elif source_type == "powershell":
        if not data.get("ps_script"):
            errors.append("ps_script is required for source_type=powershell")
        if data.get("winget_id"):
            errors.append("winget_id must be empty for source_type=powershell")
        if data.get("winget_source") or data.get("winget_version"):
            errors.append("winget_* fields must be empty for source_type=powershell")
        if data.get("ps_script") and not _script_size_ok(str(data["ps_script"])):
            errors.append("ps_script exceeds maximum allowed size")
        if data.get("ps_uninstall_script") and not _script_size_ok(
            str(data["ps_uninstall_script"])
        ):
            errors.append("ps_uninstall_script exceeds maximum allowed size")
        if data.get("detect_script") and not _script_size_ok(str(data["detect_script"])):
            errors.append("detect_script exceeds maximum allowed size")

        if data.get("ps_script"):
            warnings.extend(_detect_secret_warnings(str(data["ps_script"])))
        if not data.get("detect_script"):
            warnings.append(
                "detect_script is recommended for powershell items (future enforcement)"
            )
        if pre_script_id or post_script_id:
            errors.append("pre/post install scripts are only supported for winget items")

    else:
        errors.append("Invalid source_type")

    return data, SoftwareLibraryValidationResult(ok=not errors, errors=errors, warnings=warnings)


def _parse_source_type_param(val: str) -> SoftwareSourceType:
    try:
        return SoftwareSourceType(val)
    except Exception as e:
        raise HTTPException(status_code=422, detail="Invalid source_type") from e


def _software_version_summary(row: SoftwareLibraryVersion) -> SoftwareLibraryVersionSummary:
    status_val = getattr(row.status, "value", row.status)
    feed_channel_val = getattr(row.feed_channel, "value", row.feed_channel)
    return SoftwareLibraryVersionSummary(
        id=str(row.id),
        software_item_id=str(row.software_item_id),
        status=str(status_val),
        feed_channel=str(feed_channel_val),
        schema_version=int(row.schema_version),
        definition_sha256=row.definition_sha256,
        message=row.message,
        created_at=row.created_at,
        created_by=row.created_by,
    )


def _software_item_summary(row: SoftwareLibraryItem) -> SoftwareLibraryItemSummary:
    scope_val = getattr(row.scope, "value", row.scope)
    if scope_val == "tenant":
        scope_val = "local"
    source_val = getattr(row.source_type, "value", row.source_type)
    latest = row.latest_published_version

    upstream_latest_version_id: str | None = None
    upstream_has_updates = False
    diverged_from_origin = False
    sess = object_session(row)
    if row.origin_item_id and sess is not None:
        upstream = latest_published_version_for_software(sess, row.origin_item_id)
        if upstream is not None:
            upstream_latest_version_id = str(upstream.id)
            upstream_has_updates = (
                str(upstream.id) != str(row.origin_version_id) if row.origin_version_id else True
            )
        if row.origin_version is not None and latest is not None:
            diverged_from_origin = latest.definition_sha256 != row.origin_version.definition_sha256

    support_val = getattr(row.support_tier, "value", row.support_tier)

    return SoftwareLibraryItemSummary(
        id=str(row.id),
        scope=str(scope_val),
        tenant_id=str(row.tenant_id) if row.tenant_id else None,
        name=row.name,
        publisher=row.publisher,
        description=row.description,
        category=row.category,
        source_type=str(source_val),
        winget_id=row.winget_id,
        winget_source=row.winget_source,
        winget_version=row.winget_version,
        support_tier=str(support_val),
        origin_item_id=str(row.origin_item_id) if row.origin_item_id else None,
        origin_version_id=str(row.origin_version_id) if row.origin_version_id else None,
        latest_published_version_id=str(row.latest_published_version_id)
        if row.latest_published_version_id
        else None,
        latest_published_version=_software_version_summary(latest) if latest is not None else None,
        upstream_latest_version_id=upstream_latest_version_id,
        upstream_has_updates=upstream_has_updates,
        diverged_from_origin=diverged_from_origin,
        install_timeout_seconds=row.install_timeout_seconds,
        last_validated_at=row.last_validated_at,
        last_validation_error=row.last_validation_error,
        active=bool(row.active),
        deprecated=bool(getattr(row, "deprecated", False)),
        created_at=row.created_at,
        updated_at=row.updated_at,
        pre_install_script_id=str(row.pre_install_script_id) if row.pre_install_script_id else None,
        post_install_script_id=str(row.post_install_script_id)
        if row.post_install_script_id
        else None,
    )


def _software_item_detail(row: SoftwareLibraryItem) -> SoftwareLibraryItemDetail:
    base = _software_item_summary(row).model_dump()
    latest = row.latest_published_version
    base.update(
        {
            "description": row.description,
            "ps_script": row.ps_script,
            "ps_uninstall_script": row.ps_uninstall_script,
            "detect_script": row.detect_script,
            "definition_json": latest.definition_json
            if latest is not None
            else item_to_definition(row),
            "definition_sha256": latest.definition_sha256
            if latest is not None
            else definition_sha256(item_to_definition(row)),
            "created_by_actor_type": row.created_by_actor_type,
            "created_by_actor_id": row.created_by_actor_id,
        }
    )
    return SoftwareLibraryItemDetail(**base)


def _set_validation_fields(
    row: SoftwareLibraryItem, result: SoftwareLibraryValidationResult
) -> None:
    row.last_validated_at = utcnow()
    row.last_validation_error = None
    if result.errors:
        row.last_validation_error = "; ".join(result.errors)


def _assert_software_visibility(row: SoftwareLibraryItem, tenant: TenantContext) -> None:
    if row.scope == SoftwareLibraryScope.global_:
        return
    if row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")


def _software_where_used(
    db: Session, tenant_id: uuid.UUID, item_id: uuid.UUID
) -> list[SoftwareWhereUsedPolicyRef]:
    refs: list[SoftwareWhereUsedPolicyRef] = []
    policies = db.scalars(select(Policy).where(Policy.tenant_id == tenant_id)).all()
    for pol in policies:
        doc = pol.document or {}
        resources = doc.get("resources") if isinstance(doc, dict) else None
        if not isinstance(resources, list):
            continue
        for res in resources:
            if (
                not isinstance(res, dict)
                or str(res.get("type") or "").lower() != "software.library_item"
            ):
                continue
            rid = str(res.get("id") or "")
            if rid != str(item_id):
                continue
            vref = res.get("version_ref")
            pinned = isinstance(vref, str) and vref and vref != "latest"
            refs.append(
                SoftwareWhereUsedPolicyRef(
                    policy_id=str(pol.id),
                    policy_name=pol.name,
                    reference_type="pinned" if pinned else "latest",
                    referenced_version_id=vref if pinned else None,
                )
            )
    return refs


@router.get(
    "/admin/software-library/items",
    response_model=SoftwareLibraryItemsListResponse,
)
def superadmin_list_global_software_items(
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.scope == SoftwareLibraryScope.global_
    )
    if q:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{q}%"))
    if source_type:
        stmt = stmt.where(
            SoftwareLibraryItem.source_type == _parse_source_type_param(str(source_type))
        )
    if active is not None:
        stmt = stmt.where(SoftwareLibraryItem.active == bool(active))

    rows = db.scalars(stmt.order_by(SoftwareLibraryItem.name.asc())).all()
    return SoftwareLibraryItemsListResponse(items=[_software_item_summary(r) for r in rows])


@router.post(
    "/admin/software-library/items",
    response_model=SoftwareLibraryItemResponse,
)
def superadmin_create_global_software_item(
    request: Request,
    payload: UpsertSoftwareLibraryItemRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=DEFAULT_TENANT_ID, scope=SoftwareLibraryScope.global_
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=SoftwareLibraryScope.global_,
        tenant_id=None,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=DEFAULT_TENANT_ID,
        actor_id=admin_actor,
        actor_type="admin",
        action="software_library_item.created",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "global", "name": row.name, "source_type": data["source_type"]},
    )
    db.commit()
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.get(
    "/admin/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def superadmin_get_global_software_item(
    item_id: uuid.UUID,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Not found")
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.put(
    "/admin/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def superadmin_update_global_software_item(
    request: Request,
    item_id: uuid.UUID,
    payload: UpsertSoftwareLibraryItemRequest,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Not found")

    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=DEFAULT_TENANT_ID, scope=SoftwareLibraryScope.global_
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    changed: list[str] = []
    for field, val in [
        ("name", data["name"]),
        ("publisher", data["publisher"]),
        ("description", data["description"]),
        ("category", data["category"]),
        ("source_type", SoftwareSourceType(data["source_type"])),
        ("winget_id", data["winget_id"]),
        ("winget_source", data["winget_source"]),
        ("winget_version", data["winget_version"]),
        ("ps_script", data["ps_script"]),
        ("ps_uninstall_script", data["ps_uninstall_script"]),
        ("detect_script", data["detect_script"]),
        ("install_timeout_seconds", data["install_timeout_seconds"]),
        ("pre_install_script_id", data.get("pre_install_script_id")),
        ("post_install_script_id", data.get("post_install_script_id")),
        ("active", data["active"]),
    ]:
        if getattr(row, field) != val:
            setattr(row, field, val)
            # Avoid script leakage in audit: only record field names.
            changed.append(field)

    row.updated_at = utcnow()
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=DEFAULT_TENANT_ID,
        actor_id=admin_actor,
        actor_type="admin",
        action="software_library_item.updated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "global", "changed_fields": changed},
    )
    db.commit()

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post(
    "/admin/software-library/items/{item_id}/validate",
    response_model=SoftwareLibraryValidateResponse,
)
def superadmin_validate_global_software_item(
    request: Request,
    item_id: uuid.UUID,
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.superadmin)),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryValidateResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Not found")

    payload = UpsertSoftwareLibraryItemRequest(
        name=row.name,
        publisher=row.publisher,
        description=row.description,
        category=row.category,
        source_type=str(getattr(row.source_type, "value", row.source_type)),
        winget_id=row.winget_id,
        winget_source=row.winget_source,
        winget_version=row.winget_version,
        ps_script=row.ps_script,
        ps_uninstall_script=row.ps_uninstall_script,
        detect_script=row.detect_script,
        install_timeout_seconds=row.install_timeout_seconds,
        active=bool(row.active),
        pre_install_script_id=str(row.pre_install_script_id) if row.pre_install_script_id else None,
        post_install_script_id=str(row.post_install_script_id)
        if row.post_install_script_id
        else None,
    )
    _, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=DEFAULT_TENANT_ID, scope=SoftwareLibraryScope.global_
    )
    _set_validation_fields(row, result)
    row.updated_at = utcnow()
    db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=DEFAULT_TENANT_ID,
        actor_id=admin_actor,
        actor_type="admin",
        action="software_library_item.validated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "global", "ok": result.ok, "error_count": len(result.errors)},
    )

    db.commit()
    return SoftwareLibraryValidateResponse(result=result, item=_software_item_summary(row))


@router.get(
    "/admin/tenants/{tenant_id}/software-library/global",
    response_model=SoftwareLibraryItemsListResponse,
)
def list_global_software_library_for_tenant(
    tenant_id: uuid.UUID,
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    _get_tenant_or_404_with_service_scope(db, tenant_id, principal, required_scope="software:read")

    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.scope == SoftwareLibraryScope.global_
    )
    if q:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{q}%"))
    if source_type:
        stmt = stmt.where(
            SoftwareLibraryItem.source_type == _parse_source_type_param(str(source_type))
        )
    if active is not None:
        stmt = stmt.where(SoftwareLibraryItem.active == bool(active))

    rows = db.scalars(stmt.order_by(SoftwareLibraryItem.name.asc())).all()
    return SoftwareLibraryItemsListResponse(items=[_software_item_summary(r) for r in rows])


@router.get(
    "/admin/tenants/{tenant_id}/software-library/items",
    response_model=SoftwareLibraryItemsListResponse,
)
def list_tenant_software_library_items(
    tenant_id: uuid.UUID,
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:read"
    )

    stmt = select(SoftwareLibraryItem).where(
        SoftwareLibraryItem.scope == SoftwareLibraryScope.local,
        SoftwareLibraryItem.tenant_id == tenant.id,
    )
    if q:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{q}%"))
    if source_type:
        stmt = stmt.where(
            SoftwareLibraryItem.source_type == _parse_source_type_param(str(source_type))
        )
    if active is not None:
        stmt = stmt.where(SoftwareLibraryItem.active == bool(active))

    rows = db.scalars(stmt.order_by(SoftwareLibraryItem.name.asc())).all()
    return SoftwareLibraryItemsListResponse(items=[_software_item_summary(r) for r in rows])


@router.post(
    "/admin/tenants/{tenant_id}/software-library/items",
    response_model=SoftwareLibraryItemResponse,
)
def create_tenant_software_library_item(
    request: Request,
    tenant_id: uuid.UUID,
    payload: UpsertSoftwareLibraryItemRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:write"
    )
    actor_type, actor_id = _audit_actor(principal)

    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=tenant.id, scope=SoftwareLibraryScope.local
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=SoftwareLibraryScope.local,
        tenant_id=tenant.id,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type=actor_type,
        created_by_actor_id=actor_id,
    )
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="software_library_item.created",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "tenant", "name": row.name, "source_type": data["source_type"]},
    )
    db.commit()

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.get(
    "/admin/tenants/{tenant_id}/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def get_tenant_software_library_item(
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:read"
    )

    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.local or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.put(
    "/admin/tenants/{tenant_id}/software-library/items/{item_id}",
    response_model=SoftwareLibraryItemResponse,
)
def update_tenant_software_library_item(
    request: Request,
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: UpsertSoftwareLibraryItemRequest,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:write"
    )
    actor_type, actor_id = _audit_actor(principal)

    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.local or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")

    data, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=tenant.id, scope=SoftwareLibraryScope.local
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    changed: list[str] = []
    for field, val in [
        ("name", data["name"]),
        ("publisher", data["publisher"]),
        ("description", data["description"]),
        ("category", data["category"]),
        ("source_type", SoftwareSourceType(data["source_type"])),
        ("winget_id", data["winget_id"]),
        ("winget_source", data["winget_source"]),
        ("winget_version", data["winget_version"]),
        ("ps_script", data["ps_script"]),
        ("ps_uninstall_script", data["ps_uninstall_script"]),
        ("detect_script", data["detect_script"]),
        ("install_timeout_seconds", data["install_timeout_seconds"]),
        ("pre_install_script_id", data.get("pre_install_script_id")),
        ("post_install_script_id", data.get("post_install_script_id")),
        ("active", data["active"]),
    ]:
        if getattr(row, field) != val:
            setattr(row, field, val)
            changed.append(field)

    row.updated_at = utcnow()
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="software_library_item.updated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "tenant", "changed_fields": changed},
    )

    db.commit()

    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post(
    "/admin/tenants/{tenant_id}/software-library/items/{item_id}/validate",
    response_model=SoftwareLibraryValidateResponse,
)
def validate_tenant_software_library_item(
    request: Request,
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    principal: AdminPrincipal | ServiceKeyPrincipal | UserPrincipal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> SoftwareLibraryValidateResponse:
    tenant = _get_tenant_or_404_with_service_scope(
        db, tenant_id, principal, required_scope="software:write"
    )
    actor_type, actor_id = _audit_actor(principal)

    row = db.get(SoftwareLibraryItem, item_id)
    if row is None or row.scope != SoftwareLibraryScope.local or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")

    payload = UpsertSoftwareLibraryItemRequest(
        name=row.name,
        publisher=row.publisher,
        description=row.description,
        category=row.category,
        source_type=str(getattr(row.source_type, "value", row.source_type)),
        winget_id=row.winget_id,
        winget_source=row.winget_source,
        winget_version=row.winget_version,
        ps_script=row.ps_script,
        ps_uninstall_script=row.ps_uninstall_script,
        detect_script=row.detect_script,
        install_timeout_seconds=row.install_timeout_seconds,
        active=bool(row.active),
        pre_install_script_id=str(row.pre_install_script_id) if row.pre_install_script_id else None,
        post_install_script_id=str(row.post_install_script_id)
        if row.post_install_script_id
        else None,
    )

    _, result = _validate_and_normalize_payload(
        payload, db=db, tenant_id=tenant.id, scope=SoftwareLibraryScope.local
    )
    _set_validation_fields(row, result)
    row.updated_at = utcnow()
    db.add(row)

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=actor_id,
        actor_type=actor_type,
        action="software_library_item.validated",
        target_type="software_library_item",
        target_id=str(row.id),
        data={"scope": "tenant", "ok": result.ok, "error_count": len(result.errors)},
    )

    db.commit()

    return SoftwareLibraryValidateResponse(result=result, item=_software_item_summary(row))


# ---------------------------------------------------------------------------
# Software Library (versioned GLOBAL/LOCAL)
# ---------------------------------------------------------------------------


@router.get("/admin/software-library", response_model=SoftwareLibraryItemsListResponse)
def list_software_library_items_v2(
    scope: str = Query(default="all"),
    search: str | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemsListResponse:
    stmt = select(SoftwareLibraryItem).options(
        selectinload(SoftwareLibraryItem.latest_published_version),
        selectinload(SoftwareLibraryItem.origin_version),
    )
    if scope == "global":
        stmt = stmt.where(SoftwareLibraryItem.scope == SoftwareLibraryScope.global_)
    elif scope == "local":
        stmt = stmt.where(
            SoftwareLibraryItem.scope.in_([SoftwareLibraryScope.local, SoftwareLibraryScope.local]),
            SoftwareLibraryItem.tenant_id == tenant.id,
        )
    else:
        stmt = stmt.where(
            or_(
                SoftwareLibraryItem.scope == SoftwareLibraryScope.global_,
                and_(
                    SoftwareLibraryItem.scope.in_(
                        [SoftwareLibraryScope.local, SoftwareLibraryScope.local]
                    ),
                    SoftwareLibraryItem.tenant_id == tenant.id,
                ),
            )
        )
    if search:
        stmt = stmt.where(SoftwareLibraryItem.name.ilike(f"%{search}%"))
    if not include_inactive:
        stmt = stmt.where(SoftwareLibraryItem.active.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SoftwareLibraryItem.name.asc()).offset(offset).limit(limit)
    ).all()
    return SoftwareLibraryItemsListResponse(
        items=[_software_item_summary(r) for r in rows],
        total=int(total),
        limit=int(limit),
        offset=int(offset),
    )


@router.get("/admin/software-library/{item_id}", response_model=SoftwareLibraryItemResponse)
def get_software_library_item_v2(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    row = db.get(SoftwareLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(row, tenant)
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.post("/admin/software-library", response_model=SoftwareLibraryItemResponse)
def create_software_library_item_v2(
    payload: UpsertSoftwareLibraryItemRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    data, result = _validate_and_normalize_payload(
        payload,
        db=db,
        tenant_id=tenant.id,
        scope=SoftwareLibraryScope.local,
    )
    if not result.ok:
        raise HTTPException(
            status_code=422, detail={"errors": result.errors, "warnings": result.warnings}
        )

    scope = (payload.scope or "local").lower()
    scope_enum = SoftwareLibraryScope.global_ if scope == "global" else SoftwareLibraryScope.local
    if scope_enum == SoftwareLibraryScope.global_ and not tenant.is_superadmin:
        raise HTTPException(status_code=403, detail="global scope requires superadmin")

    row = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=scope_enum,
        tenant_id=None if scope_enum == SoftwareLibraryScope.global_ else tenant.id,
        name=data["name"],
        publisher=data["publisher"],
        description=data["description"],
        category=data["category"],
        source_type=SoftwareSourceType(data["source_type"]),
        winget_id=data["winget_id"],
        winget_source=data["winget_source"],
        winget_version=data["winget_version"],
        ps_script=data["ps_script"],
        ps_uninstall_script=data["ps_uninstall_script"],
        detect_script=data["detect_script"],
        install_timeout_seconds=data["install_timeout_seconds"],
        pre_install_script_id=data.get("pre_install_script_id"),
        post_install_script_id=data.get("post_install_script_id"),
        active=data["active"],
        support_tier=SoftwareLibrarySupportTier.local
        if scope_enum != SoftwareLibraryScope.global_
        else SoftwareLibrarySupportTier.supported,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()

    definition = item_to_definition(row)
    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=row.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.published,
        schema_version=1,
        definition_json=definition,
        definition_sha256=definition_sha256(definition),
        message=payload.message or "Initial version",
    )
    db.add(v)
    db.flush()
    row.latest_published_version_id = v.id
    db.add(row)
    db.commit()
    db.refresh(row)
    return SoftwareLibraryItemResponse(item=_software_item_detail(row))


@router.get(
    "/admin/software-library/{item_id}/versions", response_model=SoftwareLibraryVersionsListResponse
)
def list_software_library_versions(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionsListResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    rows = db.scalars(
        select(SoftwareLibraryVersion)
        .where(SoftwareLibraryVersion.software_item_id == item_id)
        .order_by(SoftwareLibraryVersion.created_at.desc())
    ).all()
    return SoftwareLibraryVersionsListResponse(items=[_software_version_summary(v) for v in rows])


@router.get(
    "/admin/software-library/versions/{version_id}", response_model=SoftwareLibraryVersionResponse
)
def get_software_library_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionResponse:
    v = db.get(SoftwareLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(SoftwareLibraryItem, v.software_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    return SoftwareLibraryVersionResponse(
        version={**_software_version_summary(v).model_dump(), "definition_json": v.definition_json}
    )


@router.post(
    "/admin/software-library/{item_id}/versions", response_model=SoftwareLibraryVersionResponse
)
def create_software_library_version(
    item_id: uuid.UUID,
    payload: SoftwareVersionCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    if item.scope == SoftwareLibraryScope.global_:
        raise HTTPException(status_code=400, detail="GLOBAL software items are immutable")

    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.draft,
        schema_version=1,
        definition_json=payload.definition_json,
        definition_sha256=definition_sha256(payload.definition_json),
        message=payload.message,
        feed_channel=payload.feed_channel,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return SoftwareLibraryVersionResponse(
        version={**_software_version_summary(v).model_dump(), "definition_json": v.definition_json}
    )


@router.post(
    "/admin/software-library/versions/{version_id}/publish",
    response_model=SoftwareVersionPublishResponse,
)
def publish_software_library_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareVersionPublishResponse:
    v = db.get(SoftwareLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(SoftwareLibraryItem, v.software_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    v.status = SoftwareVersionStatus.published
    item.latest_published_version_id = v.id
    db.add(v)
    db.add(item)
    db.commit()
    _invalidate_policies_for_software_item(db, software_item_id=item.id, tenant_id=item.tenant_id)
    db.refresh(item)
    db.refresh(v)
    return SoftwareVersionPublishResponse(
        version=_software_version_summary(v), item=_software_item_detail(item)
    )


@router.post(
    "/admin/software-library/{item_id}/set-latest", response_model=SoftwareLibraryItemResponse
)
def set_latest_software_library_version(
    item_id: uuid.UUID,
    payload: SoftwareLibrarySetLatestRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    v = db.get(SoftwareLibraryVersion, uuid.UUID(payload.version_id))
    if v is None or v.software_item_id != item.id:
        raise HTTPException(status_code=422, detail="Invalid version")
    item.latest_published_version_id = v.id
    db.add(item)
    db.commit()
    _invalidate_policies_for_software_item(db, software_item_id=item.id, tenant_id=item.tenant_id)
    db.refresh(item)
    return SoftwareLibraryItemResponse(item=_software_item_detail(item))


@router.post("/admin/software-library/{item_id}/clone", response_model=SoftwareLibraryItemResponse)
def clone_software_library_item(
    item_id: uuid.UUID,
    payload: SoftwareLibraryCloneRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    src = db.get(SoftwareLibraryItem, item_id)
    if src is None or src.scope != SoftwareLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Global software item not found")
    if src.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Global software item has no published version")

    dst = SoftwareLibraryItem(
        id=uuid.uuid4(),
        scope=SoftwareLibraryScope.local,
        tenant_id=tenant.id,
        name=(payload.new_name or f"{src.name} (local)").strip(),
        publisher=src.publisher,
        description=src.description,
        category=src.category,
        source_type=src.source_type,
        winget_id=src.winget_id,
        winget_source=src.winget_source,
        winget_version=src.winget_version,
        ps_script=src.ps_script,
        ps_uninstall_script=src.ps_uninstall_script,
        detect_script=src.detect_script,
        install_timeout_seconds=src.install_timeout_seconds,
        pre_install_script_id=src.pre_install_script_id,
        post_install_script_id=src.post_install_script_id,
        support_tier=SoftwareLibrarySupportTier.local,
        origin_item_id=src.id,
        origin_version_id=src.latest_published_version.id,
        active=True,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(dst)
    db.flush()

    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=dst.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.published,
        schema_version=1,
        definition_json=src.latest_published_version.definition_json,
        definition_sha256=src.latest_published_version.definition_sha256,
        message=payload.notes or "Cloned from global",
    )
    db.add(v)
    db.flush()
    dst.latest_published_version_id = v.id
    db.add(dst)
    db.commit()
    db.refresh(dst)
    return SoftwareLibraryItemResponse(item=_software_item_detail(dst))


@router.post(
    "/admin/software-library/{item_id}/rebase", response_model=SoftwareLibraryVersionResponse
)
def rebase_software_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> SoftwareLibraryVersionResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    if not item.origin_item_id:
        raise HTTPException(status_code=422, detail="Software item has no origin")
    upstream = db.get(SoftwareLibraryItem, item.origin_item_id)
    if upstream is None or upstream.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Upstream unavailable")

    v = SoftwareLibraryVersion(
        id=uuid.uuid4(),
        software_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        status=SoftwareVersionStatus.draft,
        schema_version=1,
        definition_json=upstream.latest_published_version.definition_json,
        definition_sha256=upstream.latest_published_version.definition_sha256,
        message="Rebased from upstream",
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return SoftwareLibraryVersionResponse(
        version={**_software_version_summary(v).model_dump(), "definition_json": v.definition_json}
    )


@router.get(
    "/admin/software-library/{item_id}/where-used", response_model=SoftwareWhereUsedResponse
)
def where_used_software_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareWhereUsedResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    return SoftwareWhereUsedResponse(items=_software_where_used(db, tenant.id, item.id))


@router.post(
    "/admin/software-library/{item_id}/deprecate", response_model=SoftwareLibraryItemResponse
)
def deprecate_software_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SoftwareLibraryItemResponse:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    item.deprecated = True
    item.deprecated_at = utcnow()
    db.add(item)
    db.commit()
    _invalidate_policies_for_software_item(db, software_item_id=item.id, tenant_id=item.tenant_id)
    db.refresh(item)
    return SoftwareLibraryItemResponse(item=_software_item_detail(item))


@router.delete("/admin/software-library/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_software_library_item_v2(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    item = db.get(SoftwareLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_software_visibility(item, tenant)
    if item.scope == SoftwareLibraryScope.global_:
        raise HTTPException(status_code=400, detail="GLOBAL software items are immutable")
    if _software_where_used(db, tenant.id, item.id):
        raise HTTPException(
            status_code=409, detail="software item is referenced by policies and cannot be deleted"
        )
    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
