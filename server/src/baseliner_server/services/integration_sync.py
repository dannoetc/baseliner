from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from hashlib import sha1
from typing import Any

from sqlalchemy import Select, and_, asc, case, desc, func, or_, select, update
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.core.integration_secrets import (
    IntegrationSecretError,
    decrypt_secret,
    looks_encrypted_secret,
)
from baseliner_server.db.models import (
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
    DeviceStatus,
    TenantIntegrationAsset,
    TenantIntegrationConnection,
    TenantIntegrationFinding,
    TenantIntegrationInsight,
    TenantIntegrationSyncRun,
)
from baseliner_server.observability.metrics import record_integration_sync_job
from baseliner_server.services.defender_client import (
    DefenderClient,
    DefenderClientCredentials,
)
from baseliner_server.services.defender_normalization import (
    build_defender_insights,
    normalize_defender_assets,
    normalize_defender_findings,
)
from baseliner_server.services.integration_providers import fetch_external_inventory
from baseliner_server.services.m365_graph import M365ClientCredentials, MicrosoftGraphClient
from baseliner_server.services.policy_cache import mark_device_policies_invalidated


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _lease_seconds() -> int:
    return max(30, int(settings.integration_worker_max_job_runtime_seconds))


def _coerce_status(value: Any) -> str:
    return str(value or "unknown").strip().lower() or "unknown"


def _decrypted_secrets(raw: dict[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in dict(raw or {}).items():
        text = str(value or "").strip()
        if not text:
            continue
        try:
            out[key] = decrypt_secret(text).strip()
        except Exception as exc:
            if looks_encrypted_secret(text):
                if isinstance(exc, IntegrationSecretError):
                    raise exc
                raise RuntimeError(
                    f"Integration secret '{key}' is encrypted but could not be decrypted. "
                    "Re-save the secret or restore INTEGRATION_SECRET_KEY/OIDC_SECRET_KEY."
                ) from exc
            out[key] = text
    return out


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


def list_insights_stmt(*, tenant_id: uuid.UUID) -> Select[tuple[TenantIntegrationInsight]]:
    return (
        select(TenantIntegrationInsight)
        .where(TenantIntegrationInsight.tenant_id == tenant_id)
        .order_by(
            desc(TenantIntegrationInsight.priority_score),
            desc(TenantIntegrationInsight.last_seen_at),
        )
    )


def integration_worker_status(db: Session, *, tenant_id: uuid.UUID) -> dict[str, Any]:
    now = _utcnow()
    pending_count = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationSyncRun)
            .where(
                TenantIntegrationSyncRun.tenant_id == tenant_id,
                TenantIntegrationSyncRun.status == "pending",
            )
        )
        or 0
    )
    running_count = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationSyncRun)
            .where(
                TenantIntegrationSyncRun.tenant_id == tenant_id,
                TenantIntegrationSyncRun.status == "running",
            )
        )
        or 0
    )
    stale_running_count = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationSyncRun)
            .where(
                TenantIntegrationSyncRun.tenant_id == tenant_id,
                TenantIntegrationSyncRun.status == "running",
                or_(
                    and_(
                        TenantIntegrationSyncRun.lease_expires_at.is_not(None),
                        TenantIntegrationSyncRun.lease_expires_at < now,
                    ),
                    and_(
                        TenantIntegrationSyncRun.started_at.is_not(None),
                        TenantIntegrationSyncRun.started_at
                        < datetime.fromtimestamp(
                            now.timestamp() - _lease_seconds(),
                            tz=timezone.utc,
                        ),
                    ),
                ),
            )
        )
        or 0
    )
    oldest_pending_at = db.scalar(
        select(func.min(TenantIntegrationSyncRun.available_at)).where(
            TenantIntegrationSyncRun.tenant_id == tenant_id,
            TenantIntegrationSyncRun.status == "pending",
        )
    )
    last_completed_at = db.scalar(
        select(func.max(TenantIntegrationSyncRun.finished_at)).where(
            TenantIntegrationSyncRun.tenant_id == tenant_id,
            TenantIntegrationSyncRun.status == "completed",
        )
    )

    return {
        "pending": pending_count,
        "running": running_count,
        "stale_running": stale_running_count,
        "oldest_pending_at": oldest_pending_at,
        "last_completed_at": last_completed_at,
        "schedule_enabled": bool(settings.integration_worker_schedule_enabled),
        "schedule_interval_seconds": int(settings.integration_worker_schedule_interval_seconds),
        "retry_schedule_seconds": list(settings.integration_worker_retry_schedule_seconds),
        "max_attempts": int(settings.integration_worker_max_attempts),
    }


def integration_queue_depth(db: Session) -> tuple[int, int]:
    pending = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationSyncRun)
            .where(TenantIntegrationSyncRun.status == "pending")
        )
        or 0
    )
    running = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationSyncRun)
            .where(TenantIntegrationSyncRun.status == "running")
        )
        or 0
    )
    return pending, running


def enqueue_sync_job(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    connection: TenantIntegrationConnection,
    sync_type: str,
    trigger: str,
    reason: str | None,
    requested_by: str | None,
) -> tuple[TenantIntegrationSyncRun, bool]:
    sync_type_value = (sync_type or "full").strip() or "full"
    trigger_value = (trigger or "manual").strip() or "manual"

    existing = db.scalar(
        select(TenantIntegrationSyncRun)
        .where(
            TenantIntegrationSyncRun.tenant_id == tenant_id,
            TenantIntegrationSyncRun.connection_id == connection.id,
            TenantIntegrationSyncRun.sync_type == sync_type_value,
            TenantIntegrationSyncRun.status.in_(["pending", "running"]),
        )
        .order_by(desc(TenantIntegrationSyncRun.created_at))
    )
    if existing is not None:
        return existing, False

    job = TenantIntegrationSyncRun(
        tenant_id=tenant_id,
        connection_id=connection.id,
        provider=connection.provider,
        sync_type=sync_type_value,
        trigger=trigger_value,
        status="pending",
        attempt=1,
        reason=(reason or "").strip() or None,
        stats={},
        requested_by=requested_by,
        available_at=_utcnow(),
        lease_owner=None,
        lease_expires_at=None,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job, True


def claim_next_pending_sync_job(
    db: Session,
    *,
    lease_owner: str,
    excluded_tenant_ids: set[uuid.UUID] | None = None,
) -> TenantIntegrationSyncRun | None:
    now = _utcnow()
    candidate_id = _select_pending_sync_job_candidate_id(
        db,
        now=now,
        excluded_tenant_ids=excluded_tenant_ids or set(),
    )
    if candidate_id is None:
        return None

    lease_expires_at = datetime.fromtimestamp(
        now.timestamp() + _lease_seconds(),
        tz=timezone.utc,
    )
    claimed = db.execute(
        update(TenantIntegrationSyncRun)
        .execution_options(synchronize_session=False)
        .where(
            TenantIntegrationSyncRun.id == candidate_id,
            TenantIntegrationSyncRun.status == "pending",
            TenantIntegrationSyncRun.available_at <= now,
            or_(
                TenantIntegrationSyncRun.lease_expires_at.is_(None),
                TenantIntegrationSyncRun.lease_expires_at < now,
            ),
        )
        .values(
            status="running",
            started_at=now,
            finished_at=None,
            error_summary=None,
            lease_owner=(lease_owner or "")[:128] or "worker",
            lease_expires_at=lease_expires_at,
        )
    )
    if int(claimed.rowcount or 0) == 0:
        db.rollback()
        return None
    db.commit()
    return db.get(TenantIntegrationSyncRun, candidate_id)


def _select_pending_sync_job_candidate_id(
    db: Session,
    *,
    now: datetime,
    excluded_tenant_ids: set[uuid.UUID],
) -> uuid.UUID | None:
    for require_no_running_tenant in (True, False):
        candidate_id = db.scalar(
            _pending_sync_job_candidate_stmt(
                now=now,
                excluded_tenant_ids=excluded_tenant_ids,
                require_no_running_tenant=require_no_running_tenant,
            )
        )
        if candidate_id is not None:
            return candidate_id
    return None


def _pending_sync_job_candidate_stmt(
    *,
    now: datetime,
    excluded_tenant_ids: set[uuid.UUID],
    require_no_running_tenant: bool,
) -> Select[tuple[uuid.UUID]]:
    pending_head = _pending_sync_job_heads_subquery(
        now=now,
        excluded_tenant_ids=excluded_tenant_ids,
    )
    tenant_last_served = _tenant_last_served_subquery()
    running_tenants = _running_sync_job_tenants_subquery(now=now)
    stmt = (
        select(pending_head.c.id)
        .select_from(
            pending_head.outerjoin(
                tenant_last_served,
                tenant_last_served.c.tenant_id == pending_head.c.tenant_id,
            )
        )
        .order_by(
            case((tenant_last_served.c.last_served_at.is_(None), 0), else_=1),
            asc(tenant_last_served.c.last_served_at),
            asc(pending_head.c.available_at),
            asc(pending_head.c.created_at),
            asc(pending_head.c.id),
        )
        .limit(1)
    )
    if require_no_running_tenant:
        stmt = stmt.outerjoin(
            running_tenants,
            running_tenants.c.tenant_id == pending_head.c.tenant_id,
        ).where(running_tenants.c.tenant_id.is_(None))
    return stmt


def _pending_sync_job_heads_subquery(
    *,
    now: datetime,
    excluded_tenant_ids: set[uuid.UUID],
):
    eligible = (
        select(
            TenantIntegrationSyncRun.id.label("id"),
            TenantIntegrationSyncRun.tenant_id.label("tenant_id"),
            TenantIntegrationSyncRun.available_at.label("available_at"),
            TenantIntegrationSyncRun.created_at.label("created_at"),
            func.row_number()
            .over(
                partition_by=TenantIntegrationSyncRun.tenant_id,
                order_by=(
                    asc(TenantIntegrationSyncRun.available_at),
                    asc(TenantIntegrationSyncRun.created_at),
                    asc(TenantIntegrationSyncRun.id),
                ),
            )
            .label("tenant_rank"),
        )
        .where(
            TenantIntegrationSyncRun.status == "pending",
            TenantIntegrationSyncRun.available_at <= now,
            or_(
                TenantIntegrationSyncRun.lease_expires_at.is_(None),
                TenantIntegrationSyncRun.lease_expires_at < now,
            ),
        )
    )
    if excluded_tenant_ids:
        eligible = eligible.where(
            TenantIntegrationSyncRun.tenant_id.notin_(sorted(excluded_tenant_ids, key=str))
        )
    eligible_subquery = eligible.subquery()
    return (
        select(
            eligible_subquery.c.id,
            eligible_subquery.c.tenant_id,
            eligible_subquery.c.available_at,
            eligible_subquery.c.created_at,
        )
        .where(eligible_subquery.c.tenant_rank == 1)
        .subquery()
    )


def _tenant_last_served_subquery():
    return (
        select(
            TenantIntegrationSyncRun.tenant_id.label("tenant_id"),
            func.max(
                func.coalesce(
                    TenantIntegrationSyncRun.started_at,
                    TenantIntegrationSyncRun.finished_at,
                    TenantIntegrationSyncRun.created_at,
                )
            ).label("last_served_at"),
        )
        .where(TenantIntegrationSyncRun.started_at.is_not(None))
        .group_by(TenantIntegrationSyncRun.tenant_id)
        .subquery()
    )


def _running_sync_job_tenants_subquery(*, now: datetime):
    return (
        select(TenantIntegrationSyncRun.tenant_id.label("tenant_id"))
        .where(
            TenantIntegrationSyncRun.status == "running",
            or_(
                TenantIntegrationSyncRun.lease_expires_at.is_(None),
                TenantIntegrationSyncRun.lease_expires_at >= now,
            ),
        )
        .distinct()
        .subquery()
    )


def claim_sync_job_by_id(
    db: Session, *, job_id: uuid.UUID, lease_owner: str
) -> TenantIntegrationSyncRun | None:
    now = _utcnow()
    lease_expires_at = datetime.fromtimestamp(
        now.timestamp() + _lease_seconds(),
        tz=timezone.utc,
    )
    claimed = db.execute(
        update(TenantIntegrationSyncRun)
        .execution_options(synchronize_session=False)
        .where(
            TenantIntegrationSyncRun.id == job_id,
            TenantIntegrationSyncRun.status == "pending",
            TenantIntegrationSyncRun.available_at <= now,
            or_(
                TenantIntegrationSyncRun.lease_expires_at.is_(None),
                TenantIntegrationSyncRun.lease_expires_at < now,
            ),
        )
        .values(
            status="running",
            started_at=now,
            finished_at=None,
            error_summary=None,
            lease_owner=(lease_owner or "")[:128] or "worker",
            lease_expires_at=lease_expires_at,
        )
    )
    if int(claimed.rowcount or 0) == 0:
        db.rollback()
        return None
    db.commit()
    return db.get(TenantIntegrationSyncRun, job_id)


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


def _connection_schedule_jitter_seconds(connection_id: uuid.UUID) -> int:
    max_jitter = max(0, int(settings.integration_worker_schedule_jitter_seconds))
    if max_jitter == 0:
        return 0
    digest = sha1(str(connection_id).encode("utf-8")).digest()
    return int.from_bytes(digest[:2], byteorder="big") % (max_jitter + 1)


def reap_stale_running_jobs(
    db: Session,
    *,
    lease_owner: str | None = None,
) -> int:
    now = _utcnow()
    stale = db.scalars(
        select(TenantIntegrationSyncRun).where(
            TenantIntegrationSyncRun.status == "running",
            or_(
                and_(
                    TenantIntegrationSyncRun.lease_expires_at.is_not(None),
                    TenantIntegrationSyncRun.lease_expires_at < now,
                ),
                and_(
                    TenantIntegrationSyncRun.started_at.is_not(None),
                    TenantIntegrationSyncRun.started_at
                    < datetime.fromtimestamp(
                        now.timestamp() - _lease_seconds(),
                        tz=timezone.utc,
                    ),
                ),
            ),
        )
    ).all()
    if not stale:
        return 0

    for job in stale:
        job.status = "failed"
        job.error_summary = "integration sync job timed out and was reaped"
        job.finished_at = now
        job.lease_owner = lease_owner
        job.lease_expires_at = now
        db.add(job)

        connection = db.get(TenantIntegrationConnection, job.connection_id)
        if connection is not None:
            connection.status = "error"
            connection.last_sync_status = "error"
            connection.last_sync_at = now
            connection.last_sync_message = "Last sync timed out and was marked failed."
            db.add(connection)
        record_integration_sync_job(
            outcome="reaped",
            provider=job.provider,
            trigger=job.trigger,
        )
    db.commit()
    return len(stale)


def enqueue_due_scheduled_sync_jobs(db: Session, *, max_jobs: int) -> int:
    if not settings.integration_worker_schedule_enabled:
        return 0

    now = _utcnow()
    interval_seconds = max(60, int(settings.integration_worker_schedule_interval_seconds))
    queued = 0

    connections = db.scalars(
        select(TenantIntegrationConnection)
        .where(
            TenantIntegrationConnection.enabled.is_(True),
            TenantIntegrationConnection.status.in_(["connected", "pending", "error"]),
        )
        .order_by(asc(TenantIntegrationConnection.updated_at))
        .limit(max(1, int(max_jobs)) * 3)
    ).all()

    for connection in connections:
        if queued >= max_jobs:
            break
        has_inflight = db.scalar(
            select(func.count())
            .select_from(TenantIntegrationSyncRun)
            .where(
                TenantIntegrationSyncRun.connection_id == connection.id,
                TenantIntegrationSyncRun.status.in_(["pending", "running"]),
            )
        )
        if int(has_inflight or 0) > 0:
            continue

        jitter_seconds = _connection_schedule_jitter_seconds(connection.id)
        threshold_seconds = max(60, interval_seconds + jitter_seconds)
        if connection.last_sync_at is not None:
            age_seconds = max(0, int((now - connection.last_sync_at).total_seconds()))
            if age_seconds < threshold_seconds:
                continue

        _, created = enqueue_sync_job(
            db,
            tenant_id=connection.tenant_id,
            connection=connection,
            sync_type="full",
            trigger="scheduled",
            reason="scheduled_sync_due",
            requested_by="integration-worker",
        )
        if not created:
            continue

        connection.status = "pending"
        connection.last_sync_status = "pending"
        connection.last_sync_message = "Scheduled sync queued."
        connection.updated_at = now
        connection.updated_by = "integration-worker"
        db.add(connection)
        db.commit()
        queued += 1

    return queued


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


def _upsert_insight(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    connection_id: uuid.UUID,
    provider: str,
    insight_key: str,
    category: str,
    title: str,
    summary: str | None,
    severity: str,
    priority_score: int,
    status: str,
    affected_asset_count: int,
    affected_finding_count: int,
    software_vendor: str | None,
    software_name: str | None,
    software_version: str | None,
    recommended_version: str | None,
    recommended_action_type: str | None,
    recommended_action_payload: dict[str, Any],
    evidence: dict[str, Any],
) -> tuple[TenantIntegrationInsight, bool]:
    row = db.scalar(
        select(TenantIntegrationInsight).where(
            TenantIntegrationInsight.tenant_id == tenant_id,
            TenantIntegrationInsight.provider == provider,
            TenantIntegrationInsight.insight_key == insight_key,
        )
    )
    now = _utcnow()
    if row is None:
        row = TenantIntegrationInsight(
            tenant_id=tenant_id,
            connection_id=connection_id,
            provider=provider,
            insight_key=insight_key,
            category=category,
            title=title,
            summary=summary,
            severity=severity,
            priority_score=priority_score,
            status=status,
            affected_asset_count=affected_asset_count,
            affected_finding_count=affected_finding_count,
            software_vendor=software_vendor,
            software_name=software_name,
            software_version=software_version,
            recommended_version=recommended_version,
            recommended_action_type=recommended_action_type,
            recommended_action_payload=recommended_action_payload,
            evidence=evidence,
            first_seen_at=now,
            last_seen_at=now,
            resolved_at=None,
        )
        db.add(row)
        return row, True

    row.connection_id = connection_id
    row.category = category
    row.title = title
    row.summary = summary
    row.severity = severity
    row.priority_score = priority_score
    if row.status not in {"accepted", "remediating"}:
        row.status = status
    row.affected_asset_count = affected_asset_count
    row.affected_finding_count = affected_finding_count
    row.software_vendor = software_vendor
    row.software_name = software_name
    row.software_version = software_version
    row.recommended_version = recommended_version
    row.recommended_action_type = recommended_action_type
    row.recommended_action_payload = recommended_action_payload
    row.evidence = evidence
    row.last_seen_at = now
    row.resolved_at = None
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
        "entra_group_memberships": [
            {
                "group_id": "stub-group-1",
                "group_display_name": "Stub Devices Group",
                "members": [
                    {
                        "id": "stub-device-1",
                        "deviceId": "stub-device-1",
                        "displayName": "STUB-DEVICE-01",
                    }
                ],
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


def _synthetic_defender_inventory() -> dict[str, list[dict[str, Any]]]:
    return {
        "defender_machines": [
            {
                "id": "defender-machine-1",
                "computerDnsName": "DBCHECK-WS-01.example.local",
                "healthStatus": "active",
                "riskScore": "high",
                "aadDeviceId": "aad-device-1",
            },
            {
                "id": "defender-machine-2",
                "computerDnsName": "DBCHECK-WS-02.example.local",
                "healthStatus": "active",
                "riskScore": "medium",
                "aadDeviceId": "aad-device-2",
            },
        ],
        "defender_machine_vulnerabilities": [
            {
                "id": "stub-vuln-1",
                "machineId": "defender-machine-1",
                "computerDnsName": "DBCHECK-WS-01.example.local",
                "productVendor": "Google",
                "productName": "Google Chrome",
                "productVersion": "132.0.6834.84",
                "recommendedVersion": "133.0.6943.127",
                "cveId": "CVE-2025-12345",
                "severity": "high",
                "exploitabilityLevel": "ExploitationDetected",
            },
            {
                "id": "stub-vuln-2",
                "machineId": "defender-machine-2",
                "computerDnsName": "DBCHECK-WS-02.example.local",
                "productVendor": "Google",
                "productName": "Google Chrome",
                "productVersion": "132.0.6834.84",
                "recommendedVersion": "133.0.6943.127",
                "cveId": "CVE-2025-12346",
                "severity": "medium",
                "exploitabilityLevel": "PublicExploit",
            },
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
        "intune_windows_update_rings": "intune_windows_update_ring",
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
    for item in inventory.get("external_assets", []):
        if not isinstance(item, dict):
            continue
        external_id = str(item.get("external_id") or "").strip()
        if not external_id:
            continue
        rows.append(
            {
                "asset_type": str(item.get("asset_type") or "external_asset"),
                "external_id": external_id,
                "display_name": str(item.get("display_name") or external_id),
                "status": _coerce_status(item.get("status") or "active"),
                "raw": dict(item.get("raw") or item),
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

    for item in inventory.get("external_findings", []):
        if not isinstance(item, dict):
            continue
        finding_key = str(item.get("finding_key") or "").strip()
        if not finding_key:
            continue
        findings.append(
            {
                "finding_key": finding_key,
                "control_id": str(item.get("control_id") or "EXTERNAL-FINDING"),
                "title": str(item.get("title") or "External finding"),
                "severity": str(item.get("severity") or "medium"),
                "status": str(item.get("status") or "open"),
                "asset_external_id": (str(item.get("asset_external_id") or "").strip() or None),
                "evidence": dict(item.get("evidence") or item),
            }
        )

    return findings


def build_microsoft365_update_insights(
    *,
    inventory: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    insights: list[dict[str, Any]] = []
    managed_devices = [
        item for item in inventory.get("intune_managed_devices", []) if isinstance(item, dict)
    ]
    windows_rings = [
        item for item in inventory.get("intune_windows_update_rings", []) if isinstance(item, dict)
    ]

    for item in managed_devices:
        operating_system = str(item.get("operatingSystem") or "").strip().lower()
        if operating_system != "windows":
            continue
        external_id = str(item.get("id") or "").strip()
        if not external_id:
            continue
        compliance_state = _coerce_status(item.get("complianceState"))
        if compliance_state not in {"noncompliant", "error", "conflict"}:
            continue
        device_name = str(item.get("deviceName") or external_id)
        insights.append(
            {
                "insight_key": f"microsoft365:intune-update-posture:{external_id}",
                "category": "software_update",
                "title": "Intune Windows device has non-compliant update posture",
                "summary": f"{device_name} is reporting a non-compliant Intune state for Windows update posture.",
                "severity": "high",
                "priority_score": 85,
                "status": "open",
                "affected_asset_count": 1,
                "affected_finding_count": 1,
                "recommended_action_type": "review_intune_update_posture",
                "recommended_action_payload": {
                    "provider": "microsoft365",
                    "managed_device_id": external_id,
                },
                "evidence": {
                    "deviceName": item.get("deviceName"),
                    "operatingSystem": item.get("operatingSystem"),
                    "osVersion": item.get("osVersion"),
                    "complianceState": item.get("complianceState"),
                    "lastSyncDateTime": item.get("lastSyncDateTime"),
                },
            }
        )

    if not windows_rings:
        insights.append(
            {
                "insight_key": "microsoft365:intune-update-rings:missing",
                "category": "software_update",
                "title": "No Intune Windows Update for Business configuration observed",
                "summary": "The Microsoft 365 sync did not observe any Windows Update for Business configurations in Intune.",
                "severity": "medium",
                "priority_score": 40,
                "status": "open",
                "affected_asset_count": 0,
                "affected_finding_count": 0,
                "recommended_action_type": "review_intune_update_rings",
                "recommended_action_payload": {"provider": "microsoft365"},
                "evidence": {"windows_update_ring_count": 0},
            }
        )

    return insights


def _normalize_hostname(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if not raw:
        return ""
    host = raw.split(".", 1)[0]
    host = re.sub(r"[^a-z0-9_-]+", "", host)
    return host


def _normalize_identity(value: str | None) -> str:
    return (value or "").strip().lower()


def _device_identity_candidates(device: Device) -> set[str]:
    attrs = device.device_attributes if isinstance(device.device_attributes, dict) else {}
    candidates: set[str] = set()
    for key in (
        "azure_ad_device_id",
        "azureAdDeviceId",
        "entra_device_id",
        "aad_device_id",
        "entraDeviceId",
        "device_id",
        "deviceId",
    ):
        value = attrs.get(key)
        if isinstance(value, str):
            normalized = _normalize_identity(value)
            if normalized:
                candidates.add(normalized)
    for key, value in attrs.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        key_lc = key.lower()
        if "entra" in key_lc or "azure" in key_lc or "aad" in key_lc:
            normalized = _normalize_identity(value)
            if normalized:
                candidates.add(normalized)
    return candidates


def _member_identity_candidates(member: dict[str, Any]) -> list[str]:
    candidates: list[str] = []
    for key in ("deviceId", "azureADDeviceId", "id"):
        value = member.get(key)
        if isinstance(value, str):
            normalized = _normalize_identity(value)
            if normalized:
                candidates.append(normalized)
    return candidates


def _device_lookup_maps(
    devices: list[Device],
) -> tuple[dict[str, list[Device]], dict[str, list[Device]]]:
    device_by_guid: dict[str, list[Device]] = {}
    device_by_hostname: dict[str, list[Device]] = {}
    for device in devices:
        for candidate in _device_identity_candidates(device):
            device_by_guid.setdefault(candidate, []).append(device)
        normalized_hostname = _normalize_hostname(device.hostname)
        if normalized_hostname:
            device_by_hostname.setdefault(normalized_hostname, []).append(device)
    return device_by_guid, device_by_hostname


def _match_defender_machines_to_devices(
    db: Session, *, tenant_id: uuid.UUID, inventory: dict[str, list[dict[str, Any]]]
) -> dict[str, dict[str, Any]]:
    devices = db.scalars(
        select(Device).where(
            Device.tenant_id == tenant_id,
            Device.status != DeviceStatus.deleted,
        )
    ).all()
    device_by_guid, device_by_hostname = _device_lookup_maps(devices)

    matches: dict[str, dict[str, Any]] = {}
    for row in inventory.get("defender_machines", []):
        if not isinstance(row, dict):
            continue
        machine_id = str(row.get("id") or row.get("machineId") or "").strip()
        if not machine_id:
            continue
        matched_device: Device | None = None
        match_strategy: str | None = None

        for candidate_value in (
            row.get("aadDeviceId"),
            row.get("azureAdDeviceId"),
            row.get("deviceId"),
            row.get("machineId"),
        ):
            candidate = _normalize_identity(str(candidate_value or ""))
            if not candidate:
                continue
            found = device_by_guid.get(candidate, [])
            if len(found) == 1:
                matched_device = found[0]
                match_strategy = "guid"
                break

        if matched_device is None:
            for host_value in (
                row.get("computerDnsName"),
                row.get("deviceName"),
                row.get("computerName"),
            ):
                candidate = _normalize_hostname(str(host_value or ""))
                if not candidate:
                    continue
                found = device_by_hostname.get(candidate, [])
                if len(found) == 1:
                    matched_device = found[0]
                    match_strategy = "hostname"
                    break

        matches[machine_id] = {
            "device_id": str(matched_device.id) if matched_device is not None else None,
            "hostname": matched_device.hostname if matched_device is not None else None,
            "match_strategy": match_strategy,
        }
    return matches


def _next_managed_group_name(base_name: str, used_names: set[str]) -> str:
    name = (base_name or "").strip() or "Entra group"
    if name not in used_names:
        used_names.add(name)
        return name
    candidate = f"{name} (Entra)"
    if candidate not in used_names:
        used_names.add(candidate)
        return candidate
    idx = 2
    while True:
        candidate = f"{name} (Entra {idx})"
        if candidate not in used_names:
            used_names.add(candidate)
            return candidate
        idx += 1


def _invalidate_devices(db: Session, *, tenant_id: uuid.UUID, device_ids: set[uuid.UUID]) -> None:
    if not device_ids:
        return
    mark_device_policies_invalidated(db, tenant_id=tenant_id, device_ids=list(device_ids))


def _sync_group_memberships(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    group: DeviceGroup,
    target_members: dict[uuid.UUID, dict[str, Any]],
) -> tuple[dict[str, int], set[uuid.UUID]]:
    now = _utcnow()
    current_rows = db.scalars(
        select(DeviceGroupMembership).where(
            DeviceGroupMembership.tenant_id == tenant_id,
            DeviceGroupMembership.group_id == group.id,
        )
    ).all()
    current_by_device: dict[uuid.UUID, DeviceGroupMembership] = {
        row.device_id: row for row in current_rows
    }
    stats = {
        "matched_total": len(target_members),
        "added": 0,
        "removed": 0,
    }
    changed_device_ids: set[uuid.UUID] = set()

    for device_id, membership in current_by_device.items():
        target = target_members.get(device_id)
        if target is None:
            if membership.matched:
                stats["removed"] += 1
                changed_device_ids.add(device_id)
            membership.matched = False
            membership.matched_at = None
            membership.reason = {
                "source": "entra_sync",
                "state": "not_in_source",
                "group_external_id": group.integration_external_id,
            }
            membership.group_expression_version = group.expression_version
            db.add(membership)
            continue

        was_matched = bool(membership.matched)
        membership.matched = True
        membership.matched_at = now
        membership.reason = target
        membership.group_expression_version = group.expression_version
        db.add(membership)
        if not was_matched:
            stats["added"] += 1
            changed_device_ids.add(device_id)

    for device_id, target in target_members.items():
        if device_id in current_by_device:
            continue
        db.add(
            DeviceGroupMembership(
                tenant_id=tenant_id,
                group_id=group.id,
                device_id=device_id,
                matched=True,
                matched_at=now,
                reason=target,
                group_expression_version=group.expression_version,
            )
        )
        stats["added"] += 1
        changed_device_ids.add(device_id)

    return stats, changed_device_ids


def _sync_microsoft365_groups(
    db: Session,
    *,
    job: TenantIntegrationSyncRun,
    connection: TenantIntegrationConnection,
    inventory: dict[str, list[dict[str, Any]]],
) -> dict[str, int]:
    now = _utcnow()
    groups = [row for row in inventory.get("entra_groups", []) if isinstance(row, dict)]
    membership_rows = [
        row for row in inventory.get("entra_group_memberships", []) if isinstance(row, dict)
    ]
    memberships_by_group_id: dict[str, list[dict[str, Any]]] = {}
    for row in membership_rows:
        group_id = _normalize_identity(str(row.get("group_id") or ""))
        if not group_id:
            continue
        members = row.get("members")
        if isinstance(members, list):
            memberships_by_group_id[group_id] = [
                member for member in members if isinstance(member, dict)
            ]

    devices = db.scalars(
        select(Device).where(
            Device.tenant_id == job.tenant_id,
            Device.status != DeviceStatus.deleted,
        )
    ).all()
    device_by_guid: dict[str, list[Device]] = {}
    device_by_hostname: dict[str, list[Device]] = {}
    for device in devices:
        for candidate in _device_identity_candidates(device):
            device_by_guid.setdefault(candidate, []).append(device)
        normalized_hostname = _normalize_hostname(device.hostname)
        if normalized_hostname:
            device_by_hostname.setdefault(normalized_hostname, []).append(device)

    existing_managed = db.scalars(
        select(DeviceGroup).where(
            DeviceGroup.tenant_id == job.tenant_id,
            DeviceGroup.integration_managed.is_(True),
            DeviceGroup.integration_provider == connection.provider,
        )
    ).all()
    by_external_id: dict[str, DeviceGroup] = {
        _normalize_identity(group.integration_external_id or ""): group
        for group in existing_managed
        if group.integration_external_id
    }

    all_names = set(
        db.scalars(select(DeviceGroup.name).where(DeviceGroup.tenant_id == job.tenant_id)).all()
    )
    seen_external_ids: set[str] = set()
    changed_device_ids: set[uuid.UUID] = set()
    unmatched_total = 0
    matched_total = 0
    membership_added = 0
    membership_removed = 0
    groups_created = 0
    groups_updated = 0
    groups_missing_in_source = 0

    for row in groups:
        external_id = _normalize_identity(str(row.get("id") or ""))
        if not external_id:
            continue
        seen_external_ids.add(external_id)
        source_name = str(row.get("displayName") or row.get("id") or "Entra group")

        group = by_external_id.get(external_id)
        if group is None:
            group = DeviceGroup(
                tenant_id=job.tenant_id,
                name=_next_managed_group_name(source_name, all_names),
                description="Synced from Microsoft Entra ID",
                membership_mode=DeviceGroupMembershipMode.static,
                owner="integration:microsoft365",
                active=True,
                integration_managed=True,
                integration_provider=connection.provider,
                integration_external_id=external_id,
                integration_metadata={},
                integration_last_synced_at=now,
            )
            db.add(group)
            db.flush()
            groups_created += 1
            by_external_id[external_id] = group
        else:
            if group.name != source_name and source_name not in all_names:
                all_names.discard(group.name)
                group.name = source_name
                all_names.add(source_name)
            group.integration_managed = True
            group.integration_provider = connection.provider
            group.integration_external_id = external_id
            group.membership_mode = DeviceGroupMembershipMode.static
            group.active = True
            group.integration_last_synced_at = now
            db.add(group)
            groups_updated += 1

        members = memberships_by_group_id.get(external_id, [])
        target_members: dict[uuid.UUID, dict[str, Any]] = {}
        unmatched_sample: list[dict[str, Any]] = []
        for member in members:
            matched_device: Device | None = None
            match_strategy: str | None = None
            for candidate in _member_identity_candidates(member):
                matches = device_by_guid.get(candidate, [])
                if len(matches) == 1:
                    matched_device = matches[0]
                    match_strategy = "guid"
                    break
            if matched_device is None:
                host_candidate = _normalize_hostname(str(member.get("displayName") or ""))
                if host_candidate:
                    matches = device_by_hostname.get(host_candidate, [])
                    if len(matches) == 1:
                        matched_device = matches[0]
                        match_strategy = "hostname"

            member_external_id = _normalize_identity(str(member.get("id") or ""))
            member_display_name = str(member.get("displayName") or "")
            if matched_device is None:
                unmatched_total += 1
                if len(unmatched_sample) < 10:
                    unmatched_sample.append(
                        {
                            "member_external_id": member_external_id or None,
                            "member_display_name": member_display_name or None,
                            "match_strategy": "none",
                        }
                    )
                continue
            target_members[matched_device.id] = {
                "source": "entra_sync",
                "group_external_id": external_id,
                "member_external_id": member_external_id or None,
                "member_display_name": member_display_name or None,
                "match_strategy": match_strategy,
            }

        membership_stats, membership_changed_ids = _sync_group_memberships(
            db,
            tenant_id=job.tenant_id,
            group=group,
            target_members=target_members,
        )
        matched_total += membership_stats["matched_total"]
        membership_added += membership_stats["added"]
        membership_removed += membership_stats["removed"]
        changed_device_ids.update(membership_changed_ids)

        group.integration_metadata = {
            "source": "microsoft365",
            "group_external_id": external_id,
            "group_display_name": source_name,
            "member_total": len(members),
            "matched_count": membership_stats["matched_total"],
            "unmatched_count": len(members) - membership_stats["matched_total"],
            "unmatched_sample": unmatched_sample,
            "sync_job_id": str(job.id),
        }
        db.add(group)

    for group in existing_managed:
        external_id = _normalize_identity(group.integration_external_id or "")
        if not external_id or external_id in seen_external_ids:
            continue
        groups_missing_in_source += 1
        matched_ids = set(
            db.scalars(
                select(DeviceGroupMembership.device_id).where(
                    DeviceGroupMembership.tenant_id == job.tenant_id,
                    DeviceGroupMembership.group_id == group.id,
                    DeviceGroupMembership.matched.is_(True),
                )
            ).all()
        )
        if matched_ids:
            changed_device_ids.update(matched_ids)
            membership_removed += len(matched_ids)
        db.execute(
            update(DeviceGroupMembership)
            .where(
                DeviceGroupMembership.tenant_id == job.tenant_id,
                DeviceGroupMembership.group_id == group.id,
            )
            .values(
                matched=False,
                matched_at=None,
                reason={"source": "entra_sync", "state": "missing_in_source"},
                group_expression_version=group.expression_version,
            )
        )
        group.active = False
        group.integration_last_synced_at = now
        group.integration_metadata = {
            **dict(group.integration_metadata or {}),
            "source": "microsoft365",
            "state": "missing_in_source",
            "sync_job_id": str(job.id),
        }
        db.add(group)

    _invalidate_devices(db, tenant_id=job.tenant_id, device_ids=changed_device_ids)
    return {
        "groups_synced": len(seen_external_ids),
        "groups_created": groups_created,
        "groups_updated": groups_updated,
        "groups_missing_in_source": groups_missing_in_source,
        "group_memberships_matched": matched_total,
        "group_memberships_unmatched": unmatched_total,
        "group_memberships_added": membership_added,
        "group_memberships_removed": membership_removed,
    }


def process_claimed_sync_job(
    db: Session, *, job: TenantIntegrationSyncRun
) -> TenantIntegrationSyncRun:
    started = _utcnow()
    job.started_at = started
    job.status = "running"
    job.lease_expires_at = datetime.fromtimestamp(
        started.timestamp() + _lease_seconds(),
        tz=timezone.utc,
    )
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
        record_integration_sync_job(
            outcome="failed",
            provider=job.provider,
            trigger=job.trigger,
        )
        return job

    stats = {
        "attempt": int(job.attempt or 1),
        "assets_fetched": 0,
        "assets_upserted": 0,
        "assets_updated": 0,
        "findings_upserted": 0,
        "findings_updated": 0,
        "insights_upserted": 0,
        "insights_updated": 0,
    }

    try:
        inventory: dict[str, list[dict[str, Any]]]
        if connection.provider == "microsoft365":
            if settings.integration_worker_stub_mode:
                inventory = _synthetic_inventory()
            else:
                config = dict(connection.config or {})
                secrets = _decrypted_secrets(connection.secrets_enc)
                tenant_id = str(config.get("tenant_id") or config.get("tenantId") or "").strip()
                client_id = str(config.get("client_id") or config.get("clientId") or "").strip()
                client_secret = str(secrets.get("client_secret") or "").strip()
                if not tenant_id or not client_id or not client_secret:
                    raise RuntimeError(
                        "microsoft365 connection missing tenant_id/client_id/client_secret"
                    )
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
        elif connection.provider == "defender":
            if settings.integration_worker_stub_mode:
                inventory = _synthetic_defender_inventory()
            else:
                config = dict(connection.config or {})
                secrets = _decrypted_secrets(connection.secrets_enc)
                tenant_id = str(config.get("tenant_id") or config.get("tenantId") or "").strip()
                client_id = str(config.get("client_id") or config.get("clientId") or "").strip()
                client_secret = str(secrets.get("client_secret") or "").strip()
                if not tenant_id or not client_id or not client_secret:
                    raise RuntimeError(
                        "defender connection missing tenant_id/client_id/client_secret"
                    )
                client = DefenderClient(
                    creds=DefenderClientCredentials(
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
            inventory = fetch_external_inventory(
                provider=connection.provider,
                config=dict(connection.config or {}),
                secrets=_decrypted_secrets(connection.secrets_enc),
                stub_mode=bool(settings.integration_worker_stub_mode),
                timeout_seconds=max(5, int(settings.integration_worker_m365_timeout_seconds)),
            )

        if connection.provider == "defender":
            machine_matches = _match_defender_machines_to_devices(
                db,
                tenant_id=job.tenant_id,
                inventory=inventory,
            )
            assets = normalize_defender_assets(
                inventory=inventory,
                machine_matches=machine_matches,
            )
        else:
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

        if connection.provider == "defender":
            findings = normalize_defender_findings(
                inventory=inventory,
                machine_matches=machine_matches,
            )
        else:
            findings = _inventory_to_findings(inventory=inventory)
        seen_finding_keys: set[str] = set()
        persisted_findings: list[TenantIntegrationFinding] = []
        for finding in findings:
            finding_key = str(finding["finding_key"])
            seen_finding_keys.add(finding_key)
            row, created = _upsert_finding(
                db,
                tenant_id=job.tenant_id,
                connection_id=connection.id,
                provider=connection.provider,
                finding_key=finding_key,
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
            persisted_findings.append(row)

        stats["findings_resolved"] = 0
        existing_open = db.scalars(
            select(TenantIntegrationFinding).where(
                TenantIntegrationFinding.tenant_id == job.tenant_id,
                TenantIntegrationFinding.provider == connection.provider,
                TenantIntegrationFinding.status.in_(["open", "in_progress"]),
            )
        ).all()
        for row in existing_open:
            if row.finding_key in seen_finding_keys:
                continue
            row.status = "resolved"
            row.last_seen_at = _utcnow()
            row.evidence = {
                **dict(row.evidence or {}),
                "resolved_by_sync_job_id": str(job.id),
                "resolved_reason": "not_observed_in_latest_sync",
            }
            db.add(row)
            stats["findings_resolved"] += 1

        stats["insights_resolved"] = 0
        if connection.provider in {"defender", "microsoft365"}:
            seen_insight_keys: set[str] = set()
            if connection.provider == "defender":
                insights = build_defender_insights(findings=persisted_findings)
            else:
                insights = build_microsoft365_update_insights(inventory=inventory)
            for insight in insights:
                seen_insight_keys.add(str(insight["insight_key"]))
                _, created = _upsert_insight(
                    db,
                    tenant_id=job.tenant_id,
                    connection_id=connection.id,
                    provider=connection.provider,
                    insight_key=str(insight["insight_key"]),
                    category=str(insight["category"]),
                    title=str(insight["title"]),
                    summary=str(insight.get("summary") or "") or None,
                    severity=str(insight["severity"]),
                    priority_score=int(insight.get("priority_score") or 0),
                    status=str(insight.get("status") or "open"),
                    affected_asset_count=int(insight.get("affected_asset_count") or 0),
                    affected_finding_count=int(insight.get("affected_finding_count") or 0),
                    software_vendor=str(insight.get("software_vendor") or "") or None,
                    software_name=str(insight.get("software_name") or "") or None,
                    software_version=str(insight.get("software_version") or "") or None,
                    recommended_version=str(insight.get("recommended_version") or "") or None,
                    recommended_action_type=(
                        str(insight.get("recommended_action_type") or "") or None
                    ),
                    recommended_action_payload=dict(
                        insight.get("recommended_action_payload") or {}
                    ),
                    evidence=dict(insight.get("evidence") or {}),
                )
                if created:
                    stats["insights_upserted"] += 1
                else:
                    stats["insights_updated"] += 1

            existing_open_insights = db.scalars(
                select(TenantIntegrationInsight).where(
                    TenantIntegrationInsight.tenant_id == job.tenant_id,
                    TenantIntegrationInsight.provider == connection.provider,
                    TenantIntegrationInsight.status.in_(
                        ["open", "accepted", "remediating", "in_progress"]
                    ),
                )
            ).all()
            for row in existing_open_insights:
                if row.insight_key in seen_insight_keys:
                    continue
                row.status = "resolved"
                row.last_seen_at = _utcnow()
                row.resolved_at = row.last_seen_at
                row.evidence = {
                    **dict(row.evidence or {}),
                    "resolved_by_sync_job_id": str(job.id),
                    "resolved_reason": "not_observed_in_latest_sync",
                }
                db.add(row)
                stats["insights_resolved"] += 1

        if connection.provider == "microsoft365":
            stats.update(
                _sync_microsoft365_groups(
                    db,
                    job=job,
                    connection=connection,
                    inventory=inventory,
                )
            )

        now = _utcnow()
        connection.status = "connected"
        connection.last_sync_at = now
        connection.last_sync_status = "ok"
        connection.last_sync_message = (
            f"Synced {stats['assets_fetched']} assets, {len(findings)} findings"
            + (
                f", {stats['insights_upserted'] + stats['insights_updated']} insights."
                if connection.provider in {"defender", "microsoft365"}
                else "."
            )
        )
        job.status = "completed"
        job.stats = stats
        job.error_summary = None
        job.finished_at = now
        job.lease_owner = None
        job.lease_expires_at = None
        db.add(connection)
        db.add(job)
        db.commit()
        db.refresh(job)
        record_integration_sync_job(
            outcome="completed",
            provider=job.provider,
            trigger=job.trigger,
        )
        return job
    except Exception as exc:
        now = _utcnow()
        next_retry: TenantIntegrationSyncRun | None = None
        max_attempts = max(1, int(settings.integration_worker_max_attempts))
        retry_schedule = settings.integration_worker_retry_schedule_seconds
        attempt = max(1, int(job.attempt or 1))
        retry_allowed = not isinstance(exc, IntegrationSecretError)
        if retry_allowed and attempt < max_attempts and retry_schedule:
            backoff_seconds = retry_schedule[min(attempt - 1, len(retry_schedule) - 1)]
            available_at = datetime.fromtimestamp(
                now.timestamp() + max(1, int(backoff_seconds)),
                tz=timezone.utc,
            )
            retry_job = TenantIntegrationSyncRun(
                tenant_id=job.tenant_id,
                connection_id=job.connection_id,
                provider=job.provider,
                sync_type=job.sync_type,
                trigger="retry",
                status="pending",
                attempt=attempt + 1,
                reason=f"retry_after_failure:{job.id}",
                stats={},
                error_summary=None,
                requested_by=job.requested_by or "integration-worker",
                available_at=available_at,
                lease_owner=None,
                lease_expires_at=None,
            )
            db.add(retry_job)
            db.flush()
            next_retry = retry_job

        connection.status = "error"
        connection.last_sync_at = now
        connection.last_sync_status = "error"
        if next_retry is not None:
            connection.last_sync_message = (
                f"{exc}. Retry {next_retry.attempt}/{max_attempts} queued for "
                f"{next_retry.available_at.isoformat()}."
            )
        else:
            connection.last_sync_message = str(exc)
        job.status = "failed"
        job.error_summary = str(exc)
        job.stats = stats
        job.finished_at = now
        job.lease_owner = None
        job.lease_expires_at = None
        db.add(connection)
        db.add(job)
        db.commit()
        db.refresh(job)
        record_integration_sync_job(
            outcome="failed",
            provider=job.provider,
            trigger=job.trigger,
        )
        return job


def process_pending_sync_jobs(
    db: Session,
    *,
    max_jobs: int = 1,
    lease_owner: str = "integration-worker",
) -> int:
    reap_stale_running_jobs(db, lease_owner=lease_owner)
    enqueue_due_scheduled_sync_jobs(
        db,
        max_jobs=max(1, int(settings.integration_worker_schedule_max_enqueues_per_cycle)),
    )

    processed = 0
    claimed_tenant_ids: set[uuid.UUID] = set()
    for _ in range(max(1, int(max_jobs))):
        job = claim_next_pending_sync_job(
            db,
            lease_owner=lease_owner,
            excluded_tenant_ids=claimed_tenant_ids,
        )
        if job is None and claimed_tenant_ids:
            claimed_tenant_ids.clear()
            job = claim_next_pending_sync_job(db, lease_owner=lease_owner)
        if job is None:
            break
        claimed_tenant_ids.add(job.tenant_id)
        process_claimed_sync_job(db, job=job)
        processed += 1
    return processed


def list_control_mappings(
    db: Session, *, tenant_id: uuid.UUID, provider: str | None = None
) -> list[dict[str, Any]]:
    query = select(
        TenantIntegrationFinding.control_id,
        TenantIntegrationFinding.provider,
        func.count().label("count_total"),
        func.sum(case((TenantIntegrationFinding.status == "open", 1), else_=0)).label("count_open"),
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
