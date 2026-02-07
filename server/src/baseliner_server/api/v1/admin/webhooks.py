from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, select
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    WebhookDelivery,
    WebhookDeliveryStatus,
    WebhookEndpoint,
)
from baseliner_server.schemas.webhooks import (
    WebhookDeliveriesListResponse,
    WebhookDeliveryOut,
    WebhookEndpointCreate,
    WebhookEndpointCreateResponse,
    WebhookEndpointOut,
    WebhookEndpointsListResponse,
    WebhookEndpointUpdate,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.webhooks import create_webhook_endpoint, update_webhook_endpoint

router = APIRouter(tags=["admin"])


@router.get(
    "/admin/webhooks",
    response_model=WebhookEndpointsListResponse,
    dependencies=[Depends(require_admin)],
)
def list_webhooks(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> WebhookEndpointsListResponse:
    total = (
        db.scalar(
            select(func.count())
            .select_from(WebhookEndpoint)
            .where(WebhookEndpoint.tenant_id == tenant.id)
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(WebhookEndpoint)
            .where(WebhookEndpoint.tenant_id == tenant.id)
            .order_by(WebhookEndpoint.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    items = [
        WebhookEndpointOut(
            id=str(r.id),
            name=r.name,
            url=r.url,
            is_enabled=bool(r.is_enabled),
            event_types=r.event_types or [],
            headers=r.headers or {},
            created_at=r.created_at,
            updated_at=r.updated_at,
            created_by_actor_id=r.created_by_actor_id,
        )
        for r in rows
    ]
    return WebhookEndpointsListResponse(items=items, limit=limit, offset=offset, total=int(total))


@router.post(
    "/admin/webhooks",
    response_model=WebhookEndpointCreateResponse,
    dependencies=[Depends(require_admin)],
)
def create_webhook(
    request: Request,
    payload: WebhookEndpointCreate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
) -> WebhookEndpointCreateResponse:
    endpoint, secret = create_webhook_endpoint(
        db,
        tenant_id=tenant.id,
        name=payload.name,
        url=payload.url,
        event_types=payload.event_types,
        headers=payload.headers,
        created_by_actor_id=admin_actor,
    )

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="webhook.create",
        target_type="webhook",
        target_id=str(endpoint.id),
        data={"name": endpoint.name},
    )

    db.commit()
    db.refresh(endpoint)

    return WebhookEndpointCreateResponse(
        id=str(endpoint.id),
        name=endpoint.name,
        url=endpoint.url,
        is_enabled=bool(endpoint.is_enabled),
        event_types=endpoint.event_types or [],
        headers=endpoint.headers or {},
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
        created_by_actor_id=endpoint.created_by_actor_id,
        secret=secret,
    )


@router.patch(
    "/admin/webhooks/{webhook_id}",
    response_model=WebhookEndpointOut,
    dependencies=[Depends(require_admin)],
)
def update_webhook(
    request: Request,
    payload: WebhookEndpointUpdate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    webhook_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
) -> WebhookEndpointOut:
    endpoint = db.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.tenant_id == tenant.id,
        )
    )
    if not endpoint:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")

    update_webhook_endpoint(
        endpoint,
        name=payload.name,
        url=payload.url,
        is_enabled=payload.is_enabled,
        event_types=payload.event_types,
        headers=payload.headers,
    )

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="webhook.update",
        target_type="webhook",
        target_id=str(endpoint.id),
        data={"name": endpoint.name},
    )

    db.commit()
    db.refresh(endpoint)

    return WebhookEndpointOut(
        id=str(endpoint.id),
        name=endpoint.name,
        url=endpoint.url,
        is_enabled=bool(endpoint.is_enabled),
        event_types=endpoint.event_types or [],
        headers=endpoint.headers or {},
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
        created_by_actor_id=endpoint.created_by_actor_id,
    )


@router.delete(
    "/admin/webhooks/{webhook_id}",
    dependencies=[Depends(require_admin)],
)
def delete_webhook(
    request: Request,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    webhook_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
) -> dict[str, Any]:
    endpoint = db.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.tenant_id == tenant.id,
        )
    )
    if not endpoint:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")

    db.delete(endpoint)

    emit_admin_audit(
        db=db,
        request=request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="webhook.delete",
        target_type="webhook",
        target_id=str(endpoint.id),
        data={"name": endpoint.name},
    )

    db.commit()
    return {"status": "deleted"}


@router.get(
    "/admin/webhooks/{webhook_id}/deliveries",
    response_model=WebhookDeliveriesListResponse,
    dependencies=[Depends(require_admin)],
)
def list_webhook_deliveries(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    webhook_id: uuid.UUID = Path(...),
    db: TenantScopedSession = Depends(get_scoped_session),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
) -> WebhookDeliveriesListResponse:
    endpoint = db.scalar(
        select(WebhookEndpoint.id).where(
            WebhookEndpoint.id == webhook_id,
            WebhookEndpoint.tenant_id == tenant.id,
        )
    )
    if not endpoint:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")

    stmt = select(WebhookDelivery).where(WebhookDelivery.endpoint_id == webhook_id)
    if status:
        try:
            status_val = WebhookDeliveryStatus(status)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid status")
        stmt = stmt.where(WebhookDelivery.status == status_val)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(WebhookDelivery.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )

    items = [
        WebhookDeliveryOut(
            id=str(r.id),
            event_id=str(r.event_id),
            event_type=r.event_type,
            status=getattr(r.status, "value", str(r.status)),
            attempt_count=int(r.attempt_count),
            next_attempt_at=r.next_attempt_at,
            last_error=r.last_error,
            last_status_code=r.last_status_code,
            last_response_snippet=r.last_response_snippet,
            payload_hash=r.payload_hash,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return WebhookDeliveriesListResponse(items=items, limit=limit, offset=offset, total=int(total))
