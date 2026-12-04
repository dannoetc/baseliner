from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    Device,
    DeviceUpdateOffer,
    UpdateApproval,
)
from baseliner_server.schemas.updates import (
    DeviceUpdateOfferRecord,
    UpdateActionRequest,
    UpdateActionResponse,
    UpdateApprovalRecord,
    UpdateApprovalUpsertRequest,
    UpdateCommandHistoryRecord,
    UpdatesSummaryResponse,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.policy_cache import PolicyCacheKey, policy_snapshot_cache
from baseliner_server.services.policy_compiler import compile_effective_policy
from baseliner_server.services.updates import (
    build_library_winget_lookup,
    build_tenant_policy_winget_lookup,
    enqueue_update_command,
    enrich_offer_record,
    extract_policy_winget_ids,
    list_update_history,
    normalize_scope,
    resolve_scope_device_ids,
    summarize_updates,
    upsert_update_approval,
)

router = APIRouter(tags=["admin"])


def _approval_record(row: UpdateApproval) -> UpdateApprovalRecord:
    return UpdateApprovalRecord(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        scope_type=row.scope_type,
        scope_id=row.scope_id,
        status=row.status,
        sources=list(row.sources_json or []),
        windows_classifications=list(row.windows_classifications_json or []),
        reboot_policy=row.reboot_policy,
        approval_required=bool(row.approval_required),
        reason=row.reason,
        created_by=row.created_by,
        approved_at=row.approved_at,
        paused_at=row.paused_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _offer_record(
    row: DeviceUpdateOffer,
    enrichment: dict | None = None,
    *,
    device_hostname: str | None = None,
) -> DeviceUpdateOfferRecord:
    extra = enrichment or {}
    return DeviceUpdateOfferRecord(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        device_id=str(row.device_id),
        device_hostname=device_hostname,
        source=row.source,
        update_key=row.update_key,
        title=row.title,
        classification=row.classification,
        kb_ids=list(row.kb_ids_json or []),
        current_version=row.current_version,
        available_version=row.available_version,
        reboot_required=bool(row.reboot_required),
        status=row.status,
        raw=row.raw or {},
        detected_at=row.detected_at,
        last_seen_at=row.last_seen_at,
        freshness_state=extra.get("freshness_state"),
        freshness_age_hours=extra.get("freshness_age_hours"),
        ownership_state=extra.get("ownership_state"),
        ownership_library_item_id=extra.get("ownership_library_item_id"),
        ownership_library_item_name=extra.get("ownership_library_item_name"),
    )


@router.get(
    "/admin/updates/summary",
    response_model=UpdatesSummaryResponse,
    dependencies=[Depends(require_admin)],
)
def get_updates_summary(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> UpdatesSummaryResponse:
    return UpdatesSummaryResponse(**summarize_updates(db, tenant_id=tenant.id))


@router.get(
    "/admin/updates/approvals",
    response_model=list[UpdateApprovalRecord],
    dependencies=[Depends(require_admin)],
)
def list_update_approvals(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> list[UpdateApprovalRecord]:
    rows = list(
        db.scalars(
            select(UpdateApproval)
            .where(UpdateApproval.tenant_id == tenant.id)
            .order_by(desc(UpdateApproval.updated_at))
        ).all()
    )
    return [_approval_record(row) for row in rows]


@router.put("/admin/updates/approvals", response_model=UpdateApprovalRecord)
def put_update_approval(
    request: Request,
    payload: UpdateApprovalUpsertRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> UpdateApprovalRecord:
    scope_type, scope_id = normalize_scope(payload.scope_type, payload.scope_id)
    if scope_type in {"device", "group"} and not scope_id:
        raise HTTPException(status_code=400, detail="scope_id is required for device/group scope")
    row = upsert_update_approval(
        db,
        tenant_id=tenant.id,
        scope_type=scope_type,
        scope_id=scope_id,
        status=payload.status,
        sources=list(payload.sources),
        windows_classifications=list(payload.windows_classifications),
        reboot_policy=payload.reboot_policy,
        approval_required=payload.approval_required,
        reason=payload.reason,
        actor=admin_actor,
    )
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="updates.approval.upsert",
        target_type="update_approval",
        target_id=str(row.id),
        data=payload.model_dump(),
    )
    db.commit()
    db.refresh(row)
    return _approval_record(row)


@router.get(
    "/admin/updates/offers",
    response_model=list[DeviceUpdateOfferRecord],
    dependencies=[Depends(require_admin)],
)
def list_update_offers(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    device_id: uuid.UUID | None = Query(None),
    source: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
) -> list[DeviceUpdateOfferRecord]:
    stmt = select(DeviceUpdateOffer).where(DeviceUpdateOffer.tenant_id == tenant.id)
    if device_id is not None:
        stmt = stmt.where(DeviceUpdateOffer.device_id == device_id)
    if source:
        stmt = stmt.where(DeviceUpdateOffer.source == source.strip().lower())
    rows = list(
        db.scalars(
            stmt.order_by(desc(DeviceUpdateOffer.detected_at), DeviceUpdateOffer.title.asc()).limit(
                limit
            )
        ).all()
    )
    device_ids = {row.device_id for row in rows}
    device_hostnames = {
        row.id: row.hostname
        for row in db.scalars(select(Device).where(Device.id.in_(list(device_ids)))).all()
        if device_ids
    }

    now = utcnow()
    library_lookup = build_library_winget_lookup(db, tenant_id=tenant.id)

    # Resolve policy-defined winget ids for either the selected device or the active tenant policy set.
    policy_winget_ids: dict | None = None
    if device_id is not None:
        device = db.get(Device, device_id)
        if device is not None and device.tenant_id == tenant.id:
            cache_key = PolicyCacheKey(
                tenant_id=tenant.id,
                device_id=device_id,
                policy_invalidated_at=device.policy_invalidated_at,
            )
            snap = policy_snapshot_cache.get(cache_key)
            if snap is None:
                snap = compile_effective_policy(db, device)
                policy_snapshot_cache.put(cache_key, snap)
            policy_winget_ids = extract_policy_winget_ids(snap.policy)
    else:
        policy_winget_ids = build_tenant_policy_winget_lookup(
            db,
            tenant_id=tenant.id,
            library_lookup=library_lookup,
        )

    return [
        _offer_record(
            row,
            enrich_offer_record(
                row,
                now=now,
                library_lookup=library_lookup,
                policy_winget_ids=policy_winget_ids,
            ),
            device_hostname=device_hostnames.get(row.device_id),
        )
        for row in rows
    ]


def _trigger_update_action(
    *,
    action: str,
    request: Request,
    payload: UpdateActionRequest,
    tenant: TenantContext,
    admin_actor: str,
    db: TenantScopedSession,
) -> UpdateActionResponse:
    scope_type, scope_id = normalize_scope(payload.scope_type, payload.scope_id)
    if scope_type in {"device", "group"} and not scope_id:
        raise HTTPException(status_code=400, detail="scope_id is required for device/group scope")
    device_ids = resolve_scope_device_ids(
        db,
        tenant_id=tenant.id,
        scope_type=scope_type,
        scope_id=scope_id,
    )
    queued_ids: list[str] = []
    skipped_unsupported = 0
    skipped_duplicate = 0
    for device_id in device_ids:
        cmd, created = enqueue_update_command(
            db,
            tenant_id=tenant.id,
            device_id=device_id,
            action=action,
            trigger="manual_api",
            sources=list(payload.sources),
            windows_classifications=list(payload.windows_classifications),
            reboot_policy=payload.reboot_policy,
            reason=payload.reason,
        )
        if cmd is None:
            skipped_unsupported += 1
            continue
        if not created:
            skipped_duplicate += 1
            continue
        queued_ids.append(str(cmd.device_id))
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action=f"updates.{action}.queue",
        target_type="update_scope",
        target_id=scope_id or str(tenant.id),
        data={
            **payload.model_dump(),
            "queued_count": len(queued_ids),
            "skipped_unsupported": skipped_unsupported,
            "skipped_duplicate": skipped_duplicate,
        },
    )
    db.commit()
    return UpdateActionResponse(queued_count=len(queued_ids), device_ids=queued_ids)


@router.post("/admin/updates/scan", response_model=UpdateActionResponse)
def queue_update_scan(
    request: Request,
    payload: UpdateActionRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> UpdateActionResponse:
    return _trigger_update_action(
        action="scan",
        request=request,
        payload=payload,
        tenant=tenant,
        admin_actor=admin_actor,
        db=db,
    )


@router.post("/admin/updates/install", response_model=UpdateActionResponse)
def queue_update_install(
    request: Request,
    payload: UpdateActionRequest,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> UpdateActionResponse:
    return _trigger_update_action(
        action="install",
        request=request,
        payload=payload,
        tenant=tenant,
        admin_actor=admin_actor,
        db=db,
    )


@router.get(
    "/admin/updates/history",
    response_model=list[UpdateCommandHistoryRecord],
    dependencies=[Depends(require_admin)],
)
def get_update_history(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(50, ge=1, le=200),
) -> list[UpdateCommandHistoryRecord]:
    return [
        UpdateCommandHistoryRecord(**row)
        for row in list_update_history(db, tenant_id=tenant.id, limit=limit)
    ]
