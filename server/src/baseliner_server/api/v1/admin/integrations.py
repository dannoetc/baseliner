from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import and_, case, desc, func, select
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.api.v1.admin._common import _invalidate_device_policies
from baseliner_server.core.config import settings
from baseliner_server.core.integration_secrets import (
    IntegrationSecretDecryptionError,
    IntegrationSecretError,
    IntegrationSecretKeyInvalidError,
    IntegrationSecretKeyUnavailableError,
    decrypt_secret,
    decrypt_secret_with_metadata,
    encrypt_secret,
    looks_encrypted_secret,
    primary_integration_key_metadata,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AdminScope,
    AssignmentMode,
    Control,
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroup,
    DeviceGroupMembership,
    DeviceStatus,
    Policy,
    PolicyAssignment,
    PolicyGroupAssignment,
    PolicyResourceControl,
    TenantIntegrationAsset,
    TenantIntegrationConnection,
    TenantIntegrationFinding,
    TenantIntegrationInsight,
    TenantIntegrationSyncRun,
)
from baseliner_server.schemas.integrations_admin import (
    CreateIntegrationFindingTicketRequest,
    CreateIntegrationFindingTicketResponse,
    IntegrationAssetListResponse,
    IntegrationAssetSummary,
    IntegrationControlMappingListResponse,
    IntegrationControlMappingSummary,
    IntegrationDirectoryGroupListResponse,
    IntegrationDirectoryGroupMembersResponse,
    IntegrationDirectoryGroupMemberSummary,
    IntegrationDirectoryGroupSummary,
    IntegrationFindingListResponse,
    IntegrationFindingSummary,
    IntegrationInsightAffectedAsset,
    IntegrationInsightListResponse,
    IntegrationInsightRemediationPolicyListResponse,
    IntegrationInsightSummary,
    IntegrationProviderField,
    IntegrationProvidersResponse,
    IntegrationProviderSummary,
    IntegrationRemediationPolicyListResponse,
    IntegrationRemediationPolicySummary,
    IntegrationSyncRunListResponse,
    IntegrationSyncRunSummary,
    IntegrationWorkerStatusResponse,
    RemediateIntegrationFindingRequest,
    RemediateIntegrationFindingResponse,
    RemediateIntegrationInsightRequest,
    RemediateIntegrationInsightResponse,
    RotateTenantIntegrationSecretsRequest,
    RotateTenantIntegrationSecretsResponse,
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
from baseliner_server.services.defender_client import (
    DefenderClient,
    DefenderClientCredentials,
)
from baseliner_server.services.device_capabilities import (
    unsupported_policy_resource_types_for_device,
)
from baseliner_server.services.device_commands import append_command_event
from baseliner_server.services.integration_providers import (
    create_provider_ticket,
    push_compliance_scorecard_remediation_status,
    test_external_connection,
)
from baseliner_server.services.integration_sync import (
    claim_sync_job_by_id,
    enqueue_sync_job,
    integration_worker_status,
    list_assets_stmt,
    list_control_mappings,
    list_findings_stmt,
    list_insights_stmt,
    list_sync_runs_stmt,
    process_claimed_sync_job,
)
from baseliner_server.services.m365_graph import M365ClientCredentials, MicrosoftGraphClient
from baseliner_server.services.software_library_resolution import (
    resolve_visible_software_library_item,
    resolved_software_definition,
)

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
    "halopsa": IntegrationProviderSummary(
        provider="halopsa",
        name="HaloPSA",
        category="PSA",
        description="Create and sync remediation tickets in HaloPSA.",
        auth_type="api_key",
        fields=[
            IntegrationProviderField(
                key="base_url",
                label="Base URL",
                required=True,
                placeholder="https://acme.halopsa.com",
            ),
            IntegrationProviderField(
                key="ticket_path",
                label="Ticket endpoint path",
                required=False,
                placeholder="/api/v1/tickets",
            ),
            IntegrationProviderField(
                key="api_key",
                label="API key",
                required=True,
                secret=True,
            ),
        ],
    ),
    "openvas": IntegrationProviderSummary(
        provider="openvas",
        name="OpenVAS",
        category="Vulnerability",
        description="Ingest vulnerability findings and host assets from OpenVAS.",
        auth_type="basic_or_api_key",
        fields=[
            IntegrationProviderField(
                key="base_url",
                label="Base URL",
                required=True,
                placeholder="https://openvas.example.com",
            ),
            IntegrationProviderField(
                key="assets_path",
                label="Assets path",
                required=False,
                placeholder="/api/v1/assets",
            ),
            IntegrationProviderField(
                key="findings_path",
                label="Findings path",
                required=False,
                placeholder="/api/v1/findings",
            ),
            IntegrationProviderField(
                key="username",
                label="Username (optional)",
                required=False,
            ),
            IntegrationProviderField(
                key="password",
                label="Password",
                required=False,
                secret=True,
            ),
            IntegrationProviderField(
                key="api_key",
                label="API key (optional)",
                required=False,
                secret=True,
            ),
        ],
    ),
    "nodeware": IntegrationProviderSummary(
        provider="nodeware",
        name="Nodeware",
        category="Vulnerability",
        description="Ingest vulnerability findings from Nodeware API.",
        auth_type="api_key",
        fields=[
            IntegrationProviderField(
                key="base_url",
                label="Base URL",
                required=True,
                placeholder="https://api.nodeware.com",
            ),
            IntegrationProviderField(
                key="assets_path",
                label="Assets path",
                required=False,
                placeholder="/api/v1/assets",
            ),
            IntegrationProviderField(
                key="findings_path",
                label="Findings path",
                required=False,
                placeholder="/api/v1/findings",
            ),
            IntegrationProviderField(
                key="api_key",
                label="API key",
                required=True,
                secret=True,
            ),
        ],
    ),
    "compliancescorecard": IntegrationProviderSummary(
        provider="compliancescorecard",
        name="Compliance Scorecard",
        category="Compliance",
        description="Two-way sync of compliance findings and remediation status.",
        auth_type="api_key",
        fields=[
            IntegrationProviderField(
                key="base_url",
                label="Base URL",
                required=True,
                placeholder="https://compliancescorecard.com",
            ),
            IntegrationProviderField(
                key="findings_path",
                label="Findings path",
                required=False,
                placeholder="/api/v1/findings",
            ),
            IntegrationProviderField(
                key="remediation_events_path",
                label="Remediation events path",
                required=False,
                placeholder="/api/v1/remediations/events",
            ),
            IntegrationProviderField(
                key="orchestration_mode",
                label="Orchestration mode",
                required=False,
                placeholder="bidirectional",
            ),
            IntegrationProviderField(
                key="api_key",
                label="API key",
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
    provider = _PROVIDER_CATALOG.get(str(row.provider or "").strip().lower())
    secret_health = "not_configured"
    secret_health_message = "Integration not configured."
    if provider is not None:
        secret_health, secret_health_message = _connection_secret_health(row, provider=provider)
    return TenantIntegrationConnectionSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        provider=row.provider,  # type: ignore[arg-type]
        display_name=row.display_name,
        enabled=bool(row.enabled),
        status=row.status,  # type: ignore[arg-type]
        config=dict(row.config or {}),
        has_secrets=bool(row.secrets_enc),
        secret_health=secret_health,  # type: ignore[arg-type]
        secret_health_message=secret_health_message,
        secret_key_source=row.secret_key_source,
        secret_key_version=row.secret_key_version,
        last_secret_saved_at=row.last_secret_saved_at,
        last_secret_saved_by=row.last_secret_saved_by,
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


def _message_looks_like_auth_failure(message: str | None) -> bool:
    text = str(message or "").strip().lower()
    if not text:
        return False
    needles = (
        "401 unauthorized",
        "403 forbidden",
        "invalid_client",
        "invalid_grant",
        "invalid_client_secret",
        "invalid secret",
        "invalid credential",
        "authentication failed",
        "authorization failed",
        "access denied",
        "token",
    )
    return any(needle in text for needle in needles)


def _connection_secret_health(
    connection: TenantIntegrationConnection,
    *,
    provider: IntegrationProviderSummary,
) -> tuple[str, str]:
    secrets = dict(connection.secrets_enc or {})
    missing_required = _missing_required_fields(
        provider, dict(connection.config or {}), set(secrets)
    )
    if missing_required:
        required_secrets = [
            field.key for field in provider.fields if field.required and field.secret
        ]
        if any(field in required_secrets for field in missing_required):
            return (
                "missing_secret",
                "Connection is missing required saved secrets: "
                + ", ".join(sorted(missing_required)),
            )

    if not secrets:
        return ("missing_secret", "No saved integration secrets.")

    encrypted_items = {
        key: str(value or "").strip()
        for key, value in secrets.items()
        if str(value or "").strip() and looks_encrypted_secret(value)
    }
    plaintext_items = {
        key: str(value or "").strip()
        for key, value in secrets.items()
        if str(value or "").strip() and not looks_encrypted_secret(value)
    }

    if plaintext_items and not encrypted_items:
        return (
            "legacy_fallback",
            "Saved integration secrets are not encrypted with INTEGRATION_SECRET_KEY. Re-save or rotate them.",
        )

    if encrypted_items:
        used_sources: set[str] = set()
        try:
            for value in encrypted_items.values():
                decrypt_result = decrypt_secret_with_metadata(value)
                used_sources.add(decrypt_result.key_source)
        except (IntegrationSecretKeyUnavailableError, IntegrationSecretKeyInvalidError) as exc:
            return ("missing_key", str(exc))
        except IntegrationSecretDecryptionError as exc:
            return ("undecryptable_secret", str(exc))

        try:
            primary = primary_integration_key_metadata()
        except IntegrationSecretKeyInvalidError as exc:
            return ("missing_key", str(exc))
        if primary is None or used_sources - {"integration_secret_key"}:
            return (
                "legacy_fallback",
                "Encrypted secrets still depend on legacy fallback key material. Rotate them under INTEGRATION_SECRET_KEY.",
            )

    if connection.last_sync_status == "error" and _message_looks_like_auth_failure(
        connection.last_sync_message
    ):
        return (
            "auth_failed",
            connection.last_sync_message
            or "Last integration sync reported an authentication failure.",
        )

    return ("ok", "Saved integration secrets are available.")


def _decrypted_connection_secrets(connection: TenantIntegrationConnection) -> dict[str, str]:
    decrypted: dict[str, str] = {}
    for key, value in dict(connection.secrets_enc or {}).items():
        secret = str(value or "").strip()
        if not secret:
            continue
        try:
            decrypted[key] = decrypt_secret(secret).strip()
        except Exception as exc:
            if looks_encrypted_secret(secret):
                if isinstance(exc, IntegrationSecretError):
                    raise exc
                raise RuntimeError(
                    f"Integration secret '{key}' is encrypted but could not be decrypted. "
                    "Re-save the secret or restore INTEGRATION_SECRET_KEY/OIDC_SECRET_KEY."
                ) from exc
            decrypted[key] = secret
    return decrypted


def _decrypted_connection_secrets_or_409(
    connection: TenantIntegrationConnection,
) -> dict[str, str]:
    try:
        return _decrypted_connection_secrets(connection)
    except IntegrationSecretError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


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


def _insight_summary(row: TenantIntegrationInsight) -> IntegrationInsightSummary:
    evidence = dict(row.evidence or {})
    return IntegrationInsightSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        connection_id=str(row.connection_id),
        provider=row.provider,  # type: ignore[arg-type]
        insight_key=row.insight_key,
        category=row.category,
        title=row.title,
        summary=row.summary,
        severity=row.severity,
        priority_score=int(row.priority_score or 0),
        status=row.status,
        affected_asset_count=int(row.affected_asset_count or 0),
        affected_finding_count=int(row.affected_finding_count or 0),
        affected_assets=_insight_affected_assets(evidence),
        software_vendor=row.software_vendor,
        software_name=row.software_name,
        software_version=row.software_version,
        recommended_version=row.recommended_version,
        recommended_action_type=row.recommended_action_type,
        recommended_action_payload=dict(row.recommended_action_payload or {}),
        evidence=evidence,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
        resolved_at=row.resolved_at,
    )


def _normalize_insight_asset(
    *,
    device_id: Any = None,
    asset_external_id: Any = None,
    display_name: Any = None,
) -> IntegrationInsightAffectedAsset | None:
    normalized_device_id = str(device_id or "").strip() or None
    normalized_asset_external_id = str(asset_external_id or "").strip() or None
    normalized_display_name = str(display_name or "").strip() or None
    if not (normalized_device_id or normalized_asset_external_id or normalized_display_name):
        return None
    return IntegrationInsightAffectedAsset(
        device_id=normalized_device_id,
        asset_external_id=normalized_asset_external_id,
        display_name=normalized_display_name,
    )


def _insight_affected_assets(evidence: dict[str, Any]) -> list[IntegrationInsightAffectedAsset]:
    items: list[IntegrationInsightAffectedAsset] = []
    seen_device_ids: set[str] = set()
    seen_asset_external_ids: set[str] = set()
    seen_display_names: set[str] = set()

    def add_item(
        *,
        device_id: Any = None,
        asset_external_id: Any = None,
        display_name: Any = None,
    ) -> None:
        asset = _normalize_insight_asset(
            device_id=device_id,
            asset_external_id=asset_external_id,
            display_name=display_name,
        )
        if asset is None:
            return
        if asset.device_id and asset.device_id in seen_device_ids:
            return
        if (
            not asset.device_id
            and asset.asset_external_id
            and asset.asset_external_id in seen_asset_external_ids
        ):
            return
        if (
            not asset.device_id
            and not asset.asset_external_id
            and asset.display_name
            and asset.display_name in seen_display_names
        ):
            return
        if asset.device_id:
            seen_device_ids.add(asset.device_id)
        if asset.asset_external_id:
            seen_asset_external_ids.add(asset.asset_external_id)
        if asset.display_name:
            seen_display_names.add(asset.display_name)
        items.append(asset)

    raw_sample_assets = evidence.get("sample_assets")
    if isinstance(raw_sample_assets, list):
        for raw_asset in raw_sample_assets[:10]:
            if not isinstance(raw_asset, dict):
                continue
            add_item(
                device_id=raw_asset.get("device_id") or raw_asset.get("matched_device_id"),
                asset_external_id=raw_asset.get("asset_external_id"),
                display_name=raw_asset.get("display_name")
                or raw_asset.get("machine_name")
                or raw_asset.get("name"),
            )

    raw_names = evidence.get("sample_machine_names")
    machine_names = (
        [str(item).strip() for item in raw_names if str(item).strip()]
        if isinstance(raw_names, list)
        else []
    )
    raw_device_ids = evidence.get("matched_device_ids")
    matched_device_ids = (
        [str(item).strip() for item in raw_device_ids if str(item).strip()]
        if isinstance(raw_device_ids, list)
        else []
    )

    fallback_count = min(10, max(len(machine_names), len(matched_device_ids)))
    for idx in range(fallback_count):
        add_item(
            device_id=matched_device_ids[idx] if idx < len(matched_device_ids) else None,
            display_name=machine_names[idx] if idx < len(machine_names) else None,
        )

    return items


def _policy_matches_package(
    policy: Policy, *, package_id: str, tenant_id: uuid.UUID, db: TenantScopedSession
) -> tuple[int, str] | None:
    if not package_id:
        return None
    document = policy.document if isinstance(policy.document, dict) else {}
    resources = document.get("resources")
    if not isinstance(resources, list):
        return None
    for item in resources:
        if not isinstance(item, dict):
            continue
        resource_type = str(item.get("type") or "").strip()
        if resource_type == "winget.package":
            current = str(item.get("package_id") or item.get("packageId") or "").strip()
            if current.lower() == package_id.lower():
                desired_version_mode = (
                    str(item.get("desired_version_mode") or "latest").strip().lower()
                )
                score = 20 if desired_version_mode == "latest" else 12
                detail = (
                    "Direct winget package match with latest-version semantics"
                    if desired_version_mode == "latest"
                    else "Direct winget package match"
                )
                return score, detail
            continue
        if resource_type != "software.library_item":
            continue
        raw_item_id = str(item.get("id") or "").strip()
        if not raw_item_id:
            continue
        try:
            item_uuid = uuid.UUID(raw_item_id)
        except Exception:
            continue
        library_item = resolve_visible_software_library_item(
            db, tenant_id=tenant_id, item_id=item_uuid
        )
        if library_item is None:
            continue
        try:
            definition, _, _ = resolved_software_definition(db, item=library_item)
        except Exception:
            continue
        winget = definition.get("winget") if isinstance(definition, dict) else None
        if not isinstance(winget, dict):
            continue
        current = str(winget.get("package_id") or "").strip()
        if current.lower() != package_id.lower():
            continue
        desired_version_mode = str(winget.get("desired_version_mode") or "latest").strip().lower()
        score = 30 if desired_version_mode == "latest" else 16
        detail = (
            f"Software library item {library_item.name} resolves to the package with latest-version semantics"
            if desired_version_mode == "latest"
            else f"Software library item {library_item.name} resolves to the package"
        )
        return score, detail
    return None


def _recommended_policies_for_package(
    db: TenantScopedSession, *, tenant_id: uuid.UUID, package_id: str
) -> list[IntegrationRemediationPolicySummary]:
    package = package_id.strip()
    if not package:
        return []
    policies = db.scalars(
        select(Policy)
        .where(
            Policy.tenant_id == tenant_id,
            Policy.is_active.is_(True),
        )
        .order_by(Policy.updated_at.desc(), Policy.created_at.desc())
    ).all()
    matches: list[IntegrationRemediationPolicySummary] = []
    for policy in policies:
        match = _policy_matches_package(policy, package_id=package, tenant_id=tenant_id, db=db)
        if match is None:
            continue
        score, rationale = match
        matches.append(
            IntegrationRemediationPolicySummary(
                policy_id=str(policy.id),
                policy_name=policy.name,
                score=score,
                rationale=rationale,
                action_kind="assign_policy",
                executable=True,
                execution_detail="Assign policy and trigger immediate sweep on affected devices.",
            )
        )
    matches.sort(key=lambda item: (-item.score, item.policy_name.lower()))
    return matches[:20]


def _queue_followup_sweeps(
    db: TenantScopedSession,
    *,
    tenant: TenantContext,
    actor: str,
    device_ids: list[str],
    source: str,
    reason: str,
) -> int:
    queued = 0
    for raw_device_id in device_ids:
        try:
            device_uuid = uuid.UUID(str(raw_device_id))
        except Exception:
            continue
        device = db.scalar(
            select(Device).where(Device.id == device_uuid, Device.tenant_id == tenant.id)
        )
        if device is None:
            continue
        command = DeviceCommand(
            tenant_id=tenant.id,
            device_id=device.id,
            type=DeviceCommandType.force_full_sweep,
            payload={"source": source[:128], "reason": reason[:512]},
            priority=40,
            status=DeviceCommandStatus.pending,
            created_at=utcnow(),
        )
        db.add(command)
        db.flush()
        append_command_event(
            db.db,
            tenant_id=tenant.id,
            command_id=command.id,
            device_id=device.id,
            phase="enqueue",
            level="info",
            message="Follow-up sweep queued after policy remediation.",
            data={"source": source, "requested_by": actor},
        )
        queued += 1
    return queued


def _recommended_policies_for_finding(
    db: TenantScopedSession, *, tenant_id: uuid.UUID, finding: TenantIntegrationFinding
) -> list[IntegrationRemediationPolicySummary]:
    evidence = dict(finding.evidence or {})
    package_id = str(evidence.get("recommended_package_id") or "").strip()
    product_name = str(evidence.get("product_name") or "").strip()
    if package_id:
        matches = _recommended_policies_for_package(db, tenant_id=tenant_id, package_id=package_id)
        if matches:
            return matches
    # Software-specific findings should not degrade into generic policy guesses.
    if package_id or product_name:
        return []
    control_id = str(finding.control_id or "").strip()
    if not control_id:
        return []

    mapped_rows = db.execute(
        select(Policy.id, Policy.name, func.count().label("match_count"))
        .join(PolicyResourceControl, PolicyResourceControl.policy_id == Policy.id)
        .join(Control, Control.id == PolicyResourceControl.control_pk)
        .where(
            Policy.tenant_id == tenant_id,
            Policy.is_active.is_(True),
            Control.tenant_id == tenant_id,
            Control.control_id == control_id,
        )
        .group_by(Policy.id, Policy.name)
        .order_by(desc(func.count()), Policy.name.asc())
        .limit(20)
    ).all()

    if mapped_rows:
        return [
            IntegrationRemediationPolicySummary(
                policy_id=str(policy_id),
                policy_name=str(policy_name),
                score=int(match_count or 1),
                rationale=f"Mapped to control_id={control_id}",
            )
            for policy_id, policy_name, match_count in mapped_rows
        ]
    return []


def _recommended_policies_for_insight(
    db: TenantScopedSession, *, tenant_id: uuid.UUID, insight: TenantIntegrationInsight
) -> list[IntegrationRemediationPolicySummary]:
    action_type = str(insight.recommended_action_type or "").strip().lower()
    if action_type and action_type != "assign_policy":
        return []

    payload = dict(insight.recommended_action_payload or {})
    package_id = str(payload.get("package_id") or "").strip()
    category = str(insight.category or "").strip().lower()
    software_name = str(insight.software_name or "").strip()
    if package_id:
        matches = _recommended_policies_for_package(db, tenant_id=tenant_id, package_id=package_id)
        if matches:
            return matches

    evidence = dict(insight.evidence or {})
    finding_ids = evidence.get("finding_ids")
    if isinstance(finding_ids, list):
        for raw in finding_ids:
            try:
                finding_uuid = uuid.UUID(str(raw))
            except Exception:
                continue
            finding = db.get(TenantIntegrationFinding, finding_uuid)
            if finding is None or finding.tenant_id != tenant_id:
                continue
            matches = _recommended_policies_for_finding(db, tenant_id=tenant_id, finding=finding)
            # Insight recommendations stop at the first direct finding match instead of blending matches.
            if matches:
                return matches
    # Software-targeted insights must fail closed when no package-backed match exists.
    if package_id or software_name or category == "software_update":
        return []
    return []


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
        if encrypted:
            key_meta = primary_integration_key_metadata()
            row.secret_key_source = key_meta[0] if key_meta is not None else None
            row.secret_key_version = key_meta[1] if key_meta is not None else None
            row.last_secret_saved_at = utcnow()
            row.last_secret_saved_by = actor
        else:
            row.secret_key_source = None
            row.secret_key_version = None
            row.last_secret_saved_at = None
            row.last_secret_saved_by = None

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
            secret_health="not_configured",
            secret_health_message="Integration not configured.",
        )

    missing = _missing_required_fields(catalog, dict(row.config or {}), set(row.secrets_enc or {}))
    if missing:
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=False,
            message="Missing required configuration.",
            missing_fields=missing,
            secret_health="missing_secret",
            secret_health_message="Connection is missing required configuration or secrets.",
        )

    secret_health, secret_health_message = _connection_secret_health(row, provider=catalog)
    return ValidateTenantIntegrationConnectionResponse(
        provider=catalog.provider,
        ok=secret_health not in {"missing_secret", "missing_key", "undecryptable_secret"},
        message=(
            "Configuration looks complete."
            if secret_health in {"ok", "legacy_fallback", "auth_failed"}
            else secret_health_message
        ),
        missing_fields=[],
        secret_health=secret_health,  # type: ignore[arg-type]
        secret_health_message=secret_health_message,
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
    secret_health, secret_health_message = _connection_secret_health(row, provider=catalog)
    if secret_health in {"missing_key", "undecryptable_secret"}:
        raise HTTPException(
            status_code=409,
            detail={
                "message": secret_health_message,
                "secret_health": secret_health,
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

    queue_message = (
        "Sync queued."
        if created
        else "Sync already running."
        if job.status == "running"
        else "Sync already pending."
    )
    row.last_sync_message = queue_message
    db.add(row)

    if job.status == "pending":
        claimed_job = claim_sync_job_by_id(
            db.db,
            job_id=job.id,
            lease_owner=f"tenant-admin:{tenant.id}",
        )
        if claimed_job is not None:
            job = process_claimed_sync_job(db.db, job=claimed_job)
            row = db.get(TenantIntegrationConnection, row.id) or row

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
            "status": job.status,
            "job_id": str(job.id),
            "created": created,
        },
    )

    db.commit()
    db.refresh(row)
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
            secret_health="not_configured",
            secret_health_message="Integration not configured.",
        )

    secret_health, secret_health_message = _connection_secret_health(row, provider=catalog)
    if row.status == "connected":
        return TenantIntegrationConnectionHealthResponse(
            provider=catalog.provider,
            status="connected",
            healthy=secret_health == "ok",
            message=row.last_sync_message or "Connected.",
            checked_at=now,
            secret_health=secret_health,  # type: ignore[arg-type]
            secret_health_message=secret_health_message,
            secret_key_source=row.secret_key_source,
            secret_key_version=row.secret_key_version,
            last_secret_saved_at=row.last_secret_saved_at,
            last_secret_saved_by=row.last_secret_saved_by,
        )

    if row.status == "pending":
        return TenantIntegrationConnectionHealthResponse(
            provider=catalog.provider,
            status="pending",
            healthy=False,
            message="Missing configuration or awaiting validation.",
            checked_at=now,
            secret_health=secret_health,  # type: ignore[arg-type]
            secret_health_message=secret_health_message,
            secret_key_source=row.secret_key_source,
            secret_key_version=row.secret_key_version,
            last_secret_saved_at=row.last_secret_saved_at,
            last_secret_saved_by=row.last_secret_saved_by,
        )

    return TenantIntegrationConnectionHealthResponse(
        provider=catalog.provider,
        status="error" if row.status == "error" else "disconnected",
        healthy=False,
        message=secret_health_message
        if secret_health != "ok"
        else (row.last_sync_message or "Disconnected."),
        checked_at=now,
        secret_health=secret_health,  # type: ignore[arg-type]
        secret_health_message=secret_health_message,
        secret_key_source=row.secret_key_source,
        secret_key_version=row.secret_key_version,
        last_secret_saved_at=row.last_secret_saved_at,
        last_secret_saved_by=row.last_secret_saved_by,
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
    secret_health, secret_health_message = _connection_secret_health(row, provider=catalog)
    if missing:
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=False,
            message="Missing required configuration.",
            missing_fields=missing,
            secret_health=secret_health,  # type: ignore[arg-type]
            secret_health_message=secret_health_message,
        )

    if catalog.provider == "microsoft365":
        config = dict(row.config or {})
        try:
            secrets = _decrypted_connection_secrets(row)
            tenant_id = str(config.get("tenant_id") or config.get("tenantId") or "").strip()
            client_id = str(config.get("client_id") or config.get("clientId") or "").strip()
            client_secret = str(secrets.get("client_secret") or "").strip()
            if not tenant_id or not client_id or not client_secret:
                return ValidateTenantIntegrationConnectionResponse(
                    provider=catalog.provider,
                    ok=False,
                    message="Connection requires tenant_id, client_id, and client_secret.",
                    missing_fields=["tenant_id", "client_id", "client_secret"],
                )
            if not settings.integration_worker_stub_mode:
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
                secret_health=secret_health,  # type: ignore[arg-type]
                secret_health_message=str(exc),
            )
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=True,
            message=(
                "Connection test succeeded."
                if not settings.integration_worker_stub_mode
                else "Connection structurally valid (stub mode enabled)."
            )
            if secret_health == "ok"
            else (
                "Connection test succeeded, but saved secrets should be rotated under INTEGRATION_SECRET_KEY."
            ),
            missing_fields=[],
            secret_health=secret_health,  # type: ignore[arg-type]
            secret_health_message=secret_health_message,
        )

    if catalog.provider == "defender":
        config = dict(row.config or {})
        try:
            secrets = _decrypted_connection_secrets(row)
            tenant_id = str(config.get("tenant_id") or config.get("tenantId") or "").strip()
            client_id = str(config.get("client_id") or config.get("clientId") or "").strip()
            client_secret = str(secrets.get("client_secret") or "").strip()
            if not tenant_id or not client_id or not client_secret:
                return ValidateTenantIntegrationConnectionResponse(
                    provider=catalog.provider,
                    ok=False,
                    message="Connection requires tenant_id, client_id, and client_secret.",
                    missing_fields=["tenant_id", "client_id", "client_secret"],
                )
            if not settings.integration_worker_stub_mode:
                client = DefenderClient(
                    creds=DefenderClientCredentials(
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
                secret_health=secret_health,  # type: ignore[arg-type]
                secret_health_message=str(exc),
            )
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=True,
            message=(
                "Connection test succeeded."
                if not settings.integration_worker_stub_mode
                else "Connection structurally valid (stub mode enabled)."
            )
            if secret_health == "ok"
            else (
                "Connection test succeeded, but saved secrets should be rotated under INTEGRATION_SECRET_KEY."
            ),
            missing_fields=[],
            secret_health=secret_health,  # type: ignore[arg-type]
            secret_health_message=secret_health_message,
        )

    try:
        ok, message = test_external_connection(
            provider=catalog.provider,
            config=dict(row.config or {}),
            secrets=_decrypted_connection_secrets(row),
            stub_mode=bool(settings.integration_worker_stub_mode),
            timeout_seconds=max(5, int(settings.integration_worker_m365_timeout_seconds)),
        )
    except Exception as exc:
        return ValidateTenantIntegrationConnectionResponse(
            provider=catalog.provider,
            ok=False,
            message=f"Connection test failed: {exc}",
            missing_fields=[],
            secret_health=secret_health,  # type: ignore[arg-type]
            secret_health_message=str(exc),
        )
    return ValidateTenantIntegrationConnectionResponse(
        provider=catalog.provider,
        ok=ok,
        message=message,
        missing_fields=[],
        secret_health=secret_health,  # type: ignore[arg-type]
        secret_health_message=secret_health_message,
    )


@router.post(
    "/admin/integrations/connections/{provider}/rotate-secrets",
    response_model=RotateTenantIntegrationSecretsResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def rotate_integration_secrets(
    request: Request,
    payload: RotateTenantIntegrationSecretsRequest,
    provider: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RotateTenantIntegrationSecretsResponse:
    catalog = _provider_or_404(provider)
    row = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == catalog.provider,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Integration not configured")
    if not row.secrets_enc:
        raise HTTPException(status_code=400, detail="No saved integration secrets to rotate")

    try:
        plaintext = _decrypted_connection_secrets(row)
    except IntegrationSecretError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    rotated: dict[str, str] = {}
    for key, value in plaintext.items():
        if not value:
            continue
        try:
            rotated[key] = encrypt_secret(value)
        except IntegrationSecretError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    row.secrets_enc = rotated
    key_meta = primary_integration_key_metadata()
    row.secret_key_source = key_meta[0] if key_meta is not None else None
    row.secret_key_version = key_meta[1] if key_meta is not None else None
    row.last_secret_saved_at = utcnow()
    row.last_secret_saved_by = actor
    row.updated_at = row.last_secret_saved_at
    row.updated_by = actor
    db.add(row)
    db.flush()

    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="tenant.integration.rotate_secrets",
        target_type="integration_connection",
        target_id=str(row.id),
        data={
            "provider": row.provider,
            "reason": payload.reason,
            "rotated_secret_count": len(rotated),
            "secret_key_source": row.secret_key_source,
            "secret_key_version": row.secret_key_version,
        },
    )
    db.commit()
    db.refresh(row)
    return RotateTenantIntegrationSecretsResponse(
        connection=_summary(row),
        rotated_secret_count=len(rotated),
    )


def _group_provider_or_400(provider: str | None) -> str:
    value = (provider or "microsoft365").strip().lower()
    if value not in _PROVIDER_CATALOG:
        raise HTTPException(status_code=400, detail="Unsupported provider")
    return value


def _apply_policy_remediation(
    db: TenantScopedSession,
    *,
    tenant: TenantContext,
    policy: Policy,
    requested_target_device_ids: list[str],
    default_target_device_ids: list[str] | None,
    mode_value: str,
    priority: int,
    allow_all_devices_if_empty: bool,
    empty_target_detail: str,
) -> dict[str, Any]:
    requested_device_ids: list[uuid.UUID] = []
    skipped_not_found: list[str] = []

    raw_target_device_ids = requested_target_device_ids or (default_target_device_ids or [])
    for raw in raw_target_device_ids:
        try:
            requested_device_ids.append(uuid.UUID(str(raw)))
        except Exception:
            skipped_not_found.append(str(raw))

    if requested_device_ids:
        devices = list(
            db.scalars(
                select(Device).where(
                    Device.tenant_id == tenant.id,
                    Device.status == DeviceStatus.active,
                    Device.id.in_(requested_device_ids),
                )
            ).all()
        )
    elif raw_target_device_ids:
        devices = []
    elif allow_all_devices_if_empty:
        devices = list(
            db.scalars(
                select(Device).where(
                    Device.tenant_id == tenant.id,
                    Device.status == DeviceStatus.active,
                )
            ).all()
        )
    else:
        raise HTTPException(status_code=400, detail=empty_target_detail)

    found_device_ids = {d.id for d in devices}
    for req_id in requested_device_ids:
        if req_id not in found_device_ids:
            skipped_not_found.append(str(req_id))

    mode = AssignmentMode.enforce if mode_value == "enforce" else AssignmentMode.audit
    assigned_count = 0
    updated_count = 0
    unsupported_ids: list[str] = []
    affected_ids: list[uuid.UUID] = []

    for device in devices:
        unsupported = unsupported_policy_resource_types_for_device(policy.document, device)
        if unsupported:
            unsupported_ids.append(str(device.id))
            continue

        existing = db.scalar(
            select(PolicyAssignment).where(
                PolicyAssignment.tenant_id == tenant.id,
                PolicyAssignment.device_id == device.id,
                PolicyAssignment.policy_id == policy.id,
            )
        )
        if existing is None:
            db.add(
                PolicyAssignment(
                    tenant_id=tenant.id,
                    device_id=device.id,
                    policy_id=policy.id,
                    mode=mode,
                    priority=int(priority),
                    active=True,
                )
            )
            assigned_count += 1
        else:
            existing.mode = mode
            existing.priority = int(priority)
            existing.active = True
            db.add(existing)
            updated_count += 1
        affected_ids.append(device.id)

    if affected_ids:
        _invalidate_device_policies(db.db, affected_ids)

    return {
        "targeted_device_count": len(devices),
        "assigned_count": assigned_count,
        "updated_count": updated_count,
        "skipped_unsupported_count": len(unsupported_ids),
        "skipped_not_found_count": len(skipped_not_found),
        "affected_device_ids": [str(device_id) for device_id in affected_ids],
        "skipped_unsupported_device_ids": unsupported_ids,
        "skipped_not_found_device_ids": skipped_not_found,
    }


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
    "/admin/integrations/groups",
    response_model=IntegrationDirectoryGroupListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_directory_groups(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    provider: str | None = Query(default="microsoft365"),
    include_inactive: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> IntegrationDirectoryGroupListResponse:
    provider_name = _group_provider_or_400(provider)
    stmt = select(DeviceGroup).where(
        DeviceGroup.tenant_id == tenant.id,
        DeviceGroup.integration_managed.is_(True),
        DeviceGroup.integration_provider == provider_name,
    )
    if not include_inactive:
        stmt = stmt.where(DeviceGroup.active.is_(True))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    groups = db.scalars(stmt.order_by(DeviceGroup.name.asc()).limit(limit).offset(offset)).all()
    group_ids = [group.id for group in groups]

    member_counts: dict[uuid.UUID, tuple[int, int]] = {}
    assignment_counts: dict[uuid.UUID, int] = {}
    if group_ids:
        rows = db.execute(
            select(
                DeviceGroupMembership.group_id,
                func.sum(case((DeviceGroupMembership.matched.is_(True), 1), else_=0)),
                func.sum(case((DeviceGroupMembership.matched.is_(False), 1), else_=0)),
            )
            .where(
                DeviceGroupMembership.tenant_id == tenant.id,
                DeviceGroupMembership.group_id.in_(group_ids),
            )
            .group_by(DeviceGroupMembership.group_id)
        ).all()
        member_counts = {
            group_id: (int(matched or 0), int(unmatched or 0))
            for group_id, matched, unmatched in rows
        }
        rows = db.execute(
            select(PolicyGroupAssignment.group_id, func.count())
            .where(
                PolicyGroupAssignment.tenant_id == tenant.id,
                PolicyGroupAssignment.group_id.in_(group_ids),
                PolicyGroupAssignment.active.is_(True),
            )
            .group_by(PolicyGroupAssignment.group_id)
        ).all()
        assignment_counts = {group_id: int(count or 0) for group_id, count in rows}

    items: list[IntegrationDirectoryGroupSummary] = []
    for group in groups:
        matched_count, unmatched_count = member_counts.get(group.id, (0, 0))
        items.append(
            IntegrationDirectoryGroupSummary(
                group_id=str(group.id),
                provider=provider_name,  # type: ignore[arg-type]
                external_id=str(group.integration_external_id or ""),
                name=group.name,
                active=bool(group.active),
                synced_member_count=matched_count,
                unmatched_member_count=unmatched_count,
                assigned_policies=int(assignment_counts.get(group.id, 0)),
                last_synced_at=group.integration_last_synced_at,
                integration_metadata=dict(group.integration_metadata or {}),
            )
        )
    return IntegrationDirectoryGroupListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/admin/integrations/groups/{group_id}/memberships",
    response_model=IntegrationDirectoryGroupMembersResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_directory_group_memberships(
    group_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    include_unmatched: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> IntegrationDirectoryGroupMembersResponse:
    try:
        group_uuid = uuid.UUID(group_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid group ID") from exc
    group = db.scalar(
        select(DeviceGroup).where(
            DeviceGroup.id == group_uuid,
            DeviceGroup.tenant_id == tenant.id,
            DeviceGroup.integration_managed.is_(True),
        )
    )
    if group is None:
        raise HTTPException(status_code=404, detail="Integration-managed group not found")

    memberships_stmt = (
        select(DeviceGroupMembership, Device)
        .outerjoin(
            Device,
            and_(
                Device.id == DeviceGroupMembership.device_id,
                Device.tenant_id == tenant.id,
            ),
        )
        .where(
            DeviceGroupMembership.tenant_id == tenant.id,
            DeviceGroupMembership.group_id == group.id,
        )
        .order_by(desc(DeviceGroupMembership.matched), DeviceGroupMembership.created_at.desc())
    )
    if not include_unmatched:
        memberships_stmt = memberships_stmt.where(DeviceGroupMembership.matched.is_(True))
    total = int(db.scalar(select(func.count()).select_from(memberships_stmt.subquery())) or 0)
    rows = db.execute(memberships_stmt.limit(limit).offset(offset)).all()

    items: list[IntegrationDirectoryGroupMemberSummary] = []
    for membership, device in rows:
        reason = dict(membership.reason or {})
        items.append(
            IntegrationDirectoryGroupMemberSummary(
                matched=bool(membership.matched),
                match_strategy=reason.get("match_strategy"),
                member_external_id=reason.get("member_external_id"),
                member_display_name=reason.get("member_display_name"),
                device_id=str(membership.device_id) if membership.device_id else None,
                device_key=(device.device_key if device is not None else None),
                hostname=(device.hostname if device is not None else None),
                reason=reason,
            )
        )

    if include_unmatched and offset == 0:
        metadata = dict(group.integration_metadata or {})
        unmatched_sample = metadata.get("unmatched_sample")
        if isinstance(unmatched_sample, list):
            for sample in unmatched_sample:
                if not isinstance(sample, dict):
                    continue
                if len(items) >= limit:
                    break
                items.append(
                    IntegrationDirectoryGroupMemberSummary(
                        matched=False,
                        match_strategy=sample.get("match_strategy"),
                        member_external_id=sample.get("member_external_id"),
                        member_display_name=sample.get("member_display_name"),
                        device_id=None,
                        device_key=None,
                        hostname=None,
                        reason=sample,
                    )
                )
    return IntegrationDirectoryGroupMembersResponse(
        group_id=str(group.id),
        items=items,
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
    "/admin/integrations/insights",
    response_model=IntegrationInsightListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def list_integration_insights(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    provider: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> IntegrationInsightListResponse:
    stmt = list_insights_stmt(tenant_id=tenant.id)
    if provider:
        stmt = stmt.where(TenantIntegrationInsight.provider == provider.strip().lower())
    if status_filter:
        stmt = stmt.where(TenantIntegrationInsight.status == status_filter.strip().lower())
    if category:
        stmt = stmt.where(TenantIntegrationInsight.category == category.strip().lower())
    total_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(stmt.limit(limit).offset(offset)).all()
    return IntegrationInsightListResponse(
        items=[_insight_summary(row) for row in rows],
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
    "/admin/integrations/findings/{finding_id}/recommended-policies",
    response_model=IntegrationRemediationPolicyListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def get_integration_finding_recommended_policies(
    finding_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IntegrationRemediationPolicyListResponse:
    try:
        finding_uuid = uuid.UUID(finding_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid finding ID") from exc

    finding = db.scalar(
        select(TenantIntegrationFinding).where(
            TenantIntegrationFinding.id == finding_uuid,
            TenantIntegrationFinding.tenant_id == tenant.id,
        )
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")

    items = _recommended_policies_for_finding(db, tenant_id=tenant.id, finding=finding)
    return IntegrationRemediationPolicyListResponse(finding_id=finding_id, items=items)


@router.get(
    "/admin/integrations/insights/{insight_id}/recommended-policies",
    response_model=IntegrationInsightRemediationPolicyListResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def get_integration_insight_recommended_policies(
    insight_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IntegrationInsightRemediationPolicyListResponse:
    try:
        insight_uuid = uuid.UUID(insight_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid insight ID") from exc

    insight = db.scalar(
        select(TenantIntegrationInsight).where(
            TenantIntegrationInsight.id == insight_uuid,
            TenantIntegrationInsight.tenant_id == tenant.id,
        )
    )
    if insight is None:
        raise HTTPException(status_code=404, detail="Insight not found")

    items = _recommended_policies_for_insight(db, tenant_id=tenant.id, insight=insight)
    return IntegrationInsightRemediationPolicyListResponse(insight_id=insight_id, items=items)


@router.post(
    "/admin/integrations/insights/{insight_id}/accept",
    response_model=IntegrationInsightSummary,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def accept_integration_insight(
    request: Request,
    insight_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IntegrationInsightSummary:
    try:
        insight_uuid = uuid.UUID(insight_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid insight ID") from exc
    insight = db.scalar(
        select(TenantIntegrationInsight).where(
            TenantIntegrationInsight.id == insight_uuid,
            TenantIntegrationInsight.tenant_id == tenant.id,
        )
    )
    if insight is None:
        raise HTTPException(status_code=404, detail="Insight not found")
    insight.status = "accepted"
    insight.last_seen_at = utcnow()
    db.add(insight)
    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="integration.insight.accept",
        target_type="integration_insight",
        target_id=str(insight.id),
        data={"provider": insight.provider, "insight_key": insight.insight_key},
    )
    db.commit()
    db.refresh(insight)
    return _insight_summary(insight)


@router.post(
    "/admin/integrations/insights/{insight_id}/dismiss",
    response_model=IntegrationInsightSummary,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def dismiss_integration_insight(
    request: Request,
    insight_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> IntegrationInsightSummary:
    try:
        insight_uuid = uuid.UUID(insight_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid insight ID") from exc
    insight = db.scalar(
        select(TenantIntegrationInsight).where(
            TenantIntegrationInsight.id == insight_uuid,
            TenantIntegrationInsight.tenant_id == tenant.id,
        )
    )
    if insight is None:
        raise HTTPException(status_code=404, detail="Insight not found")
    insight.status = "dismissed"
    insight.last_seen_at = utcnow()
    db.add(insight)
    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="integration.insight.dismiss",
        target_type="integration_insight",
        target_id=str(insight.id),
        data={"provider": insight.provider, "insight_key": insight.insight_key},
    )
    db.commit()
    db.refresh(insight)
    return _insight_summary(insight)


@router.post(
    "/admin/integrations/findings/{finding_id}/ticket",
    response_model=CreateIntegrationFindingTicketResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def create_integration_finding_ticket(
    request: Request,
    payload: CreateIntegrationFindingTicketRequest,
    finding_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> CreateIntegrationFindingTicketResponse:
    try:
        finding_uuid = uuid.UUID(finding_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid finding ID") from exc

    finding = db.scalar(
        select(TenantIntegrationFinding).where(
            TenantIntegrationFinding.id == finding_uuid,
            TenantIntegrationFinding.tenant_id == tenant.id,
        )
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")

    catalog = _provider_or_404(payload.provider)
    if catalog.provider != "halopsa":
        raise HTTPException(
            status_code=400,
            detail=f"Ticket creation is not supported for provider '{catalog.provider}' yet.",
        )
    connection = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == catalog.provider,
            TenantIntegrationConnection.enabled.is_(True),
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Ticket provider integration not configured")

    missing = _missing_required_fields(
        catalog, dict(connection.config or {}), set(connection.secrets_enc or {})
    )
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Missing required integration fields",
                "missing_fields": missing,
            },
        )

    title = (payload.title or "").strip() or f"[Baseliner] {finding.title}"
    description = (payload.description or "").strip()
    if not description:
        description = (
            f"Baseliner finding: {finding.title}\n"
            f"Key: {finding.finding_key}\n"
            f"Control: {finding.control_id or 'unknown'}\n"
            f"Severity: {finding.severity}\n"
            f"Asset: {finding.asset_external_id or 'unknown'}\n"
            f"Status: {finding.status}"
        )
    severity = (payload.severity or finding.severity or "medium").strip().lower()
    if severity not in {"low", "medium", "high", "critical"}:
        severity = "medium"

    try:
        ticket = create_provider_ticket(
            provider=catalog.provider,
            config=dict(connection.config or {}),
            secrets=_decrypted_connection_secrets_or_409(connection),
            title=title,
            description=description,
            severity=severity,
            finding_key=finding.finding_key,
            timeout_seconds=max(5, int(settings.integration_worker_m365_timeout_seconds)),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Ticket creation failed: {exc}") from exc

    evidence = dict(finding.evidence or {})
    tickets = evidence.get("tickets")
    if not isinstance(tickets, list):
        tickets = []
    ticket_event = {
        "provider": ticket.provider,
        "ticket_id": ticket.ticket_id,
        "ticket_url": ticket.ticket_url,
        "status": ticket.status,
        "title": title,
        "severity": severity,
        "created_at": utcnow().isoformat(),
        "created_by": actor,
        "raw": ticket.raw,
    }
    tickets.append(ticket_event)
    evidence["tickets"] = tickets[-20:]
    evidence["last_ticket"] = ticket_event
    finding.evidence = evidence
    finding.status = "in_progress" if finding.status == "open" else finding.status
    finding.last_seen_at = utcnow()
    db.add(finding)

    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="integration.finding.ticket",
        target_type="integration_finding",
        target_id=str(finding.id),
        data={
            "provider": catalog.provider,
            "finding_provider": finding.provider,
            "finding_key": finding.finding_key,
            "ticket_id": ticket.ticket_id,
            "ticket_url": ticket.ticket_url,
            "ticket_status": ticket.status,
        },
    )
    db.commit()

    return CreateIntegrationFindingTicketResponse(
        finding_id=str(finding.id),
        provider=ticket.provider,  # type: ignore[arg-type]
        ticket_id=ticket.ticket_id,
        ticket_url=ticket.ticket_url,
        status=ticket.status,
    )


@router.post(
    "/admin/integrations/findings/{finding_id}/remediate",
    response_model=RemediateIntegrationFindingResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def remediate_integration_finding(
    request: Request,
    payload: RemediateIntegrationFindingRequest,
    finding_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediateIntegrationFindingResponse:
    try:
        finding_uuid = uuid.UUID(finding_id)
        policy_uuid = uuid.UUID(payload.policy_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid UUID in request") from exc

    finding = db.scalar(
        select(TenantIntegrationFinding).where(
            TenantIntegrationFinding.id == finding_uuid,
            TenantIntegrationFinding.tenant_id == tenant.id,
        )
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")

    policy = db.scalar(
        select(Policy).where(
            Policy.id == policy_uuid,
            Policy.tenant_id == tenant.id,
            Policy.is_active.is_(True),
        )
    )
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")

    remediation_result = _apply_policy_remediation(
        db,
        tenant=tenant,
        policy=policy,
        requested_target_device_ids=list(payload.target_device_ids or []),
        default_target_device_ids=None,
        mode_value=payload.mode,
        priority=int(payload.priority),
        allow_all_devices_if_empty=True,
        empty_target_detail="No target devices available",
    )
    queued_followup_sweeps = _queue_followup_sweeps(
        db,
        tenant=tenant,
        actor=actor,
        device_ids=list(remediation_result["affected_device_ids"]),
        source="integration.finding.remediate",
        reason=payload.reason
        or f"Follow-up sweep after policy remediation for finding {finding.finding_key}",
    )

    remediation_started_at = utcnow()
    compliance_sync: dict[str, Any] | None = None
    scorecard_connection = db.scalar(
        select(TenantIntegrationConnection).where(
            TenantIntegrationConnection.tenant_id == tenant.id,
            TenantIntegrationConnection.provider == "compliancescorecard",
            TenantIntegrationConnection.enabled.is_(True),
        )
    )
    if scorecard_connection is not None:
        scorecard_catalog = _provider_or_404("compliancescorecard")
        missing_scorecard = _missing_required_fields(
            scorecard_catalog,
            dict(scorecard_connection.config or {}),
            set(scorecard_connection.secrets_enc or {}),
        )
        if missing_scorecard:
            compliance_sync = {
                "status": "skipped",
                "reason": "missing_required_fields",
                "missing_fields": missing_scorecard,
            }
        else:
            try:
                response = push_compliance_scorecard_remediation_status(
                    config=dict(scorecard_connection.config or {}),
                    secrets=_decrypted_connection_secrets_or_409(scorecard_connection),
                    finding_key=finding.finding_key,
                    payload={
                        "status": "in_progress",
                        "provider": finding.provider,
                        "control_id": finding.control_id,
                        "policy_id": str(policy.id),
                        "policy_name": policy.name,
                        "mode": payload.mode,
                        "priority": int(payload.priority),
                        "targeted_device_count": remediation_result["targeted_device_count"],
                        "assigned_count": remediation_result["assigned_count"],
                        "updated_count": remediation_result["updated_count"],
                        "requested_by": actor,
                        "requested_at": remediation_started_at.isoformat(),
                    },
                    timeout_seconds=max(5, int(settings.integration_worker_m365_timeout_seconds)),
                )
                compliance_sync = {
                    "status": "sent",
                    "provider": "compliancescorecard",
                    "response": response,
                }
            except Exception as exc:
                compliance_sync = {
                    "status": "error",
                    "provider": "compliancescorecard",
                    "error": str(exc),
                }

    finding.status = "in_progress"
    remediation_event = {
        "policy_id": str(policy.id),
        "policy_name": policy.name,
        "mode": payload.mode,
        "priority": int(payload.priority),
        "reason": payload.reason,
        "requested_by": actor,
        "requested_at": remediation_started_at.isoformat(),
        "targeted_device_count": remediation_result["targeted_device_count"],
        "assigned_count": remediation_result["assigned_count"],
        "updated_count": remediation_result["updated_count"],
        "skipped_unsupported_count": remediation_result["skipped_unsupported_count"],
        "skipped_not_found_count": remediation_result["skipped_not_found_count"],
        "queued_followup_sweeps": queued_followup_sweeps,
    }
    if compliance_sync is not None:
        remediation_event["compliancescorecard"] = compliance_sync
    finding.evidence = {
        **dict(finding.evidence or {}),
        "last_remediation": remediation_event,
    }
    db.add(finding)

    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="integration.finding.remediate",
        target_type="integration_finding",
        target_id=str(finding.id),
        data={
            "provider": finding.provider,
            "control_id": finding.control_id,
            "policy_id": str(policy.id),
            "policy_name": policy.name,
            "mode": payload.mode,
            "priority": int(payload.priority),
            "targeted_device_count": remediation_result["targeted_device_count"],
            "assigned_count": remediation_result["assigned_count"],
            "updated_count": remediation_result["updated_count"],
            "skipped_unsupported_count": remediation_result["skipped_unsupported_count"],
            "skipped_not_found_count": remediation_result["skipped_not_found_count"],
            "queued_followup_sweeps": queued_followup_sweeps,
            "compliancescorecard_sync": compliance_sync,
        },
    )
    db.commit()

    return RemediateIntegrationFindingResponse(
        finding_id=str(finding.id),
        policy_id=str(policy.id),
        mode=payload.mode,
        priority=int(payload.priority),
        targeted_device_count=int(remediation_result["targeted_device_count"]),
        assigned_count=int(remediation_result["assigned_count"]),
        updated_count=int(remediation_result["updated_count"]),
        skipped_unsupported_count=int(remediation_result["skipped_unsupported_count"]),
        skipped_not_found_count=int(remediation_result["skipped_not_found_count"]),
        affected_device_ids=list(remediation_result["affected_device_ids"]),
        skipped_unsupported_device_ids=list(remediation_result["skipped_unsupported_device_ids"]),
        skipped_not_found_device_ids=list(remediation_result["skipped_not_found_device_ids"]),
    )


@router.post(
    "/admin/integrations/insights/{insight_id}/remediate",
    response_model=RemediateIntegrationInsightResponse,
    dependencies=[Depends(require_admin_scope(AdminScope.tenant_admin))],
)
def remediate_integration_insight(
    request: Request,
    payload: RemediateIntegrationInsightRequest,
    insight_id: str = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediateIntegrationInsightResponse:
    try:
        insight_uuid = uuid.UUID(insight_id)
        policy_uuid = uuid.UUID(payload.policy_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid UUID in request") from exc

    insight = db.scalar(
        select(TenantIntegrationInsight).where(
            TenantIntegrationInsight.id == insight_uuid,
            TenantIntegrationInsight.tenant_id == tenant.id,
        )
    )
    if insight is None:
        raise HTTPException(status_code=404, detail="Insight not found")

    policy = db.scalar(
        select(Policy).where(
            Policy.id == policy_uuid,
            Policy.tenant_id == tenant.id,
            Policy.is_active.is_(True),
        )
    )
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")

    evidence = dict(insight.evidence or {})
    matched_device_ids = [
        str(raw) for raw in (evidence.get("matched_device_ids") or []) if str(raw or "").strip()
    ]
    remediation_result = _apply_policy_remediation(
        db,
        tenant=tenant,
        policy=policy,
        requested_target_device_ids=list(payload.target_device_ids or []),
        default_target_device_ids=matched_device_ids,
        mode_value=payload.mode,
        priority=int(payload.priority),
        allow_all_devices_if_empty=False,
        empty_target_detail="Insight has no matched devices; select target devices explicitly.",
    )
    queued_followup_sweeps = _queue_followup_sweeps(
        db,
        tenant=tenant,
        actor=actor,
        device_ids=list(remediation_result["affected_device_ids"]),
        source="integration.insight.remediate",
        reason=payload.reason
        or f"Follow-up sweep after update remediation for insight {insight.insight_key}",
    )

    remediation_started_at = utcnow()
    insight.status = "remediating"
    insight.evidence = {
        **evidence,
        "last_remediation": {
            "policy_id": str(policy.id),
            "policy_name": policy.name,
            "mode": payload.mode,
            "priority": int(payload.priority),
            "reason": payload.reason,
            "requested_by": actor,
            "requested_at": remediation_started_at.isoformat(),
            "targeted_device_count": remediation_result["targeted_device_count"],
            "assigned_count": remediation_result["assigned_count"],
            "updated_count": remediation_result["updated_count"],
            "skipped_unsupported_count": remediation_result["skipped_unsupported_count"],
            "skipped_not_found_count": remediation_result["skipped_not_found_count"],
            "queued_followup_sweeps": queued_followup_sweeps,
        },
    }
    db.add(insight)

    finding_ids = evidence.get("finding_ids")
    if isinstance(finding_ids, list):
        for raw in finding_ids:
            try:
                finding_uuid = uuid.UUID(str(raw))
            except Exception:
                continue
            finding = db.get(TenantIntegrationFinding, finding_uuid)
            if finding is None or finding.tenant_id != tenant.id:
                continue
            if finding.status == "open":
                finding.status = "in_progress"
            finding.evidence = {
                **dict(finding.evidence or {}),
                "last_remediation": {
                    "insight_id": str(insight.id),
                    "policy_id": str(policy.id),
                    "policy_name": policy.name,
                    "requested_at": remediation_started_at.isoformat(),
                    "requested_by": actor,
                },
            }
            db.add(finding)

    emit_admin_audit(
        db.db,
        request,
        tenant_id=tenant.id,
        actor_id=actor,
        action="integration.insight.remediate",
        target_type="integration_insight",
        target_id=str(insight.id),
        data={
            "provider": insight.provider,
            "insight_key": insight.insight_key,
            "policy_id": str(policy.id),
            "policy_name": policy.name,
            "mode": payload.mode,
            "priority": int(payload.priority),
            "targeted_device_count": remediation_result["targeted_device_count"],
            "assigned_count": remediation_result["assigned_count"],
            "updated_count": remediation_result["updated_count"],
            "skipped_unsupported_count": remediation_result["skipped_unsupported_count"],
            "skipped_not_found_count": remediation_result["skipped_not_found_count"],
            "queued_followup_sweeps": queued_followup_sweeps,
        },
    )
    db.commit()

    return RemediateIntegrationInsightResponse(
        insight_id=str(insight.id),
        policy_id=str(policy.id),
        mode=payload.mode,
        priority=int(payload.priority),
        targeted_device_count=int(remediation_result["targeted_device_count"]),
        assigned_count=int(remediation_result["assigned_count"]),
        updated_count=int(remediation_result["updated_count"]),
        skipped_unsupported_count=int(remediation_result["skipped_unsupported_count"]),
        skipped_not_found_count=int(remediation_result["skipped_not_found_count"]),
        affected_device_ids=list(remediation_result["affected_device_ids"]),
        skipped_unsupported_device_ids=list(remediation_result["skipped_unsupported_device_ids"]),
        skipped_not_found_device_ids=list(remediation_result["skipped_not_found_device_ids"]),
    )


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
