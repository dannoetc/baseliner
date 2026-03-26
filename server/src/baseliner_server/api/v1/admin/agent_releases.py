from __future__ import annotations

import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, select
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin_actor,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AgentRelease,
    AgentReleaseRollout,
    AgentReleaseRolloutTarget,
)
from baseliner_server.schemas.agent_releases_admin import (
    AgentReleaseListResponse,
    AgentReleaseResponse,
    AgentReleaseRolloutActionResponse,
    AgentReleaseRolloutDetailResponse,
    AgentReleaseRolloutListResponse,
    AgentReleaseRolloutResponse,
    AgentReleaseRolloutSummary,
    AgentReleaseRolloutTargetSummary,
    AgentReleaseSummary,
    CreateAgentReleaseRequest,
    CreateAgentReleaseRolloutRequest,
    UpdateAgentReleaseRequest,
)
from baseliner_server.services.agent_rollouts import (
    build_agent_update_command_payload,
    resolve_rollout_device_ids,
)
from baseliner_server.services.audit import emit_admin_audit

router = APIRouter(tags=["admin"])

_RELEASE_URL_METADATA_KEYS = {
    "server_url",
    "payload_base_url",
    "manifest_url",
    "hash_manifest_url",
    "latest_payload_base_url",
    "latest_manifest_url",
    "latest_hash_manifest_url",
    "latest_artifact_url",
    "versioned_payload_base_url",
    "versioned_manifest_url",
    "versioned_hash_manifest_url",
    "versioned_artifact_url",
}


def _normalize_release_url(raw: str, *, label: str, allow_base_url: bool = False) -> str:
    value = str(raw or "").strip()
    if not value:
        raise HTTPException(status_code=400, detail=f"{label} is required")
    parsed = urlparse(value)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail=f"{label} must be an absolute http(s) URL")
    if parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise HTTPException(
            status_code=400, detail=f"{label} must use https (localhost allowed for testing)"
        )
    if allow_base_url:
        return value.rstrip("/")
    return value


def _derive_payload_base_url(artifact_url: str) -> str | None:
    trimmed = artifact_url.rstrip("/")
    if trimmed.lower().endswith("/update-baselineragent.ps1"):
        return trimmed.rsplit("/", 1)[0]
    return None


def _normalize_release_metadata(
    metadata: dict[str, object], *, artifact_url: str
) -> dict[str, object]:
    normalized = dict(metadata or {})
    for key in _RELEASE_URL_METADATA_KEYS:
        raw = normalized.get(key)
        if raw is None:
            continue
        normalized[key] = _normalize_release_url(
            str(raw),
            label=key,
            allow_base_url=key.endswith("_base_url") or key == "server_url",
        )

    payload_base_url = (
        str(normalized.get("payload_base_url") or "").strip()
        or str(normalized.get("versioned_payload_base_url") or "").strip()
        or _derive_payload_base_url(artifact_url)
        or ""
    )
    if payload_base_url:
        payload_base_url = _normalize_release_url(
            payload_base_url, label="payload_base_url", allow_base_url=True
        )
        normalized.setdefault("payload_base_url", payload_base_url)
        normalized.setdefault("manifest_url", f"{payload_base_url}/manifest.txt")
        normalized.setdefault("hash_manifest_url", f"{payload_base_url}/manifest.sha256")

    return normalized


def _deactivate_other_active_releases(
    db: TenantScopedSession,
    *,
    tenant_id: uuid.UUID,
    channel: str,
    keep_release_id: uuid.UUID,
) -> int:
    changed = 0
    now = utcnow()
    rows = db.scalars(
        select(AgentRelease).where(
            AgentRelease.tenant_id == tenant_id,
            AgentRelease.channel == channel,
            AgentRelease.active.is_(True),
            AgentRelease.id != keep_release_id,
        )
    ).all()
    for row in rows:
        row.active = False
        row.updated_at = now
        changed += 1
    return changed


def _release_summary(row: AgentRelease) -> AgentReleaseSummary:
    return AgentReleaseSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        version=row.version,
        channel=row.channel,
        artifact_storage_key=row.artifact_storage_key,
        sha256=row.sha256,
        size_bytes=int(row.size_bytes or 0),
        installer_kind=row.installer_kind,
        metadata=dict(row.metadata_json or {}),
        active=bool(row.active),
        created_at=row.created_at,
        updated_at=row.updated_at,
        created_by=row.created_by,
    )


def _rollout_summary(row: AgentReleaseRollout) -> AgentReleaseRolloutSummary:
    return AgentReleaseRolloutSummary(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        release_id=str(row.release_id),
        status=row.status,
        strategy_json=dict(row.strategy_json or {}),
        summary_json=dict(row.summary_json or {}),
        current_wave=int(row.current_wave or 0),
        next_wave_at=row.next_wave_at,
        pause_reason=row.pause_reason,
        created_at=row.created_at,
        started_at=row.started_at,
        ended_at=row.ended_at,
        created_by=row.created_by,
    )


def _target_summary(row: AgentReleaseRolloutTarget) -> AgentReleaseRolloutTargetSummary:
    return AgentReleaseRolloutTargetSummary(
        id=str(row.id),
        rollout_id=str(row.rollout_id),
        device_id=str(row.device_id),
        wave=int(row.wave or 0),
        status=row.status,
        command_id=str(row.command_id) if row.command_id else None,
        attempts=int(row.attempts or 0),
        last_error=row.last_error,
        updated_at=row.updated_at,
        created_at=row.created_at,
    )


def _parse_uuid(raw: str, *, label: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw or "").strip())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid {label}") from exc


@router.get("/admin/agent-releases", response_model=AgentReleaseListResponse)
def list_agent_releases(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseListResponse:
    total = int(
        db.scalar(
            select(func.count())
            .select_from(AgentRelease)
            .where(AgentRelease.tenant_id == tenant_ctx.id)
        )
        or 0
    )
    rows = db.scalars(
        select(AgentRelease)
        .where(AgentRelease.tenant_id == tenant_ctx.id)
        .order_by(AgentRelease.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return AgentReleaseListResponse(
        items=[_release_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/admin/agent-releases", response_model=AgentReleaseResponse)
def create_agent_release(
    request: Request,
    payload: CreateAgentReleaseRequest,
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseResponse:
    version = payload.version.strip()
    channel = payload.channel.strip().lower()
    artifact_storage_key = _normalize_release_url(
        payload.artifact_storage_key, label="artifact_storage_key"
    )
    sha = payload.sha256.strip().lower()
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
        raise HTTPException(status_code=400, detail="sha256 must be a 64-character hex digest")

    existing = db.scalar(
        select(AgentRelease).where(
            AgentRelease.tenant_id == tenant_ctx.id,
            AgentRelease.version == version,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="Agent release version already exists")

    metadata_json = _normalize_release_metadata(
        dict(payload.metadata or {}), artifact_url=artifact_storage_key
    )
    row = AgentRelease(
        tenant_id=tenant_ctx.id,
        version=version,
        channel=channel,
        artifact_storage_key=artifact_storage_key,
        sha256=sha,
        size_bytes=int(payload.size_bytes or 0),
        installer_kind=payload.installer_kind.strip(),
        metadata_json=metadata_json,
        active=bool(payload.active),
        created_by=actor,
    )
    db.add(row)
    db.flush()
    deactivated_count = (
        _deactivate_other_active_releases(
            db, tenant_id=tenant_ctx.id, channel=row.channel, keep_release_id=row.id
        )
        if row.active
        else 0
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="agent.release.create",
        target_type="agent_release",
        target_id=str(row.id),
        data={
            "version": row.version,
            "channel": row.channel,
            "active": row.active,
            "deactivated_release_count": deactivated_count,
        },
    )

    db.commit()
    db.refresh(row)
    return AgentReleaseResponse(release=_release_summary(row))


@router.patch("/admin/agent-releases/{release_id}", response_model=AgentReleaseResponse)
def update_agent_release(
    request: Request,
    payload: UpdateAgentReleaseRequest,
    release_id: str = Path(...),
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseResponse:
    row = db.get(AgentRelease, _parse_uuid(release_id, label="release_id"))
    if row is None or row.tenant_id != tenant_ctx.id:
        raise HTTPException(status_code=404, detail="Agent release not found")

    next_channel = row.channel
    next_artifact_storage_key = row.artifact_storage_key
    if payload.channel is not None:
        next_channel = payload.channel.strip().lower()
        row.channel = next_channel
    if payload.artifact_storage_key is not None:
        next_artifact_storage_key = _normalize_release_url(
            payload.artifact_storage_key, label="artifact_storage_key"
        )
        row.artifact_storage_key = next_artifact_storage_key
    if payload.sha256 is not None:
        sha = payload.sha256.strip().lower()
        if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
            raise HTTPException(status_code=400, detail="sha256 must be a 64-character hex digest")
        row.sha256 = sha
    if payload.size_bytes is not None:
        row.size_bytes = int(payload.size_bytes)
    if payload.installer_kind is not None:
        row.installer_kind = payload.installer_kind.strip()
    if payload.metadata is not None:
        row.metadata_json = _normalize_release_metadata(
            dict(payload.metadata), artifact_url=next_artifact_storage_key
        )
    elif payload.artifact_storage_key is not None:
        row.metadata_json = _normalize_release_metadata(
            dict(row.metadata_json or {}), artifact_url=next_artifact_storage_key
        )
    if payload.active is not None:
        row.active = bool(payload.active)

    row.updated_at = utcnow()
    deactivated_count = (
        _deactivate_other_active_releases(
            db, tenant_id=tenant_ctx.id, channel=next_channel, keep_release_id=row.id
        )
        if row.active
        else 0
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="agent.release.update",
        target_type="agent_release",
        target_id=str(row.id),
        data={
            "version": row.version,
            "channel": row.channel,
            "active": row.active,
            "deactivated_release_count": deactivated_count,
        },
    )

    db.commit()
    db.refresh(row)
    return AgentReleaseResponse(release=_release_summary(row))


@router.get("/admin/agent-rollouts", response_model=AgentReleaseRolloutListResponse)
def list_agent_rollouts(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseRolloutListResponse:
    total = int(
        db.scalar(
            select(func.count())
            .select_from(AgentReleaseRollout)
            .where(AgentReleaseRollout.tenant_id == tenant_ctx.id)
        )
        or 0
    )
    rows = db.scalars(
        select(AgentReleaseRollout)
        .where(AgentReleaseRollout.tenant_id == tenant_ctx.id)
        .order_by(AgentReleaseRollout.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return AgentReleaseRolloutListResponse(
        items=[_rollout_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/agent-rollouts/{rollout_id}", response_model=AgentReleaseRolloutDetailResponse)
def get_agent_rollout_detail(
    rollout_id: str = Path(...),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseRolloutDetailResponse:
    row = db.get(AgentReleaseRollout, _parse_uuid(rollout_id, label="rollout_id"))
    if row is None or row.tenant_id != tenant_ctx.id:
        raise HTTPException(status_code=404, detail="Agent rollout not found")

    targets = db.scalars(
        select(AgentReleaseRolloutTarget)
        .where(
            AgentReleaseRolloutTarget.rollout_id == row.id,
            AgentReleaseRolloutTarget.tenant_id == tenant_ctx.id,
        )
        .order_by(AgentReleaseRolloutTarget.created_at.asc())
    ).all()

    return AgentReleaseRolloutDetailResponse(
        rollout=_rollout_summary(row),
        targets=[_target_summary(item) for item in targets],
    )


@router.post("/admin/agent-rollouts", response_model=AgentReleaseRolloutResponse)
def create_agent_rollout(
    request: Request,
    payload: CreateAgentReleaseRolloutRequest,
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseRolloutResponse:
    release_id = _parse_uuid(payload.release_id, label="release_id")
    release = db.get(AgentRelease, release_id)
    if release is None or release.tenant_id != tenant_ctx.id:
        raise HTTPException(status_code=404, detail="Agent release not found")
    if not bool(release.active):
        raise HTTPException(status_code=409, detail="Agent release is inactive")

    device_ids = [_parse_uuid(item, label="device_id") for item in payload.device_ids]
    group_ids = [_parse_uuid(item, label="group_id") for item in payload.group_ids]

    resolved = resolve_rollout_device_ids(
        db,
        tenant_id=tenant_ctx.id,
        device_ids=device_ids,
        group_ids=group_ids,
    )
    if not resolved:
        raise HTTPException(status_code=400, detail="No target devices resolved")
    try:
        build_agent_update_command_payload(release, rollout_id=uuid.uuid4())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    row = AgentReleaseRollout(
        tenant_id=tenant_ctx.id,
        release_id=release.id,
        status="pending",
        strategy_json={
            "max_parallel": int(payload.max_parallel),
            "max_attempts": int(payload.max_attempts),
            "wave_delay_seconds": int(payload.wave_delay_seconds),
            "device_ids": [str(item) for item in resolved],
            "group_ids": [str(item) for item in group_ids],
        },
        summary_json={
            "total": len(resolved),
            "pending": len(resolved),
            "running": 0,
            "succeeded": 0,
            "failed": 0,
        },
        current_wave=0,
        next_wave_at=utcnow(),
        created_by=actor,
    )
    db.add(row)
    db.flush()

    for device_id in resolved:
        db.add(
            AgentReleaseRolloutTarget(
                tenant_id=tenant_ctx.id,
                rollout_id=row.id,
                device_id=device_id,
                wave=0,
                status="pending",
                attempts=0,
            )
        )

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="agent.rollout.create",
        target_type="agent_rollout",
        target_id=str(row.id),
        data={
            "release_id": str(release.id),
            "target_count": len(resolved),
            "max_parallel": int(payload.max_parallel),
            "max_attempts": int(payload.max_attempts),
        },
    )

    db.commit()
    db.refresh(row)
    return AgentReleaseRolloutResponse(rollout=_rollout_summary(row))


@router.post(
    "/admin/agent-rollouts/{rollout_id}/pause", response_model=AgentReleaseRolloutActionResponse
)
def pause_agent_rollout(
    request: Request,
    rollout_id: str = Path(...),
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseRolloutActionResponse:
    row = db.get(AgentReleaseRollout, _parse_uuid(rollout_id, label="rollout_id"))
    if row is None or row.tenant_id != tenant_ctx.id:
        raise HTTPException(status_code=404, detail="Agent rollout not found")

    changed = row.status not in {"paused", "completed", "failed", "canceled"}
    if changed:
        row.status = "paused"
        row.pause_reason = "manual_pause"
        row.next_wave_at = None

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="agent.rollout.pause",
        target_type="agent_rollout",
        target_id=str(row.id),
        data={"changed": changed},
    )

    db.commit()
    db.refresh(row)
    return AgentReleaseRolloutActionResponse(rollout=_rollout_summary(row), changed=changed)


@router.post(
    "/admin/agent-rollouts/{rollout_id}/resume", response_model=AgentReleaseRolloutActionResponse
)
def resume_agent_rollout(
    request: Request,
    rollout_id: str = Path(...),
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseRolloutActionResponse:
    row = db.get(AgentReleaseRollout, _parse_uuid(rollout_id, label="rollout_id"))
    if row is None or row.tenant_id != tenant_ctx.id:
        raise HTTPException(status_code=404, detail="Agent rollout not found")

    changed = row.status == "paused"
    if changed:
        row.status = "running"
        row.pause_reason = None
        row.next_wave_at = utcnow()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="agent.rollout.resume",
        target_type="agent_rollout",
        target_id=str(row.id),
        data={"changed": changed},
    )

    db.commit()
    db.refresh(row)
    return AgentReleaseRolloutActionResponse(rollout=_rollout_summary(row), changed=changed)


@router.post(
    "/admin/agent-rollouts/{rollout_id}/cancel", response_model=AgentReleaseRolloutActionResponse
)
def cancel_agent_rollout(
    request: Request,
    rollout_id: str = Path(...),
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AgentReleaseRolloutActionResponse:
    row = db.get(AgentReleaseRollout, _parse_uuid(rollout_id, label="rollout_id"))
    if row is None or row.tenant_id != tenant_ctx.id:
        raise HTTPException(status_code=404, detail="Agent rollout not found")

    changed = row.status not in {"completed", "failed", "canceled"}
    if changed:
        row.status = "canceled"
        row.ended_at = utcnow()
        row.pause_reason = "manual_cancel"
        pending_targets = db.scalars(
            select(AgentReleaseRolloutTarget).where(
                AgentReleaseRolloutTarget.rollout_id == row.id,
                AgentReleaseRolloutTarget.tenant_id == tenant_ctx.id,
                AgentReleaseRolloutTarget.status.in_(["pending", "leased", "running"]),
            )
        ).all()
        for target in pending_targets:
            target.status = "failed"
            target.last_error = "rollout canceled"

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="agent.rollout.cancel",
        target_type="agent_rollout",
        target_id=str(row.id),
        data={"changed": changed},
    )

    db.commit()
    db.refresh(row)
    return AgentReleaseRolloutActionResponse(rollout=_rollout_summary(row), changed=changed)
