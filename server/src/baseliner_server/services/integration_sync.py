from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Select, asc, case, desc, func, select, update
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.core.oidc_secrets import decrypt_secret
from baseliner_server.db.models import (
    TenantIntegrationAsset,
    TenantIntegrationConnection,
    TenantIntegrationFinding,
    TenantIntegrationSyncRun,
)
from baseliner_server.services.m365_graph import M365ClientCredentials, MicrosoftGraphClient


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_status(value: Any) -> str:
    return str(value or "unknown").strip().lower() or "unknown"


def list_sync_runs_stmt(*, tenant_id: uuid.UUID) -> Select[tuple[TenantIntegrationSyncRun]]:
    return (
        select(TenantIntegrationSyncRun)
        .where(TenantIntegrationSyncRun.tenant_id == tenant_id)
        .order_by(desc(TenantIntegrationSyncRun.created_at))
    )


def list_assets_stmt(*, tenant_id: uuid.UUID) -> Select[tuple[TenantIntegrationAsset]]:
    return (
        select(TenantIntegrationAsset)
        .where(TenantIntegrationAsset.tenant_id == tenant_id)
        .order_by(desc(TenantIntegrationAsset.last_seen_at))
    )


def list_findings_stmt(*, tenant_id: uuid.UUID) -> Select[tuple[TenantIntegrationFinding]]:
    return (
        select(TenantIntegrationFinding)
        .where(TenantIntegrationFinding.tenant_id == tenant_id)
        .order_by(desc(TenantIntegrationFinding.last_seen_at))
    )


def enqueue_sync_job(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    connection: TenantIntegrationConnection,
    sync_type: str,
    trigger: str,
    reason: str | None,
    requested_by: str | None,
) -> TenantIntegrationSyncRun:
    job = TenantIntegrationSyncRun(
        tenant_id=tenant_id,
        connection_id=connection.id,
        provider=connection.provider,
        sync_type=(sync_type or "full").strip() or "full",
        trigger=(trigger or "manual").strip() or "manual",
        status="pending",
        reason=(reason or "").strip() or None,
        stats={},
        requested_by=requested_by,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def claim_next_pending_sync_job(db: Session) -> TenantIntegrationSyncRun | None:
    candidate_id = db.scalar(
        select(TenantIntegrationSyncRun.id)
        .where(TenantIntegrationSyncRun.status == "pending")
        .order_by(asc(TenantIntegrationSyncRun.created_at))
        .limit(1)
    )
    if candidate_id is None:
        return None

    now = _utcnow()
    claimed = db.execute(
        update(TenantIntegrationSyncRun)
        .where(
            TenantIntegrationSyncRun.id == candidate_id,
            TenantIntegrationSyncRun.status == "pending",
        )
        .values(status="running", started_at=now, finished_at=None, error_summary=None)
    )
    if int(claimed.rowcount or 0) == 0:
        db.rollback()
        return None
    db.commit()
    return db.get(TenantIntegrationSyncRun, candidate_id)


def _upsert_asset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    connection_id: uuid.UUID,
    provider: str,
    asset_type: str,
    external_id: str,
    display_name: str | None,
    status: str | None,
    raw: dict[str, Any],
) -> tuple[TenantIntegrationAsset, bool]:
    row = db.scalar(
        select(TenantIntegrationAsset).where(
            TenantIntegrationAsset.tenant_id == tenant_id,
            TenantIntegrationAsset.provider == provider,
            TenantIntegrationAsset.asset_type == asset_type,
            TenantIntegrationAsset.external_id == external_id,
        )
    )
    now = _utcnow()
    if row is None:
        row = TenantIntegrationAsset(
            tenant_id=tenant_id,
            connection_id=connection_id,
            provider=provider,
            asset_type=asset_type,
            external_id=external_id,
            display_name=display_name,
            status=status,
            raw=raw,
            discovered_at=now,
            last_seen_at=now,
        )
        db.add(row)
        return row, True

    row.connection_id = connection_id
    row.display_name = display_name
    row.status = status
    row.raw = raw
    row.last_seen_at = now
    db.add(row)
    return row, False


def _upsert_finding(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    connection_id: uuid.UUID,
    provider: str,
    finding_key: str,
    control_id: str,
    title: str,
    severity: str,
    status: str,
    asset_external_id: str | None,
    evidence: dict[str, Any],
) -> tuple[TenantIntegrationFinding, bool]:
    row = db.scalar(
        select(TenantIntegrationFinding).where(
            TenantIntegrationFinding.tenant_id == tenant_id,
            TenantIntegrationFinding.provider == provider,
            TenantIntegrationFinding.finding_key == finding_key,
        )
    )
    now = _utcnow()
    if row is None:
        row = TenantIntegrationFinding(
            tenant_id=tenant_id,
            connection_id=connection_id,
            provider=provider,
            finding_key=finding_key,
            control_id=control_id,
            title=title,
            severity=severity,
            status=status,
            asset_external_id=asset_external_id,
            evidence=evidence,
            first_seen_at=now,
            last_seen_at=now,
        )
        db.add(row)
        return row, True

    row.connection_id = connection_id
    row.control_id = control_id
    row.title = title
    row.severity = severity
    row.status = status
    row.asset_external_id = asset_external_id
    row.evidence = evidence
    row.last_seen_at = now
    db.add(row)
    return row, False


def _synthetic_inventory() -> dict[str, list[dict[str, Any]]]:
    now = _utcnow().isoformat()
    return {
        "entra_users": [
            {
                "id": "stub-user-1",
                "displayName": "Stub Operator",
                "userPrincipalName": "stub.operator@example.com",
                "accountEnabled": True,
            }
        ],
        "entra_groups": [
            {
                "id": "stub-group-1",
                "displayName": "Stub Devices Group",
                "securityEnabled": True,
            }
        ],
        "entra_devices": [
            {
                "id": "stub-device-1",
                "displayName": "STUB-DEVICE-01",
                "accountEnabled": True,
            }
        ],
        "intune_managed_devices": [
            {
                "id": "stub-mdm-1",
                "deviceName": "STUB-DEVICE-01",
                "complianceState": "noncompliant",
                "operatingSystem": "Windows",
                "osVersion": "11.0",
                "managementState": "managed",
                "lastSyncDateTime": now,
            }
        ],
        "intune_device_configurations": [
            {
                "id": "stub-config-1",
                "displayName": "Baseline Configuration Profile",
                "lastModifiedDateTime": now,
            }
        ],
        "intune_device_compliance_policies": [
            {
                "id": "stub-cp-1",
                "displayName": "Windows Compliance Policy",
                "lastModifiedDateTime": now,
            }
        ],
    }


def _inventory_to_assets(
    *,
    inventory: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    mappings = {
        "entra_users": "entra_user",
        "entra_groups": "entra_group",
        "entra_devices": "entra_device",
        "intune_managed_devices": "intune_managed_device",
        "intune_device_configurations": "intune_device_configuration",
        "intune_device_compliance_policies": "intune_device_compliance_policy",
    }
    rows: list[dict[str, Any]] = []
    for source_key, asset_type in mappings.items():
        for item in inventory.get(source_key, []):
            if not isinstance(item, dict):
                continue
            external_id = str(item.get("id") or item.get("deviceId") or "").strip()
            if not external_id:
                continue
            display_name = str(
                item.get("displayName")
                or item.get("deviceName")
                or item.get("userPrincipalName")
                or external_id
            )
            status = str(
                item.get("complianceState")
                or item.get("managementState")
                or ("enabled" if bool(item.get("accountEnabled", True)) else "disabled")
            )
            rows.append(
                {
                    "asset_type": asset_type,
                    "external_id": external_id,
                    "display_name": display_name,
                    "status": _coerce_status(status),
                    "raw": item,
                }
            )
    return rows


def _inventory_to_findings(
    *,
    inventory: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for item in inventory.get("intune_managed_devices", []):
        if not isinstance(item, dict):
            continue
        external_id = str(item.get("id") or "").strip()
        if not external_id:
            continue
        compliance_state = _coerce_status(item.get("complianceState"))
        if compliance_state in {"compliant", "unknown"}:
            continue
        findings.append(
            {
                "finding_key": f"intune-managed-device:{external_id}:compliance",
                "control_id": "MS-INTUNE-DEVICE-COMPLIANCE",
                "title": "Intune managed device is non-compliant",
                "severity": "high",
                "status": "open",
                "asset_external_id": external_id,
                "evidence": {
                    "source": "intune_managed_devices",
                    "complianceState": item.get("complianceState"),
                    "deviceName": item.get("deviceName"),
                    "operatingSystem": item.get("operatingSystem"),
                    "osVersion": item.get("osVersion"),
                    "lastSyncDateTime": item.get("lastSyncDateTime"),
                },
            }
        )

    for item in inventory.get("entra_devices", []):
        if not isinstance(item, dict):
            continue
        external_id = str(item.get("id") or "").strip()
        if not external_id:
            continue
        enabled = item.get("accountEnabled")
        if enabled is not False:
            continue
        findings.append(
            {
                "finding_key": f"entra-device:{external_id}:disabled",
                "control_id": "MS-ENTRA-DEVICE-ACCOUNT-STATE",
                "title": "Entra device account is disabled",
                "severity": "medium",
                "status": "open",
                "asset_external_id": external_id,
                "evidence": {
                    "source": "entra_devices",
                    "displayName": item.get("displayName"),
                    "accountEnabled": enabled,
                    "approximateLastSignInDateTime": item.get("approximateLastSignInDateTime"),
                },
            }
        )

    return findings


def process_claimed_sync_job(db: Session, *, job: TenantIntegrationSyncRun) -> TenantIntegrationSyncRun:
    started = _utcnow()
    job.started_at = started
    job.status = "running"
    db.add(job)
    db.flush()

    connection = db.get(TenantIntegrationConnection, job.connection_id)
    if connection is None:
        job.status = "failed"
        job.error_summary = "integration connection not found"
        job.finished_at = _utcnow()
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

    stats = {
        "assets_fetched": 0,
        "assets_upserted": 0,
        "assets_updated": 0,
        "findings_upserted": 0,
        "findings_updated": 0,
    }

    try:
        inventory: dict[str, list[dict[str, Any]]]
        if connection.provider == "microsoft365":
            if settings.integration_worker_stub_mode:
                inventory = _synthetic_inventory()
            else:
                config = dict(connection.config or {})
                secrets = dict(connection.secrets_enc or {})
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
                    raise RuntimeError("microsoft365 connection missing tenant_id/client_id/client_secret")
                client = MicrosoftGraphClient(
                    creds=M365ClientCredentials(
                        tenant_id=tenant_id,
                        client_id=client_id,
                        client_secret=client_secret,
                    ),
                    timeout_seconds=settings.integration_worker_m365_timeout_seconds,
                )
                inventory = client.fetch_inventory(
                    page_limit=settings.integration_worker_m365_page_limit
                )
        else:
            inventory = _synthetic_inventory()

        assets = _inventory_to_assets(inventory=inventory)
        stats["assets_fetched"] = len(assets)
        for item in assets:
            _, created = _upsert_asset(
                db,
                tenant_id=job.tenant_id,
                connection_id=connection.id,
                provider=connection.provider,
                asset_type=str(item["asset_type"]),
                external_id=str(item["external_id"]),
                display_name=str(item.get("display_name") or "") or None,
                status=str(item.get("status") or "") or None,
                raw=dict(item.get("raw") or {}),
            )
            if created:
                stats["assets_upserted"] += 1
            else:
                stats["assets_updated"] += 1

        findings = _inventory_to_findings(inventory=inventory)
        for finding in findings:
            _, created = _upsert_finding(
                db,
                tenant_id=job.tenant_id,
                connection_id=connection.id,
                provider=connection.provider,
                finding_key=str(finding["finding_key"]),
                control_id=str(finding["control_id"]),
                title=str(finding["title"]),
                severity=str(finding["severity"]),
                status=str(finding["status"]),
                asset_external_id=str(finding.get("asset_external_id") or "") or None,
                evidence=dict(finding.get("evidence") or {}),
            )
            if created:
                stats["findings_upserted"] += 1
            else:
                stats["findings_updated"] += 1

        now = _utcnow()
        connection.status = "connected"
        connection.last_sync_at = now
        connection.last_sync_status = "ok"
        connection.last_sync_message = (
            f"Synced {stats['assets_fetched']} assets, {len(findings)} findings."
        )
        job.status = "completed"
        job.stats = stats
        job.error_summary = None
        job.finished_at = now
        db.add(connection)
        db.add(job)
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        now = _utcnow()
        connection.status = "error"
        connection.last_sync_at = now
        connection.last_sync_status = "error"
        connection.last_sync_message = str(exc)
        job.status = "failed"
        job.error_summary = str(exc)
        job.stats = stats
        job.finished_at = now
        db.add(connection)
        db.add(job)
        db.commit()
        db.refresh(job)
        return job


def process_pending_sync_jobs(db: Session, *, max_jobs: int = 1) -> int:
    processed = 0
    for _ in range(max(1, int(max_jobs))):
        job = claim_next_pending_sync_job(db)
        if job is None:
            break
        process_claimed_sync_job(db, job=job)
        processed += 1
    return processed


def list_control_mappings(db: Session, *, tenant_id: uuid.UUID, provider: str | None = None) -> list[dict[str, Any]]:
    query = select(
        TenantIntegrationFinding.control_id,
        TenantIntegrationFinding.provider,
        func.count().label("count_total"),
        func.sum(case((TenantIntegrationFinding.status == "open", 1), else_=0)).label(
            "count_open"
        ),
    ).where(TenantIntegrationFinding.tenant_id == tenant_id)
    if provider:
        query = query.where(TenantIntegrationFinding.provider == provider)
    query = query.group_by(
        TenantIntegrationFinding.control_id,
        TenantIntegrationFinding.provider,
    )

    rows = db.execute(query).all()
    out: list[dict[str, Any]] = []
    for control_id, row_provider, count_total, count_open in rows:
        if not control_id:
            continue
        sample_assets = [
            asset_id
            for (asset_id,) in db.execute(
                select(TenantIntegrationFinding.asset_external_id)
                .where(
                    TenantIntegrationFinding.tenant_id == tenant_id,
                    TenantIntegrationFinding.control_id == control_id,
                    TenantIntegrationFinding.provider == row_provider,
                )
                .order_by(desc(TenantIntegrationFinding.last_seen_at))
                .limit(3)
            ).all()
            if asset_id
        ]
        out.append(
            {
                "provider": str(row_provider),
                "control_id": str(control_id),
                "title": str(control_id).replace("-", " ").title(),
                "finding_count": int(count_total or 0),
                "open_count": int(count_open or 0),
                "sample_assets": sample_assets,
            }
        )
    out.sort(key=lambda item: (item["provider"], item["control_id"]))
    return out
