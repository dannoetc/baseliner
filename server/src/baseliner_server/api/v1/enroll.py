import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from baseliner_server.api.deps import _enforce_tenant_active, _get_tenant, get_db, hash_token
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, TenantContext, TenantScopedSession
from baseliner_server.db.models import Device, DeviceAuthToken, DeviceStatus, EnrollToken
from baseliner_server.observability.metrics import record_enroll_attempt
from baseliner_server.schemas.enroll import EnrollRequest, EnrollResponse
from baseliner_server.services.device_tokens import rotate_device_token

router = APIRouter(tags=["enroll"])


def _coerce_aware_utc(dt: datetime) -> datetime:
    """Coerce a possibly-naive datetime to timezone-aware UTC.

    In mixed test/prod environments we can end up with a mix of naive and
    timezone-aware datetimes (e.g., SQLite vs Postgres). Treat naive values
    as UTC and normalize aware values to UTC.
    """

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.post("/enroll", response_model=EnrollResponse)
def enroll(
    request: Request, payload: EnrollRequest, db: Session = Depends(get_db)
) -> EnrollResponse:
    raw_tenant = request.headers.get("X-Tenant-ID")
    try:
        tenant_id = uuid.UUID(str(raw_tenant)) if raw_tenant else DEFAULT_TENANT_ID
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid tenant: {e}"
        ) from e

    tenant = _get_tenant(db, tenant_id)
    _enforce_tenant_active(tenant, admin_scope="device")

    tenant_ctx = TenantContext(id=tenant_id, admin_scope="device")
    scoped_db = TenantScopedSession(db=db, tenant=tenant_ctx)
    request.state.tenant_context = tenant_ctx
    request.state.scoped_session = scoped_db

    token_hash = hash_token(payload.enroll_token)
    enroll_token = scoped_db.scalar(select(EnrollToken).where(EnrollToken.token_hash == token_hash))

    if not enroll_token:
        record_enroll_attempt(outcome="fail", reason="invalid")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid enroll token")

    now = datetime.now(timezone.utc)
    # SQLite stores timestamps as naive values; keep DB comparisons/writes naive
    # to avoid SQLAlchemy in-Python evaluation issues and SQLite string quirks.
    dialect = scoped_db.get_bind().dialect.name
    now_db = now.replace(tzinfo=None) if dialect == "sqlite" else now
    if enroll_token.revoked_at is not None:
        record_enroll_attempt(outcome="fail", reason="revoked")
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Enroll token revoked")
    if enroll_token.used_at is not None:
        record_enroll_attempt(outcome="fail", reason="used")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Enroll token already used"
        )
    if enroll_token.expires_at is not None and _coerce_aware_utc(enroll_token.expires_at) <= now:
        record_enroll_attempt(outcome="fail", reason="expired")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enroll token expired")

    # Create or update device
    device = db.scalar(
        select(Device)
        .where(Device.device_key == payload.device_key, Device.tenant_id == tenant_id)
        .with_for_update()
    )
    if device is None:
        legacy_device = db.scalar(
            select(Device)
            .where(Device.device_key == payload.device_key, Device.tenant_id.is_(None))
            .with_for_update()
        )
        if legacy_device is not None:
            legacy_device.tenant_id = tenant_id
            db.add(legacy_device)
            device = legacy_device

    if device is not None and getattr(device, "tenant_id", None) != tenant_id:
        record_enroll_attempt(outcome="fail", reason="other")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Device belongs to a different tenant; cannot enroll",
        )

    if device is not None and device.status != DeviceStatus.active:
        record_enroll_attempt(outcome="fail", reason="other")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Device is deactivated; cannot enroll",
        )

    if device is None:
        # Mint a fresh device token on first enrollment.
        device_token = secrets.token_urlsafe(32)
        device_token_hash = hash_token(device_token)
        device = Device(
            tenant_id=tenant_id,
            device_key=payload.device_key,
            hostname=payload.hostname,
            os=payload.os,
            os_version=payload.os_version,
            arch=payload.arch,
            agent_version=payload.agent_version,
            tags=payload.tags,
            enrolled_at=now,
            last_seen_at=now,
            auth_token_hash=device_token_hash,
        )
        scoped_db.add(device)
        scoped_db.flush()  # get device.id

        # History row for the minted token.
        scoped_db.add(
            DeviceAuthToken(
                tenant_id=tenant_id,
                device_id=device.id,
                token_hash=device_token_hash,
                created_at=now,
                last_used_at=now,
            )
        )

    else:
        # Update metadata + rotate token.
        device.hostname = payload.hostname or device.hostname
        device.os = payload.os or device.os
        device.os_version = payload.os_version or device.os_version
        device.arch = payload.arch or device.arch
        device.agent_version = payload.agent_version or device.agent_version
        device.tags = payload.tags or device.tags

        device_token, _ = rotate_device_token(
            db=scoped_db,
            device=device,
            now=now,
            reason="re-enroll",
            actor=None,
            set_last_used=True,
        )

        device.last_seen_at = now
        scoped_db.add(device)

    # Mark token used atomically.
    # IMPORTANT: disable ORM "evaluate" synchronization for this bulk update.
    # In tests (and in some legacy DB states) EnrollToken.expires_at can be
    # offset-naive while `now` is offset-aware, which causes SQLAlchemy's Python
    # evaluator to raise "can't compare offset-naive and offset-aware datetimes".
    # We don't rely on in-session synchronization here, so `synchronize_session=False`
    # is safe and avoids the crash.
    stmt = (
        update(EnrollToken)
        .where(
            and_(
                EnrollToken.id == enroll_token.id,
                EnrollToken.used_at.is_(None),
                EnrollToken.revoked_at.is_(None),
                or_(EnrollToken.expires_at.is_(None), EnrollToken.expires_at > now_db),
            )
        )
        .values(used_at=now_db, used_by_device_id=device.id)
        .execution_options(synchronize_session=False)
    )
    update_result = scoped_db.execute(stmt)

    if update_result.rowcount != 1:
        scoped_db.rollback()
        record_enroll_attempt(outcome="fail", reason="used")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Enroll token already used"
        )

    scoped_db.commit()
    record_enroll_attempt(outcome="success", reason="other")

    return EnrollResponse(device_id=str(device.id), device_token=device_token)
