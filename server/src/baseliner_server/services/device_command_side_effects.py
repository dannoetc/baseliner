import logging
import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from baseliner_server.db.models import Device, DeviceAuthToken, DeviceCommand, DeviceCommandType

logger = logging.getLogger(__name__)

_REDACTED = "[redacted]"


def sanitize_rotate_token_payload(payload: object) -> dict:
    """Redact plaintext token material from rotate_token command payloads."""
    payload_obj = dict(payload) if isinstance(payload, dict) else {}
    if "new_token" in payload_obj:
        payload_obj["new_token"] = _REDACTED
    return payload_obj


def apply_rotate_token_terminal_side_effect(
    db: Session,
    *,
    row: DeviceCommand,
    status: str,
    now: datetime,
) -> None:
    """Finalize rotate_token commands after they reach a terminal state."""
    if row.type != DeviceCommandType.rotate_token:
        return

    payload = dict(row.payload) if isinstance(row.payload, dict) else {}
    redacted_payload = sanitize_rotate_token_payload(payload)
    if redacted_payload != payload:
        row.payload = redacted_payload
        db.add(row)

    try:
        if status == "succeeded":
            old_token_id_raw = payload.get("old_token_id")
            if old_token_id_raw:
                old_tok = db.get(DeviceAuthToken, uuid.UUID(str(old_token_id_raw)))
                if old_tok and old_tok.device_id == row.device_id and old_tok.revoked_at is None:
                    old_tok.revoked_at = now
                    db.add(old_tok)

                    # Keep legacy device-level token revocation fields in sync.
                    dev = db.get(Device, row.device_id)
                    if dev:
                        dev.token_revoked_at = now
                        dev.revoked_auth_token_hash = old_tok.token_hash
                        db.add(dev)
        else:
            new_token_id_raw = payload.get("new_token_id")
            if new_token_id_raw:
                new_tok = db.get(DeviceAuthToken, uuid.UUID(str(new_token_id_raw)))
                if new_tok and new_tok.device_id == row.device_id and new_tok.revoked_at is None:
                    new_tok.revoked_at = now
                    db.add(new_tok)
    except Exception:
        logger.warning(
            "Failed to apply token rotation side effect for command %s status=%s",
            row.id,
            status,
            exc_info=True,
        )
