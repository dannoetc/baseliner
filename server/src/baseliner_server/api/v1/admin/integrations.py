from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, select
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.config import settings
from baseliner_server.core.integration_secrets import decrypt_secret, encrypt_secret
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminScope,
    TenantIntegrationAsset,
    TenantIntegrationConnection,
    TenantIntegrationFinding,
    TenantIntegrationSyncRun,
)
from baseliner_server.schemas.integrations_admin import (
    IntegrationAssetListResponse,
    IntegrationAssetSummary,
    IntegrationControlMappingListResponse,
    IntegrationControlMappingSummary,
    IntegrationFindingListResponse,
    IntegrationFindingSummary,
    IntegrationProviderField,
    IntegrationProvidersResponse,
    IntegrationProviderSummary,
    IntegrationSyncRunListResponse,
    IntegrationSyncRunSummary,
    IntegrationWorkerStatusResponse,
    TenantIntegrationConnectionHealthResponse,
    TenantIntegrationConnectionsResponse,
    TenantIntegrationConnectionSummary,
    TriggerTenantIntegrationSyncRequest,
    TriggerTenantIntegrationSyncResponse,
    UpsertTenantIntegrationConnectionRequest,
    UpsertTenantIntegrationConnectionResponse,
    ValidateTenantIntegrationConnectionResponse,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.integration_sync import (
    enqueue_sync_job,
    integration_worker_status,
    list_assets_stmt,
    list_control_mappings,
    list_findings_stmt,
    list_sync_runs_stmt,
)
from baseliner_server.services.m365_graph import M365ClientCredentials, MicrosoftGraphClient

router = APIRouter(tags=["admin"])

_PROVIDER_CATALOG: dict[str, IntegrationProviderSummary] = {
    "microsoft365": IntegrationProviderSummary(
        provider="microsoft365",
        name="Microsoft 365",
        category="Identity",
        description="Microsoft Graph identity/compliance/vulnerability sync.",
        auth_type="oauth_client_credentials",
        fields=[
            IntegrationProviderField(
                key="tenant_id",
                label="Tenant ID",
                required=True,
                placeholder="00000000-0000-0000-0000-000000000000",
            ),
            IntegrationProviderField(
                key="client_id",
                label="Client ID",
                required=True,
                placeholder="00000000-0000-0000-0000-000000000000",
            ),
            IntegrationProviderField(
                key="client_secret",
                label="Client secret",
                required=True,
                secret=True,
            ),
        ],
    ),
    "syncro": IntegrationProviderSummary(
        provider="syncro",
        name="Syncro",
        category="PSA/RMM",
        description="Ticket and endpoint linkage with Syncro.",
        auth_type="api_key",
        fields=[
            IntegrationProviderField(
                key="subdomain",
                label="Syncro subdomain",
                required=True,
                placeholder="example",
            ),
            IntegrationProviderField(
                key="api_key",
                label="API key",
                required=True,
                secret=True,
            ),
        ],
    ),
    "defender": IntegrationProviderSummary(
        provider="defender",
        name="Microsoft Defender",
        category="Vulnerability",
        description="Defender TVM ingestion for exposure findings.",
        auth_type="oauth_client_credentials",
        fields=[
            IntegrationProviderField(
                key="tenant_id",
                label="Tenant ID",
                required=True,
                placeholder="00000000-0000-0000-0000-000000000000",
            ),
            IntegrationProviderField(
                key="client_id",
                label="Client ID",
                required=True,
                placeholder="00000000-0000-0000-0000-000000000000",
            ),
            IntegrationProviderField(
                key="client_secret",
                label="Client secret",
                required=True,
                secret=True,
            ),
        ],
    ),
}


def _provider_or_404(provider: str) -> IntegrationProviderSummary:
    key = (provider or "").strip().lower()
    item = _PROVIDER_CATALOG.get(key)
    if item is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    return item


def _summary(row: TenantIntegrationConnection) -> TenantIntegrationConnectionSummary:
    return TenantIntegrationConnectionSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        provider=row.provider,  # type: ignore[arg-type]
        display_name=row.display_name,
        enabled=bool(row.enabled),
        status=row.status,  # type: ignore[arg-type]
        config=dict(row.config or {}),
        has_secrets=bool(row.secrets_enc),
        last_sync_at=row.last_sync_at,
        last_sync_status=row.last_sync_status,  # type: ignore[arg-type]
        last_sync_message=row.last_sync_message,
        created_at=row.created_at,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


def _get_or_create_connection(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    provider: str,
    actor: str,
) -> TenantIntegrationConnection:
    row = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant_id,
            TenantIntegrationConnection.provider == provider,
        )
    )
    if row is not None:
        return row

    row = TenantIntegrationConnection(
        tenant_id=tenant_id,
        provider=provider,
        enabled=True,
        status="disconnected",
        config={},
        secrets_enc={},
        updated_by=actor,
    )
    db.add(row)
    db.flush()
    return row


def _missing_required_fields(
    provider: IntegrationProviderSummary,
    config: dict,
    secrets_present: set[str],
) -> list[str]:
    missing: list[str] = []
    for field in provider.fields:
        if not field.required:
            continue
        if field.secret:
            if field.key not in secrets_present:
                missing.append(field.key)
            continue
        value = (config or {}).get(field.key)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field.key)
    return missing


def _sync_run_summary(row) -> IntegrationSyncRunSummary:
    return IntegrationSyncRunSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        connection_id=str(row.connection_id),
        provider=row.provider,  # type: ignore[arg-type]
        sync_type=row.sync_type,
        trigger=row.trigger,
        status=row.status,
        attempt=int(row.attempt or 1),
        reason=row.reason,
        stats=dict(row.stats or {}),
        error_summary=row.error_summary,
        requested_by=row.requested_by,
        available_at=row.available_at,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        lease_owner=row.lease_owner,
        lease_expires_at=row.lease_expires_at,
    )


def _asset_summary(row: TenantIntegrationAsset) -> IntegrationAssetSummary:
    return IntegrationAssetSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        connection_id=str(row.connection_id),
        provider=row.provider,  # type: ignore[arg-type]
        asset_type=row.asset_type,
        external_id=row.external_id,
        display_name=row.display_name,
        status=row.status,
        discovered_at=row.discovered_at,
        last_seen_at=row.last_seen_at,
    )


def _finding_summary(row: TenantIntegrationFinding) -> IntegrationFindingSummary:
    return IntegrationFindingSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        connection_id=str(row.connection_id),
        provider=row.provider,  # type: ignore[arg-type]
        finding_key=row.finding_key,
        control_id=row.control_id,
        title=row.title,
        severity=row.severity,
        status=row.status,
        asset_external_id=row.asset_external_id,
        evidence=dict(row.evidence or {}),
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
    )


@router.get(
    "/admin/integrations/providers",
    response_model=IntegrationProvidersResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_providers() -> IntegrationProvidersResponse:
    return IntegrationProvidersResponse(items=list(_PROVIDER_CATALOG.values()))


@router.get(
    "/admin/integrations/connections",
    response_model=TenantIntegrationConnectionsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_connections(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> TenantIntegrationConnectionsResponse:
    rows = db.scalars(
        select(TenantIntegrationConnection)
        .where(TenantIntegrationConnection.tenant_id == tenant.id)
        .order_by(TenantIntegrationConnection.provider.asc())
    ).all()
    return TenantIntegrationConnectionsResponse(items=[_summary(row) for row in rows])


@router.put(
    "/admin/integrations/connections/{provider}",
    response_model=UpsertTenantIntegrationConnectionResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def upsert_integration_connection(
    request: Request,
    payload: UpsertTenantIntegrationConnectionRequest,
    provider: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> UpsertTenantIntegrationConnectionResponse:
    catalog = _provider_or_404(provider)

    row = _get_or_create_connection(
        db,
        tenant_id=tenant.id,
        provider=catalog.provider,
        actor=actor,
    )

    if payload.display_name is not None:
        row.display_name = payload.display_name.strip() or None
    if payload.enabled is not None:
        row.enabled = bool(payload.enabled)
    if payload.config is not None:
        row.config = dict(payload.config)

    if payload.secrets is not None:
        encrypted: dict[str, str] = dict(row.secrets_enc or {})
        for key, value in payload.secrets.items():
            if not key:
                continue
            stripped = (value or "").strip()
            if not stripped:
                encrypted.pop(key, None)
                continue
            try:
                encrypted[key] = encrypt_secret(stripped)
            except Exception as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Failed to store secret '{key}': {exc}",
                ) from exc
        row.secrets_enc = encrypted

    row.updated_by = actor
    row.updated_at = utcnow()

    missing = _missing_required_fields(catalog, dict(row.config or {}), set(row.secrets_enc or {}))
    row.status = "connected" if row.enabled and not missing else "pending"

    db.add(row)
    db.flush()

    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="tenant.integration.upsert",
        target_type="integration_connection",
        target_id=str(row.id),
        data={
            "provider": row.provider,
            "enabled": row.enabled,
            "status": row.status,
            "missing_required_fields": missing,
        },
    )
    db.commit()

    return UpsertTenantIntegrationConnectionResponse(connection=_summary(row))


@router.get(
    "/admin/integrations/connections/{provider}/validate",
    response_model=ValidateTenantIntegrationConnectionResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def validate_integration_connection(
    provider: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ValidateTenantIntegrationConnectionResponse:
    catalog = _provider_or_404(provider)

    row = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == catalog.provider,
        )
    )
    if row is None:
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=False,
            message="Integration not configured.",
            missing_fields=[f.key for f in catalog.fields if f.required],
        )

    missing = _missing_required_fields(catalog, dict(row.config or {}), set(row.secrets_enc or {}))
    if missing:
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=False,
            message="Missing required configuration.",
            missing_fields=missing,
        )

    return ValidateTenantIntegrationConnectionResponse(
        provider=catalog.provider,
        ok=True,
        message="Configuration looks complete.",
        missing_fields=[],
    )


@router.post(
    "/admin/integrations/connections/{provider}/sync",
    response_model=TriggerTenantIntegrationSyncResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def trigger_integration_sync(
    request: Request,
    payload: TriggerTenantIntegrationSyncRequest,
    provider: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> TriggerTenantIntegrationSyncResponse:
    catalog = _provider_or_404(provider)
    row = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == catalog.provider,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Integration not configured")

    missing = _missing_required_fields(catalog, dict(row.config or {}), set(row.secrets_enc or {}))
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Missing required integration fields",
                "missing_fields": missing,
            },
        )

    now = utcnow()
    row.status = "pending"
    row.last_sync_status = "pending"
    row.last_sync_message = "Sync queued."
    row.updated_by = actor
    row.updated_at = now
    db.add(row)
    db.flush()

    job, created = enqueue_sync_job(
        db.db,
        tenant_id=tenant.id,
        connection=row,
        sync_type="full",
        trigger="manual",
        reason=payload.reason,
        requested_by=actor,
    )

    queue_message = "Sync queued." if created else "Sync already pending/running."
    row.last_sync_message = queue_message

    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="tenant.integration.sync",
        target_type="integration_connection",
        target_id=str(row.id),
        data={
            "provider": row.provider,
            "reason": payload.reason,
            "status": "queued",
            "job_id": str(job.id),
            "created": created,
        },
    )

    db.commit()
    return TriggerTenantIntegrationSyncResponse(connection=_summary(row), job_id=str(job.id))


@router.get(
    "/admin/integrations/connections/{provider}/health",
    response_model=TenantIntegrationConnectionHealthResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def get_integration_health(
    provider: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> TenantIntegrationConnectionHealthResponse:
    catalog = _provider_or_404(provider)
    row = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == catalog.provider,
        )
    )
    now: datetime = utcnow()

    if row is None:
        return TenantIntegrationConnectionHealthResponse(
            provider=catalog.provider,
            status="disconnected",
            healthy=False,
            message="No connection configured.",
            checked_at=now,
        )

    if row.status == "connected":
        return TenantIntegrationConnectionHealthResponse(
            provider=catalog.provider,
            status="connected",
            healthy=True,
            message=row.last_sync_message or "Connected.",
            checked_at=now,
        )

    if row.status == "pending":
        return TenantIntegrationConnectionHealthResponse(
            provider=catalog.provider,
            status="pending",
            healthy=False,
            message="Missing configuration or awaiting validation.",
            checked_at=now,
        )

    return TenantIntegrationConnectionHealthResponse(
        provider=catalog.provider,
        status="error" if row.status == "error" else "disconnected",
        healthy=False,
        message=row.last_sync_message or "Disconnected.",
        checked_at=now,
    )


@router.post(
    "/admin/integrations/connections/{provider}/test",
    response_model=ValidateTenantIntegrationConnectionResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def test_integration_connection(
    provider: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ValidateTenantIntegrationConnectionResponse:
    catalog = _provider_or_404(provider)
    row = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == catalog.provider,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Integration not configured")

    missing = _missing_required_fields(catalog, dict(row.config or {}), set(row.secrets_enc or {}))
    if missing:
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=False,
            message="Missing required configuration.",
            missing_fields=missing,
        )

    if catalog.provider == "microsoft365":
        config = dict(row.config or {})
        secrets = dict(row.secrets_enc or {})
        tenant_id = str(config.get("tenant_id") or config.get("tenantId") or "").strip()
        client_id = str(config.get("client_id") or config.get("clientId") or "").strip()
        encrypted_secret = str(secrets.get("client_secret") or "").strip()
        client_secret = ""
        if encrypted_secret:
            try:
                client_secret = decrypt_secret(encrypted_secret).strip()
            except Exception:
                client_secret = encrypted_secret
        if not tenant_id or not client_id or not client_secret:
            return ValidateTenantIntegrationConnectionResponse(
                provider=catalog.provider,
                ok=False,
                message="Connection requires tenant_id, client_id, and client_secret.",
                missing_fields=["tenant_id", "client_id", "client_secret"],
            )
        if not settings.integration_worker_stub_mode:
            try:
                client = MicrosoftGraphClient(
                    creds=M365ClientCredentials(
                        tenant_id=tenant_id,
                        client_id=client_id,
                        client_secret=client_secret,
                    ),
                    timeout_seconds=settings.integration_worker_m365_timeout_seconds,
                )
                client.test_connection()
            except Exception as exc:
                return ValidateTenantIntegrationConnectionResponse(
                    provider=catalog.provider,
                    ok=False,
                    message=f"Connection test failed: {exc}",
                    missing_fields=[],
                )
    return ValidateTenantIntegrationConnectionResponse(
        provider=catalog.provider,
        ok=True,
        message=(
            "Connection test succeeded."
            if not settings.integration_worker_stub_mode
            else "Connection structurally valid (stub mode enabled)."
        ),
        missing_fields=[],
    )


@router.get(
    "/admin/integrations/sync-runs",
    response_model=IntegrationSyncRunListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_sync_runs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    provider: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> IntegrationSyncRunListResponse:
    stmt = list_sync_runs_stmt(tenant_id=tenant.id)
    if provider:
        stmt = stmt.where(TenantIntegrationSyncRun.provider == provider.strip().lower())
    total_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(stmt.limit(limit).offset(offset)).all()
    return IntegrationSyncRunListResponse(
        items=[_sync_run_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/admin/integrations/assets",
    response_model=IntegrationAssetListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_assets(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    provider: str | None = Query(default=None),
    asset_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> IntegrationAssetListResponse:
    stmt = list_assets_stmt(tenant_id=tenant.id)
    if provider:
        stmt = stmt.where(TenantIntegrationAsset.provider == provider.strip().lower())
    if asset_type:
        stmt = stmt.where(TenantIntegrationAsset.asset_type == asset_type.strip().lower())
    total_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(stmt.limit(limit).offset(offset)).all()
    return IntegrationAssetListResponse(
        items=[_asset_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/admin/integrations/findings",
    response_model=IntegrationFindingListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_findings(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    provider: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> IntegrationFindingListResponse:
    stmt = list_findings_stmt(tenant_id=tenant.id)
    if provider:
        stmt = stmt.where(TenantIntegrationFinding.provider == provider.strip().lower())
    if status_filter:
        stmt = stmt.where(TenantIntegrationFinding.status == status_filter.strip().lower())
    total_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(stmt.limit(limit).offset(offset)).all()
    return IntegrationFindingListResponse(
        items=[_finding_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/admin/integrations/mappings",
    response_model=IntegrationControlMappingListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_control_mappings(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    provider: str | None = Query(default=None),
) -> IntegrationControlMappingListResponse:
    items = [
        IntegrationControlMappingSummary(**row)
        for row in list_control_mappings(db.db, tenant_id=tenant.id, provider=provider)
    ]
    return IntegrationControlMappingListResponse(items=items)


@router.get(
    "/admin/integrations/worker/status",
    response_model=IntegrationWorkerStatusResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def get_integration_worker_status(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IntegrationWorkerStatusResponse:
    status = integration_worker_status(db.db, tenant_id=tenant.id)
    return IntegrationWorkerStatusResponse(**status)
