import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.orm import Session

from baseliner_server.api.deps import _enforce_tenant_active, _get_tenant, get_db, hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.crypto import decrypt_secret
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    Device,
    DeviceAuthToken,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroup,
    DeviceGroupMembership,
    DeviceStatus,
    EnrollToken,
)
from baseliner_server.observability.metrics import record_enroll_attempt
from baseliner_server.schemas.enroll import EnrollRequest, EnrollResponse
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.device_tokens import rotate_device_token

router = APIRouter(tags=["enroll"])
logger = logging.getLogger(__name__)


def _coerce_aware_utc(dt: datetime) -> datetime:
    """Coerce a possibly-naive datetime to timezone-aware UTC.

    In mixed test/prod environments we can end up with a mix of naive and
    timezone-aware datetimes (e.g., SQLite vs Postgres). Treat naive values
    as UTC and normalize aware values to UTC.
    """

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_bulk_enroll_token(value: str) -> tuple[uuid.UUID, str] | None:
    parts = value.split(".", 1)
    if len(parts) != 2:
        return None
    token_id_raw, signature = parts
    try:
        token_id = uuid.UUID(token_id_raw)
    except Exception:
        return None
    if not signature:
        return None
    return token_id, signature


def _bulk_token_signature(secret: str, device_key: str) -> str:
    return hmac.new(secret.encode("utf-8"), device_key.encode("utf-8"), hashlib.sha256).hexdigest()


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

    derived_token = _parse_bulk_enroll_token(payload.enroll_token)
    derived_validated = False
    enroll_token = None
    if derived_token is not None:
        token_id, signature = derived_token
        enroll_token = scoped_db.scalar(select(EnrollToken).where(EnrollToken.id == token_id))
        if enroll_token and (enroll_token.kind or "single").lower() == "bulk":
            bulk_secret_plain = None
            if enroll_token.bulk_secret_encrypted:
                try:
                    bulk_secret_plain = decrypt_secret(enroll_token.bulk_secret_encrypted)
                except RuntimeError as exc:
                    if "BASELINER_BULK_SECRET_KEY" in str(exc):
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail=(
                                "Server misconfigured: BASELINER_BULK_SECRET_KEY is not configured"
                            ),
                        ) from exc
                    record_enroll_attempt(outcome="fail", reason="invalid")
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid enroll token"
                    ) from exc
            elif enroll_token.bulk_secret:
                logger.warning(
                    "Enroll token %s uses deprecated plaintext bulk_secret fallback",
                    enroll_token.id,
                )
                bulk_secret_plain = enroll_token.bulk_secret

            if not bulk_secret_plain:
                record_enroll_attempt(outcome="fail", reason="invalid")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid enroll token"
                )
            expected = _bulk_token_signature(bulk_secret_plain, payload.device_key)
            if not hmac.compare_digest(expected, signature):
                record_enroll_attempt(outcome="fail", reason="invalid")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid enroll token"
                )
            derived_validated = True
        else:
            enroll_token = None
    if enroll_token is None:
        token_hash = hash_token(payload.enroll_token)
        enroll_token = scoped_db.scalar(
            select(EnrollToken).where(EnrollToken.token_hash == token_hash)
        )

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
    token_kind = (enroll_token.kind or "single").lower()
    is_bulk = token_kind == "bulk"
    if is_bulk and not derived_validated:
        record_enroll_attempt(outcome="fail", reason="invalid")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid enroll token")
    if not is_bulk and enroll_token.used_at is not None:
        record_enroll_attempt(outcome="fail", reason="used")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Enroll token already used"
        )
    if (
        is_bulk
        and enroll_token.max_uses is not None
        and enroll_token.uses_count >= enroll_token.max_uses
    ):
        record_enroll_attempt(outcome="fail", reason="used")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Enroll token usage limit reached"
        )
    if enroll_token.expires_at is not None and _coerce_aware_utc(enroll_token.expires_at) <= now:
        record_enroll_attempt(outcome="fail", reason="expired")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enroll token expired")
    if enroll_token.allowed_prefix and not payload.device_key.startswith(
        enroll_token.allowed_prefix
    ):
        record_enroll_attempt(outcome="fail", reason="invalid")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enroll token invalid")
    if enroll_token.allowed_tags:
        payload_tags = payload.tags or {}
        # Require dict-like tags with truthy values (not just key presence), so callers
        # cannot satisfy allowed_tags by sending {"tag": false} or an empty placeholder.
        missing_tags = [tag for tag in enroll_token.allowed_tags if not payload_tags.get(tag)]
        if missing_tags:
            record_enroll_attempt(outcome="fail", reason="invalid")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Enroll token invalid"
            )
    if enroll_token.device_group_id is not None:
        group = scoped_db.scalar(
            select(DeviceGroup).where(
                DeviceGroup.id == enroll_token.device_group_id,
                DeviceGroup.tenant_id == tenant_id,
            )
        )
        if group is None:
            record_enroll_attempt(outcome="fail", reason="invalid")
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Enroll token invalid")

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

    if device is not None and settings.enforce_device_key_uniqueness:
        record_enroll_attempt(outcome="fail", reason="duplicate")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Device key already enrolled; device_key must be unique within the tenant",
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
        if enroll_token.device_group_id is not None:
            scoped_db.add(
                DeviceGroupMembership(
                    tenant_id=tenant_id,
                    group_id=enroll_token.device_group_id,
                    device_id=device.id,
                    matched=True,
                    matched_at=now,
                )
            )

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

        # Auto-enqueue preflight_summary command on first enrollment
        try:
            preflight_cmd = DeviceCommand(
                tenant_id=tenant_id,
                device_id=device.id,
                type=DeviceCommandType.one_off,
                payload={"op": "preflight_summary"},
                status=DeviceCommandStatus.pending,
                created_at=now,
                expires_at=None,
            )
            scoped_db.add(preflight_cmd)
            logger.info(
                "Auto-enqueued preflight_summary command for device %s (id: %s)",
                device.device_key,
                device.id,
            )
        except Exception as e:
            logger.error(
                "Failed to auto-enqueue preflight_summary for device %s: %s",
                device.device_key,
                e,
            )
            # Best-effort: don't fail enrollment if preflight enqueue fails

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
        if enroll_token.device_group_id is not None:
            membership = scoped_db.scalar(
                select(DeviceGroupMembership).where(
                    DeviceGroupMembership.group_id == enroll_token.device_group_id,
                    DeviceGroupMembership.device_id == device.id,
                )
            )
            if membership is None:
                scoped_db.add(
                    DeviceGroupMembership(
                        tenant_id=tenant_id,
                        group_id=enroll_token.device_group_id,
                        device_id=device.id,
                        matched=True,
                        matched_at=now,
                    )
                )

    # Mark token used atomically.
    # IMPORTANT: disable ORM "evaluate" synchronization for this bulk update.
    # In tests (and in some legacy DB states) EnrollToken.expires_at can be
    # offset-naive while `now` is offset-aware, which causes SQLAlchemy's Python
    # evaluator to raise "can't compare offset-naive and offset-aware datetimes".
    # We don't rely on in-session synchronization here, so `synchronize_session=False`
    # is safe and avoids the crash.
    if is_bulk:
        stmt = (
            update(EnrollToken)
            .where(
                and_(
                    EnrollToken.id == enroll_token.id,
                    EnrollToken.used_at.is_(None),
                    EnrollToken.revoked_at.is_(None),
                    or_(EnrollToken.expires_at.is_(None), EnrollToken.expires_at > now_db),
                    or_(
                        EnrollToken.max_uses.is_(None),
                        EnrollToken.uses_count < EnrollToken.max_uses,
                    ),
                )
            )
            .values(
                uses_count=EnrollToken.uses_count + 1,
                used_by_device_id=device.id,
                used_at=case(
                    (
                        and_(
                            EnrollToken.max_uses.is_not(None),
                            EnrollToken.uses_count + 1 >= EnrollToken.max_uses,
                        ),
                        now_db,
                    ),
                    else_=EnrollToken.used_at,
                ),
            )
            .execution_options(synchronize_session=False)
        )
    else:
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
            .values(
                used_at=now_db,
                used_by_device_id=device.id,
                uses_count=EnrollToken.uses_count + 1,
            )
            .execution_options(synchronize_session=False)
        )
    update_result = scoped_db.execute(stmt)

    if update_result.rowcount != 1:
        scoped_db.rollback()
        record_enroll_attempt(outcome="fail", reason="used")
        detail = "Enroll token usage limit reached" if is_bulk else "Enroll token already used"
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)

    if is_bulk:
        emit_admin_audit(
            scoped_db.db,
            request,
            tenant_id=tenant_id,
            actor_id=payload.device_key,
            actor_type="device",
            action="enroll.bulk",
            target_type="enroll_token",
            target_id=str(enroll_token.id),
            data={
                "token_kind": enroll_token.kind,
                "token_id": str(enroll_token.id),
                "device_key": payload.device_key,
            },
        )

    scoped_db.commit()
    record_enroll_attempt(outcome="success", reason="other")

    return EnrollResponse(device_id=str(device.id), device_token=device_token)
