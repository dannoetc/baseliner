from __future__ import annotations

import uuid
from datetime import timedelta

import baseliner_server.services.integration_sync as integration_sync
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import Tenant, TenantIntegrationConnection, TenantIntegrationSyncRun


def _create_tenant(db, *, name: str) -> Tenant:
    tenant = Tenant(name=name, is_active=True, created_at=utcnow())
    db.add(tenant)
    db.flush()
    return tenant


def _create_connection(db, *, tenant_id: uuid.UUID, provider: str) -> TenantIntegrationConnection:
    connection = TenantIntegrationConnection(
        tenant_id=tenant_id,
        provider=provider,
        display_name=f"{provider}-connection",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.flush()
    return connection


def _create_sync_run(
    db,
    *,
    tenant_id: uuid.UUID,
    connection_id: uuid.UUID,
    provider: str,
    status: str,
    created_at_offset_seconds: int,
    available_at_offset_seconds: int | None = None,
    started_at_offset_seconds: int | None = None,
    lease_owner: str | None = None,
    lease_expires_offset_seconds: int | None = None,
) -> TenantIntegrationSyncRun:
    base = utcnow()
    run = TenantIntegrationSyncRun(
        tenant_id=tenant_id,
        connection_id=connection_id,
        provider=provider,
        sync_type="full",
        trigger="manual",
        status=status,
        attempt=1,
        reason="fairness-test",
        stats={},
        requested_by="test",
        created_at=base + timedelta(seconds=created_at_offset_seconds),
        available_at=base
        + timedelta(
            seconds=available_at_offset_seconds
            if available_at_offset_seconds is not None
            else created_at_offset_seconds
        ),
        started_at=(
            base + timedelta(seconds=started_at_offset_seconds)
            if started_at_offset_seconds is not None
            else None
        ),
        lease_owner=lease_owner,
        lease_expires_at=(
            base + timedelta(seconds=lease_expires_offset_seconds)
            if lease_expires_offset_seconds is not None
            else None
        ),
    )
    db.add(run)
    db.flush()
    return run


def test_claim_next_pending_sync_job_prefers_tenant_without_running_job(db) -> None:
    tenant_a = _create_tenant(db, name="fairness-a")
    tenant_b = _create_tenant(db, name="fairness-b")
    connection_a = _create_connection(db, tenant_id=tenant_a.id, provider="defender")
    connection_a_extra = _create_connection(db, tenant_id=tenant_a.id, provider="syncro")
    connection_b = _create_connection(db, tenant_id=tenant_b.id, provider="microsoft365")

    _create_sync_run(
        db,
        tenant_id=tenant_a.id,
        connection_id=connection_a.id,
        provider=connection_a.provider,
        status="running",
        created_at_offset_seconds=-120,
        started_at_offset_seconds=-110,
        lease_owner="worker-a",
        lease_expires_offset_seconds=300,
    )
    pending_a = _create_sync_run(
        db,
        tenant_id=tenant_a.id,
        connection_id=connection_a_extra.id,
        provider=connection_a_extra.provider,
        status="pending",
        created_at_offset_seconds=-90,
    )
    pending_b = _create_sync_run(
        db,
        tenant_id=tenant_b.id,
        connection_id=connection_b.id,
        provider=connection_b.provider,
        status="pending",
        created_at_offset_seconds=-60,
    )
    db.commit()

    claimed = integration_sync.claim_next_pending_sync_job(db, lease_owner="worker-b")

    assert claimed is not None
    assert claimed.id == pending_b.id
    db.refresh(pending_a)
    assert pending_a.status == "pending"


def test_claim_next_pending_sync_job_prefers_least_recently_served_tenant(db) -> None:
    tenant_a = _create_tenant(db, name="least-recent-a")
    tenant_b = _create_tenant(db, name="least-recent-b")
    connection_a = _create_connection(db, tenant_id=tenant_a.id, provider="defender")
    connection_a_extra = _create_connection(db, tenant_id=tenant_a.id, provider="syncro")
    connection_b = _create_connection(db, tenant_id=tenant_b.id, provider="microsoft365")

    _create_sync_run(
        db,
        tenant_id=tenant_a.id,
        connection_id=connection_a.id,
        provider=connection_a.provider,
        status="completed",
        created_at_offset_seconds=-120,
        started_at_offset_seconds=-30,
    )
    pending_a = _create_sync_run(
        db,
        tenant_id=tenant_a.id,
        connection_id=connection_a_extra.id,
        provider=connection_a_extra.provider,
        status="pending",
        created_at_offset_seconds=-90,
    )
    pending_b = _create_sync_run(
        db,
        tenant_id=tenant_b.id,
        connection_id=connection_b.id,
        provider=connection_b.provider,
        status="pending",
        created_at_offset_seconds=-60,
    )
    db.commit()

    claimed = integration_sync.claim_next_pending_sync_job(db, lease_owner="worker-c")

    assert claimed is not None
    assert claimed.id == pending_b.id
    db.refresh(pending_a)
    assert pending_a.status == "pending"


def test_process_pending_sync_jobs_round_robins_tenants_within_batch(
    db,
    monkeypatch,
) -> None:
    tenant_a = _create_tenant(db, name="batch-a")
    tenant_b = _create_tenant(db, name="batch-b")
    connection_a = _create_connection(db, tenant_id=tenant_a.id, provider="defender")
    connection_a_extra = _create_connection(db, tenant_id=tenant_a.id, provider="syncro")
    connection_b = _create_connection(db, tenant_id=tenant_b.id, provider="microsoft365")

    _create_sync_run(
        db,
        tenant_id=tenant_a.id,
        connection_id=connection_a.id,
        provider=connection_a.provider,
        status="pending",
        created_at_offset_seconds=-120,
    )
    _create_sync_run(
        db,
        tenant_id=tenant_a.id,
        connection_id=connection_a_extra.id,
        provider=connection_a_extra.provider,
        status="pending",
        created_at_offset_seconds=-110,
    )
    _create_sync_run(
        db,
        tenant_id=tenant_b.id,
        connection_id=connection_b.id,
        provider=connection_b.provider,
        status="pending",
        created_at_offset_seconds=-100,
    )
    db.commit()

    processed_tenant_ids: list[uuid.UUID] = []

    def _complete_job(db_session, *, job: TenantIntegrationSyncRun) -> TenantIntegrationSyncRun:
        processed_tenant_ids.append(job.tenant_id)
        job.status = "completed"
        job.finished_at = utcnow()
        job.lease_owner = None
        job.lease_expires_at = None
        db_session.add(job)
        db_session.commit()
        db_session.refresh(job)
        return job

    monkeypatch.setattr(integration_sync, "process_claimed_sync_job", _complete_job)

    processed = integration_sync.process_pending_sync_jobs(
        db,
        max_jobs=2,
        lease_owner="test-worker",
    )

    assert processed == 2
    assert processed_tenant_ids == [tenant_a.id, tenant_b.id]


def test_claim_sync_job_by_id_marks_job_running_and_prevents_reclaim(db) -> None:
    tenant = _create_tenant(db, name="claim-by-id")
    connection = _create_connection(db, tenant_id=tenant.id, provider="defender")
    pending = _create_sync_run(
        db,
        tenant_id=tenant.id,
        connection_id=connection.id,
        provider=connection.provider,
        status="pending",
        created_at_offset_seconds=-60,
    )
    db.commit()

    claimed = integration_sync.claim_sync_job_by_id(
        db,
        job_id=pending.id,
        lease_owner="manual-trigger",
    )

    assert claimed is not None
    assert claimed.id == pending.id
    assert claimed.status == "running"
    assert claimed.started_at is not None
    assert claimed.lease_owner == "manual-trigger"
    assert claimed.lease_expires_at is not None
    assert (
        integration_sync.claim_sync_job_by_id(
            db,
            job_id=pending.id,
            lease_owner="second-worker",
        )
        is None
    )
