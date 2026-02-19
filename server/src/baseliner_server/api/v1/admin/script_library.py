from __future__ import annotations

import hashlib
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, object_session, selectinload

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_db,
    require_admin,
    require_admin_actor,
)
from baseliner_server.core.tenancy import TenantContext
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    Policy,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibrarySupportTier,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    Tenant,
)
from baseliner_server.schemas.script_library import (
    ScriptLibraryCloneRequest,
    ScriptLibraryItemDetail,
    ScriptLibraryItemResponse,
    ScriptLibraryItemsListResponse,
    ScriptLibraryItemSummary,
    ScriptLibrarySetLatestRequest,
    ScriptLibraryVersionResponse,
    ScriptLibraryVersionsListResponse,
    ScriptLibraryVersionSummary,
    ScriptVersionCreateRequest,
    ScriptVersionPublishResponse,
    ScriptWhereUsedPolicyRef,
    ScriptWhereUsedResponse,
    UpsertScriptLibraryItemRequest,
)
from baseliner_server.services.script_library import (
    latest_published_version_for_item,
    resolved_script_content,
    script_sha256,
)

from ._common import _invalidate_policies_for_script_item

router = APIRouter(tags=["admin"])


# ---------------------------------------------------------------------------
# Script Library (versioned GLOBAL/LOCAL)
# ---------------------------------------------------------------------------


# NOTE: legacy /api/v1/script-library routes were removed in favor of /api/v1/admin/script-library.


def _normalize_script_library_payload(
    payload: UpsertScriptLibraryItemRequest,
    *,
    tenant: TenantContext,
    db: Session,
    existing: ScriptLibraryItem | None = None,
) -> tuple[dict, list[str]]:
    errors: list[str] = []

    name = (payload.name or "").strip()
    if not name:
        errors.append("name is required")

    language = (payload.language or "").strip().lower() or "powershell"
    if language != "powershell":
        errors.append("language must be 'powershell'")

    scope_val = (payload.scope or getattr(existing, "scope", None) or "local") or "local"
    if isinstance(scope_val, str):
        scope_val = scope_val.strip().lower()
    try:
        scope_enum = ScriptLibraryScope(scope_val)
    except Exception:
        errors.append("scope must be 'global' or 'local'")
        scope_enum = ScriptLibraryScope.local

    if not tenant.is_superadmin and scope_enum == ScriptLibraryScope.global_:
        errors.append("global scope requires superadmin")
        scope_enum = ScriptLibraryScope.local

    tenant_id_val: uuid.UUID | None = getattr(existing, "tenant_id", None)
    if scope_enum == ScriptLibraryScope.local:
        raw_tenant = payload.tenant_id or tenant_id_val or tenant.id
        try:
            tenant_id_val = uuid.UUID(str(raw_tenant))
        except Exception:
            errors.append("tenant_id must be a UUID for local scope")
            tenant_id_val = None

        if not tenant.is_superadmin and tenant_id_val != tenant.id:
            errors.append("tenant_id mismatch for local scope")
        if tenant.is_superadmin and tenant_id_val is not None:
            if db.get(Tenant, tenant_id_val) is None:
                errors.append("tenant not found")
        if tenant_id_val is None:
            errors.append("tenant_id is required for local scope")
    else:
        tenant_id_val = None
        scope_enum = ScriptLibraryScope.global_

    if existing is not None:
        scope_enum = existing.scope
        tenant_id_val = existing.tenant_id

    body = payload.body or ""
    sha256 = hashlib.sha256(body.encode("utf-8")).hexdigest()

    data = {
        "name": name,
        "description": payload.description,
        "language": language,
        "body": body,
        "sha256": sha256,
        "scope": scope_enum,
        "tenant_id": tenant_id_val,
        "active": bool(payload.active),
    }

    return data, errors


def _script_version_summary(row: ScriptLibraryVersion) -> ScriptLibraryVersionSummary:
    status_val = getattr(row.status, "value", row.status)
    feed_channel_val = getattr(row.feed_channel, "value", row.feed_channel)
    return ScriptLibraryVersionSummary(
        id=str(row.id),
        script_item_id=str(row.script_item_id),
        status=str(status_val),
        feed_channel=str(feed_channel_val),
        content_sha256=row.content_sha256,
        message=row.message,
        created_at=row.created_at,
        created_by=row.created_by,
    )


def _script_item_summary(row: ScriptLibraryItem) -> ScriptLibraryItemSummary:
    scope_val = getattr(row.scope, "value", row.scope)
    support_val = getattr(row.support_tier, "value", row.support_tier)
    latest = row.latest_published_version
    body, sha, _ = resolved_script_content(row)

    upstream_latest_version_id: str | None = None
    upstream_has_updates = False
    diverged_from_origin = False
    if row.origin_item_id:
        upstream = latest_published_version_for_item(
            _raw_session_for_model(row), row.origin_item_id
        )
        if upstream is not None:
            upstream_latest_version_id = str(upstream.id)
            upstream_has_updates = (
                str(upstream.id) != str(row.origin_version_id) if row.origin_version_id else True
            )
        if row.origin_version is not None and latest is not None:
            diverged_from_origin = latest.content_sha256 != row.origin_version.content_sha256

    return ScriptLibraryItemSummary(
        id=str(row.id),
        scope=str(scope_val),
        tenant_id=str(row.tenant_id) if row.tenant_id else None,
        name=row.name,
        description=row.description,
        language=row.language,
        sha256=sha,
        support_tier=str(support_val),
        active=bool(row.active),
        deprecated=bool(getattr(row, "deprecated", False)),
        origin_item_id=str(row.origin_item_id) if row.origin_item_id else None,
        origin_version_id=str(row.origin_version_id) if row.origin_version_id else None,
        latest_published_version_id=str(row.latest_published_version_id)
        if row.latest_published_version_id
        else None,
        latest_published_version=_script_version_summary(latest) if latest is not None else None,
        upstream_latest_version_id=upstream_latest_version_id,
        upstream_has_updates=upstream_has_updates,
        diverged_from_origin=diverged_from_origin,
        created_at=row.created_at,
        updated_at=row.updated_at,
        created_by_actor_type=row.created_by_actor_type,
        created_by_actor_id=row.created_by_actor_id,
    )


def _script_item_detail(row: ScriptLibraryItem) -> ScriptLibraryItemDetail:
    base = _script_item_summary(row).model_dump()
    body, _, _ = resolved_script_content(row)
    base.update({"body": body})
    return ScriptLibraryItemDetail(**base)


def _raw_session_for_model(row: ScriptLibraryItem) -> Session:
    sess = object_session(row)
    if sess is None:
        raise HTTPException(status_code=500, detail="Script item session not available")
    return sess


def _assert_script_visibility(row: ScriptLibraryItem, tenant: TenantContext) -> None:
    if row.scope == ScriptLibraryScope.global_:
        return
    if row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Not found")


def _script_where_used(
    db: Session, tenant_id: uuid.UUID, script_id: uuid.UUID
) -> list[ScriptWhereUsedPolicyRef]:
    refs: list[ScriptWhereUsedPolicyRef] = []
    policies = db.scalars(select(Policy).where(Policy.tenant_id == tenant_id)).all()
    sid = str(script_id)
    for pol in policies:
        resources = (pol.document or {}).get("resources") or []
        for res in resources:
            if not isinstance(res, dict):
                continue
            for key in (
                "pre_install_ref",
                "post_install_ref",
                "detect_ref",
                "remediate_ref",
                "uninstall_ref",
            ):
                ref = res.get(key)
                if isinstance(ref, dict) and str(ref.get("id") or "") == sid:
                    refs.append(
                        ScriptWhereUsedPolicyRef(
                            policy_id=str(pol.id),
                            policy_name=pol.name,
                            reference_type="pinned" if ref.get("script_version_id") else "latest",
                            referenced_version_id=str(ref.get("script_version_id"))
                            if ref.get("script_version_id")
                            else None,
                        )
                    )
    return refs


@router.get("/script-library", response_model=ScriptLibraryItemsListResponse, deprecated=True)
@router.get("/admin/script-library", response_model=ScriptLibraryItemsListResponse)
def list_script_library_items(
    scope: str = Query(default="all"),
    search: str | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemsListResponse:
    stmt = select(ScriptLibraryItem).options(
        selectinload(ScriptLibraryItem.latest_published_version),
        selectinload(ScriptLibraryItem.origin_version),
    )
    if scope == "global":
        stmt = stmt.where(ScriptLibraryItem.scope == ScriptLibraryScope.global_)
    elif scope == "local":
        stmt = stmt.where(
            ScriptLibraryItem.scope == ScriptLibraryScope.local,
            ScriptLibraryItem.tenant_id == tenant.id,
        )
    else:
        stmt = stmt.where(
            or_(
                ScriptLibraryItem.scope == ScriptLibraryScope.global_,
                and_(
                    ScriptLibraryItem.scope == ScriptLibraryScope.local,
                    ScriptLibraryItem.tenant_id == tenant.id,
                ),
            )
        )
    if search:
        stmt = stmt.where(ScriptLibraryItem.name.ilike(f"%{search}%"))
    if not include_inactive:
        stmt = stmt.where(ScriptLibraryItem.active.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ScriptLibraryItem.name.asc()).offset(offset).limit(limit)).all()
    return ScriptLibraryItemsListResponse(
        items=[_script_item_summary(r) for r in rows],
        total=int(total),
        limit=int(limit),
        offset=int(offset),
    )


@router.get("/script-library/{item_id}", response_model=ScriptLibraryItemResponse, deprecated=True)
@router.get("/admin/script-library/{item_id}", response_model=ScriptLibraryItemResponse)
def get_script_library_item(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    row = db.get(ScriptLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(row, tenant)
    return ScriptLibraryItemResponse(item=_script_item_detail(row))


@router.post("/script-library", response_model=ScriptLibraryItemResponse, deprecated=True)
@router.post("/admin/script-library", response_model=ScriptLibraryItemResponse)
def create_script_library_item(
    payload: UpsertScriptLibraryItemRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    body = payload.body or ""
    scope = (payload.scope or "local").lower()
    scope_enum = ScriptLibraryScope.global_ if scope == "global" else ScriptLibraryScope.local
    if scope_enum == ScriptLibraryScope.global_ and not tenant.is_superadmin:
        raise HTTPException(status_code=403, detail="global scope requires superadmin")
    row = ScriptLibraryItem(
        id=uuid.uuid4(),
        scope=scope_enum,
        tenant_id=None if scope_enum == ScriptLibraryScope.global_ else tenant.id,
        name=payload.name.strip(),
        description=payload.description,
        language="powershell",
        body=body,
        sha256=script_sha256(body),
        active=bool(payload.active),
        support_tier=ScriptLibrarySupportTier.local
        if scope_enum == ScriptLibraryScope.local
        else ScriptLibrarySupportTier.supported,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(row)
    db.flush()
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=row.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=body,
        content_sha256=script_sha256(body),
        status=ScriptVersionStatus.published,
        message=payload.message or "Initial version",
    )
    db.add(v)
    db.flush()
    row.latest_published_version_id = v.id
    db.add(row)
    db.commit()
    db.refresh(row)
    return ScriptLibraryItemResponse(item=_script_item_detail(row))


@router.post("/admin/script-library/{item_id}/clone", response_model=ScriptLibraryItemResponse)
def clone_global_script(
    item_id: uuid.UUID,
    payload: ScriptLibraryCloneRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    src = db.get(ScriptLibraryItem, item_id)
    if src is None or src.scope != ScriptLibraryScope.global_:
        raise HTTPException(status_code=404, detail="Global script not found")
    if src.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Global script has no published version")
    new_name = (payload.new_name or f"{src.name} (local)").strip()
    dst = ScriptLibraryItem(
        id=uuid.uuid4(),
        scope=ScriptLibraryScope.local,
        tenant_id=tenant.id,
        name=new_name,
        description=src.description,
        language=src.language,
        body=src.latest_published_version.content,
        sha256=src.latest_published_version.content_sha256,
        active=True,
        support_tier=ScriptLibrarySupportTier.local,
        origin_item_id=src.id,
        origin_version_id=src.latest_published_version.id,
        created_at=utcnow(),
        updated_at=utcnow(),
        created_by_actor_type="admin",
        created_by_actor_id=admin_actor,
    )
    db.add(dst)
    db.flush()
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=dst.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=dst.body,
        content_sha256=dst.sha256,
        status=ScriptVersionStatus.published,
        message=payload.notes or "Cloned from global",
    )
    db.add(v)
    db.flush()
    dst.latest_published_version_id = v.id
    db.add(dst)
    db.commit()
    db.refresh(dst)
    return ScriptLibraryItemResponse(item=_script_item_detail(dst))


@router.get(
    "/admin/script-library/{item_id}/versions", response_model=ScriptLibraryVersionsListResponse
)
def list_script_versions(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionsListResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    rows = db.scalars(
        select(ScriptLibraryVersion)
        .where(ScriptLibraryVersion.script_item_id == item_id)
        .order_by(ScriptLibraryVersion.created_at.desc())
    ).all()
    return ScriptLibraryVersionsListResponse(items=[_script_version_summary(v) for v in rows])


@router.get(
    "/admin/script-library/versions/{version_id}", response_model=ScriptLibraryVersionResponse
)
def get_script_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionResponse:
    v = db.get(ScriptLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(ScriptLibraryItem, v.script_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    return ScriptLibraryVersionResponse(
        version={**_script_version_summary(v).model_dump(), "content": v.content}
    )


@router.post(
    "/admin/script-library/{item_id}/versions", response_model=ScriptLibraryVersionResponse
)
def create_script_version(
    item_id: uuid.UUID,
    payload: ScriptVersionCreateRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    if item.scope == ScriptLibraryScope.global_:
        raise HTTPException(status_code=400, detail="GLOBAL scripts are immutable")
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=payload.content,
        content_sha256=script_sha256(payload.content),
        status=ScriptVersionStatus.draft,
        message=payload.message,
        feed_channel=payload.feed_channel,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return ScriptLibraryVersionResponse(
        version={**_script_version_summary(v).model_dump(), "content": v.content}
    )


@router.post(
    "/admin/script-library/versions/{version_id}/publish",
    response_model=ScriptVersionPublishResponse,
)
def publish_script_version(
    version_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptVersionPublishResponse:
    v = db.get(ScriptLibraryVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Not found")
    item = db.get(ScriptLibraryItem, v.script_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    v.status = ScriptVersionStatus.published
    item.latest_published_version_id = v.id
    item.body = v.content
    item.sha256 = v.content_sha256
    db.add(v)
    db.add(item)
    db.commit()
    _invalidate_policies_for_script_item(db, script_item_id=item.id, tenant_id=item.tenant_id)
    db.refresh(item)
    db.refresh(v)
    return ScriptVersionPublishResponse(
        version=_script_version_summary(v), item=_script_item_detail(item)
    )


@router.post("/admin/script-library/{item_id}/set-latest", response_model=ScriptLibraryItemResponse)
def set_latest_script(
    item_id: uuid.UUID,
    payload: ScriptLibrarySetLatestRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    v = db.get(ScriptLibraryVersion, uuid.UUID(payload.version_id))
    if v is None or v.script_item_id != item.id:
        raise HTTPException(status_code=422, detail="Invalid version")
    item.latest_published_version_id = v.id
    item.body = v.content
    item.sha256 = v.content_sha256
    db.add(item)
    db.commit()
    _invalidate_policies_for_script_item(db, script_item_id=item.id, tenant_id=item.tenant_id)
    db.refresh(item)
    return ScriptLibraryItemResponse(item=_script_item_detail(item))


@router.post("/admin/script-library/{item_id}/rebase", response_model=ScriptLibraryVersionResponse)
def rebase_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    admin_actor: str = Depends(require_admin_actor),
    db: Session = Depends(get_db),
) -> ScriptLibraryVersionResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    if not item.origin_item_id:
        raise HTTPException(status_code=422, detail="Script has no origin")
    upstream = db.get(ScriptLibraryItem, item.origin_item_id)
    if upstream is None or upstream.latest_published_version is None:
        raise HTTPException(status_code=422, detail="Upstream unavailable")
    v = ScriptLibraryVersion(
        id=uuid.uuid4(),
        script_item_id=item.id,
        created_at=utcnow(),
        created_by=admin_actor,
        content=upstream.latest_published_version.content,
        content_sha256=upstream.latest_published_version.content_sha256,
        status=ScriptVersionStatus.draft,
        message="Rebased from upstream",
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return ScriptLibraryVersionResponse(
        version={**_script_version_summary(v).model_dump(), "content": v.content}
    )


@router.get("/admin/script-library/{item_id}/where-used", response_model=ScriptWhereUsedResponse)
def where_used_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptWhereUsedResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    return ScriptWhereUsedResponse(items=_script_where_used(db, tenant.id, item.id))


@router.post("/admin/script-library/{item_id}/deprecate", response_model=ScriptLibraryItemResponse)
def deprecate_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScriptLibraryItemResponse:
    item = db.get(ScriptLibraryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(item, tenant)
    item.deprecated = True
    db.add(item)
    db.commit()
    _invalidate_policies_for_script_item(db, script_item_id=item.id, tenant_id=item.tenant_id)
    db.refresh(item)
    return ScriptLibraryItemResponse(item=_script_item_detail(item))


@router.delete("/script-library/{item_id}", status_code=status.HTTP_204_NO_CONTENT, deprecated=True)
@router.delete("/admin/script-library/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_script(
    item_id: uuid.UUID,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    row = db.get(ScriptLibraryItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    _assert_script_visibility(row, tenant)
    if _script_where_used(db, tenant.id, row.id):
        raise HTTPException(
            status_code=409, detail="script is referenced by policies and cannot be deleted"
        )
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
