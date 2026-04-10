from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceGroupMembership,
    DeviceStatus,
    DeviceUpdateOffer,
    Policy,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    TenantIntegrationInsight,
    UpdateApproval,
)
from baseliner_server.services.device_capabilities import device_supports_update_command

VALID_SOURCES = {"winget", "windows_update"}
VALID_WINDOWS_CLASSIFICATIONS = {"security", "quality"}
VALID_SCOPE_TYPES = {"tenant", "device", "group"}

FRESHNESS_AGING_HOURS = 24
FRESHNESS_STALE_HOURS = 72
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SPINNER_LINE_RE = re.compile(r"^\s*[-\\|/]\s*$")
_PROGRESS_HINT_RE = re.compile(r"MB\s*/\s*MB|KB\s*/\s*MB|KB\s*/\s*KB", re.IGNORECASE)
_BLOCK_CHARS_RE = re.compile(r"[█▓▒░]+")
_GARBLED_BLOCK_RE = re.compile(r"(?:Γû[êÆ]){3,}", re.IGNORECASE)
_UPDATE_OUTPUT_TEXT_KEYS = {"stdout", "stderr", "stdout_tail", "stderr_tail", "error"}


def _normalize_utc_datetime(value: Any) -> datetime:
    if isinstance(value, str):
        candidate = value.strip()
        if candidate.endswith("Z"):
            candidate = f"{candidate[:-1]}+00:00"
        value = datetime.fromisoformat(candidate)
    if not isinstance(value, datetime):
        raise TypeError("expected datetime-compatible value")
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def clean_update_terminal_output(text: str | None) -> str:
    raw = str(text or "")
    if not raw:
        return ""

    normalized = _ANSI_RE.sub("", raw)
    lines: list[str] = []
    for entry in normalized.splitlines():
        line = (entry or "").rstrip()
        if not line:
            lines.append("")
            continue
        if _SPINNER_LINE_RE.match(line):
            continue
        if _PROGRESS_HINT_RE.search(line) and (
            _BLOCK_CHARS_RE.search(line) or _GARBLED_BLOCK_RE.search(line)
        ):
            continue
        if (_BLOCK_CHARS_RE.search(line) or _GARBLED_BLOCK_RE.search(line)) and len(line) > 40:
            continue
        lines.append(line)

    collapsed: list[str] = []
    for line in lines:
        if line == "" and collapsed and collapsed[-1] == "":
            continue
        collapsed.append(line)
    return "\n".join(collapsed).strip()


def sanitize_update_command_data(value: Any) -> Any:
    if isinstance(value, list):
        return [sanitize_update_command_data(item) for item in value]
    if not isinstance(value, dict):
        return value

    sanitized: dict[str, Any] = {}
    for key, item in value.items():
        key_name = str(key).strip().lower()
        if isinstance(item, str) and key_name in _UPDATE_OUTPUT_TEXT_KEYS:
            sanitized[key] = clean_update_terminal_output(item)
            continue
        sanitized[key] = sanitize_update_command_data(item)
    return sanitized


def sanitize_update_command_json_text(text: str | None) -> str | None:
    raw = str(text or "").strip()
    if not raw:
        return text
    try:
        payload = json.loads(raw)
    except Exception:
        cleaned = clean_update_terminal_output(raw)
        return cleaned or None
    if not isinstance(payload, dict):
        cleaned = clean_update_terminal_output(raw)
        return cleaned or None
    return json.dumps(sanitize_update_command_data(payload), sort_keys=True)


def compute_offer_freshness(detected_at: Any, now: Any) -> tuple[str, float | None]:
    """Return (freshness_state, age_hours) for an offer based on its detection timestamp."""
    try:
        normalized_now = _normalize_utc_datetime(now)
        normalized_detected_at = _normalize_utc_datetime(detected_at)
        age_hours = (normalized_now - normalized_detected_at).total_seconds() / 3600
    except Exception:
        return "stale", None
    if age_hours < FRESHNESS_AGING_HOURS:
        return "fresh", round(age_hours, 2)
    if age_hours < FRESHNESS_STALE_HOURS:
        return "aging", round(age_hours, 2)
    return "stale", round(age_hours, 2)


def build_library_winget_lookup(
    db: Session, *, tenant_id: uuid.UUID
) -> dict[str, dict[str, str]]:
    """Return a map of normalized winget_id -> {id, name} for all active, visible library items."""
    rows = list(
        db.scalars(
            select(SoftwareLibraryItem).where(
                SoftwareLibraryItem.active.is_(True),
                SoftwareLibraryItem.winget_id.isnot(None),
                or_(
                    SoftwareLibraryItem.scope == SoftwareLibraryScope.global_,
                    and_(
                        SoftwareLibraryItem.scope.in_(
                            [SoftwareLibraryScope.local, SoftwareLibraryScope.tenant]
                        ),
                        SoftwareLibraryItem.tenant_id == tenant_id,
                    ),
                ),
            )
        ).all()
    )
    result: dict[str, dict[str, str]] = {}
    for row in rows:
        key = str(row.winget_id or "").strip().lower()
        if key:
            result[key] = {"id": str(row.id), "name": str(row.name or "")}
    return result


def build_tenant_policy_winget_lookup(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    library_lookup: dict[str, dict[str, str]],
) -> dict[str, dict[str, str | None]]:
    """Return normalized winget package ids declared in active tenant policies."""
    policies = list(
        db.scalars(
            select(Policy).where(
                Policy.tenant_id == tenant_id,
                Policy.is_active.is_(True),
            )
        ).all()
    )
    if not policies:
        return {}

    library_by_item_id = {
        str(meta["id"]): package_id
        for package_id, meta in library_lookup.items()
        if str(meta.get("id") or "").strip()
    }

    result: dict[str, dict[str, str | None]] = {}
    for policy in policies:
        resources = policy.document.get("resources") if isinstance(policy.document, dict) else None
        if not isinstance(resources, list):
            continue
        for resource in resources:
            if not isinstance(resource, dict):
                continue
            resource_type = str(resource.get("type") or "").strip().lower()
            if resource_type == "winget.package":
                pkg_id: str | None = None
                for key in ("package_id", "packageId", "winget_id", "wingetId", "package"):
                    value = resource.get(key)
                    if isinstance(value, str) and value.strip():
                        pkg_id = value.strip().lower()
                        break
                if not pkg_id:
                    continue
                software_item_id = str(resource.get("software_item_id") or "").strip() or None
                result[pkg_id] = {"software_item_id": software_item_id}
                continue

            if resource_type != "software.library_item":
                continue

            software_item_id = str(resource.get("id") or "").strip()
            if not software_item_id:
                continue
            package_id = library_by_item_id.get(software_item_id)
            if not package_id:
                continue
            result[package_id] = {"software_item_id": software_item_id}
    return result


def extract_policy_winget_ids(policy: dict[str, Any]) -> dict[str, dict[str, str | None]]:
    """Extract normalized package_id -> {software_item_id} for winget.package resources in a compiled policy document."""
    resources = policy.get("resources") if isinstance(policy, dict) else None
    if not isinstance(resources, list):
        return {}
    result: dict[str, dict[str, str | None]] = {}
    for res in resources:
        if not isinstance(res, dict):
            continue
        if str(res.get("type") or "").strip().lower() != "winget.package":
            continue
        pkg_id: str | None = None
        for key in ("package_id", "packageId", "winget_id", "wingetId", "package"):
            v = res.get(key)
            if isinstance(v, str) and v.strip():
                pkg_id = v.strip().lower()
                break
        if not pkg_id:
            continue
        software_item_id = str(res.get("software_item_id") or "").strip() or None
        result[pkg_id] = {"software_item_id": software_item_id}
    return result


def enrich_offer_record(
    row: DeviceUpdateOffer,
    *,
    now: Any,
    library_lookup: dict[str, dict[str, str]],
    policy_winget_ids: dict[str, dict[str, str | None]] | None,
) -> dict[str, Any]:
    """Return freshness and ownership enrichment fields for a single offer row."""
    freshness_state, freshness_age_hours = compute_offer_freshness(row.detected_at, now)

    ownership_state: str | None = None
    ownership_library_item_id: str | None = None
    ownership_library_item_name: str | None = None

    if row.source == "windows_update":
        ownership_state = "windows_update"
    else:
        key = str(row.update_key or "").strip().lower()
        if policy_winget_ids is not None and key in policy_winget_ids:
            ownership_state = "managed_by_policy"
            software_item_id = policy_winget_ids[key].get("software_item_id")
            lib = library_lookup.get(key)
            if lib:
                ownership_library_item_id = software_item_id or lib["id"]
                ownership_library_item_name = lib["name"]
            elif software_item_id:
                ownership_library_item_id = software_item_id
        elif key in library_lookup:
            ownership_state = "library_managed"
            lib = library_lookup[key]
            ownership_library_item_id = lib["id"]
            ownership_library_item_name = lib["name"]
        else:
            ownership_state = "ad_hoc"

    return {
        "freshness_state": freshness_state,
        "freshness_age_hours": freshness_age_hours,
        "ownership_state": ownership_state,
        "ownership_library_item_id": ownership_library_item_id,
        "ownership_library_item_name": ownership_library_item_name,
    }


def normalize_sources(raw: list[str] | tuple[str, ...] | None) -> list[str]:
    values = [str(item or "").strip().lower() for item in (raw or [])]
    return [value for value in values if value in VALID_SOURCES] or ["winget", "windows_update"]


def normalize_windows_classifications(raw: list[str] | tuple[str, ...] | None) -> list[str]:
    values = [str(item or "").strip().lower() for item in (raw or [])]
    return [value for value in values if value in VALID_WINDOWS_CLASSIFICATIONS] or [
        "security",
        "quality",
    ]


def normalize_scope(scope_type: str, scope_id: str | None) -> tuple[str, str | None]:
    resolved_scope_type = str(scope_type or "tenant").strip().lower()
    if resolved_scope_type not in VALID_SCOPE_TYPES:
        resolved_scope_type = "tenant"
    resolved_scope_id = str(scope_id or "").strip() or None
    if resolved_scope_type == "tenant":
        resolved_scope_id = None
    return resolved_scope_type, resolved_scope_id


def resolve_scope_device_ids(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    scope_type: str,
    scope_id: str | None,
) -> list[uuid.UUID]:
    resolved_scope_type, resolved_scope_id = normalize_scope(scope_type, scope_id)
    if resolved_scope_type == "tenant":
        return list(
            db.scalars(
                select(Device.id).where(
                    Device.tenant_id == tenant_id,
                    Device.status != DeviceStatus.deleted,
                )
            ).all()
        )
    if resolved_scope_type == "device" and resolved_scope_id:
        try:
            device_id = uuid.UUID(resolved_scope_id)
        except ValueError:
            return []
        row = db.get(Device, device_id)
        if row is None or row.tenant_id != tenant_id or row.status == DeviceStatus.deleted:
            return []
        return [device_id]
    if resolved_scope_type == "group" and resolved_scope_id:
        try:
            group_id = uuid.UUID(resolved_scope_id)
        except ValueError:
            return []
        return list(
            db.scalars(
                select(DeviceGroupMembership.device_id).where(
                    DeviceGroupMembership.tenant_id == tenant_id,
                    DeviceGroupMembership.group_id == group_id,
                    DeviceGroupMembership.matched.is_(True),
                )
            ).all()
        )
    return []


def upsert_update_approval(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    scope_type: str,
    scope_id: str | None,
    status: str,
    sources: list[str],
    windows_classifications: list[str],
    reboot_policy: str,
    approval_required: bool,
    reason: str | None,
    actor: str | None,
) -> UpdateApproval:
    resolved_scope_type, resolved_scope_id = normalize_scope(scope_type, scope_id)
    row = db.scalar(
        select(UpdateApproval).where(
            UpdateApproval.tenant_id == tenant_id,
            UpdateApproval.scope_type == resolved_scope_type,
            UpdateApproval.scope_id == resolved_scope_id,
        )
    )
    now = utcnow()
    if row is None:
        row = UpdateApproval(
            tenant_id=tenant_id,
            scope_type=resolved_scope_type,
            scope_id=resolved_scope_id,
            created_by=actor,
        )
    row.status = "approved" if str(status or "").strip().lower() == "approved" else "paused"
    row.sources_json = normalize_sources(sources)
    row.windows_classifications_json = normalize_windows_classifications(windows_classifications)
    row.reboot_policy = "allow" if str(reboot_policy or "").strip().lower() == "allow" else "defer"
    row.approval_required = bool(approval_required)
    row.reason = (reason or "").strip() or None
    if row.status == "approved":
        row.approved_at = now
    else:
        row.paused_at = now
    db.add(row)
    db.flush()
    return row


def get_effective_update_approval(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    scope_type: str,
    scope_id: str | None,
) -> UpdateApproval | None:
    resolved_scope_type, resolved_scope_id = normalize_scope(scope_type, scope_id)
    candidates: list[tuple[str, str | None]] = []
    if resolved_scope_type == "device" and resolved_scope_id:
        candidates.append(("device", resolved_scope_id))
    if resolved_scope_type == "group" and resolved_scope_id:
        candidates.append(("group", resolved_scope_id))
    candidates.append(("tenant", None))
    for candidate_scope_type, candidate_scope_id in candidates:
        row = db.scalar(
            select(UpdateApproval).where(
                UpdateApproval.tenant_id == tenant_id,
                UpdateApproval.scope_type == candidate_scope_type,
                UpdateApproval.scope_id == candidate_scope_id,
            )
        )
        if row is not None:
            return row
    return None


def enqueue_update_command(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    action: str,
    trigger: str,
    sources: list[str],
    windows_classifications: list[str],
    reboot_policy: str,
    reason: str | None,
    schedule_id: str | None = None,
) -> tuple[DeviceCommand | None, bool]:
    op = "update_scan" if action == "scan" else "update_install"
    device = db.get(Device, device_id)
    if device is None or not device_supports_update_command(device, op):
        return None, False

    active_commands = list(
        db.scalars(
            select(DeviceCommand)
            .where(
                DeviceCommand.tenant_id == tenant_id,
                DeviceCommand.device_id == device_id,
                DeviceCommand.type == DeviceCommandType.one_off,
                DeviceCommand.status.in_(
                    [DeviceCommandStatus.pending, DeviceCommandStatus.leased]
                ),
            )
            .order_by(DeviceCommand.created_at.desc())
        ).all()
    )
    for existing in active_commands:
        if not is_update_command(existing):
            continue
        existing_payload = existing.payload if isinstance(existing.payload, dict) else {}
        if str(existing_payload.get("op") or "").strip().lower() == op:
            return existing, False

    payload: dict[str, Any] = {
        "op": op,
        "source": "updates",
        "trigger": trigger,
        "sources": normalize_sources(sources),
        "windows_classifications": normalize_windows_classifications(windows_classifications),
        "reboot_policy": "allow" if reboot_policy == "allow" else "defer",
    }
    if reason:
        payload["reason"] = reason
    if schedule_id:
        payload["schedule_id"] = schedule_id
    cmd = DeviceCommand(
        tenant_id=tenant_id,
        device_id=device_id,
        type=DeviceCommandType.one_off,
        payload=payload,
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
    )
    db.add(cmd)
    db.flush()
    return cmd, True


def _command_output_json(row: DeviceCommand) -> dict[str, Any]:
    text = (row.output or "").strip()
    if not text:
        return {}
    try:
        payload = json.loads(text)
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    return sanitize_update_command_data(payload) if is_update_command(row) else payload


def is_update_command(row: DeviceCommand) -> bool:
    payload = row.payload if isinstance(row.payload, dict) else {}
    if row.type != DeviceCommandType.one_off:
        return False
    if str(payload.get("source") or "").strip().lower() != "updates":
        return False
    return str(payload.get("op") or "").strip().lower() in {"update_scan", "update_install"}


def replace_device_update_offers(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    source: str,
    offers: list[dict[str, Any]],
) -> None:
    normalized_source = str(source or "").strip().lower()
    if normalized_source not in VALID_SOURCES:
        return
    db.execute(
        delete(DeviceUpdateOffer).where(
            DeviceUpdateOffer.tenant_id == tenant_id,
            DeviceUpdateOffer.device_id == device_id,
            DeviceUpdateOffer.source == normalized_source,
        )
    )
    now = utcnow()
    for item in offers:
        if not isinstance(item, dict):
            continue
        update_key = str(item.get("update_key") or "").strip()
        title = str(item.get("title") or update_key).strip()
        if not update_key or not title:
            continue
        kb_ids = item.get("kb_ids")
        if not isinstance(kb_ids, list):
            kb_ids = []
        raw = dict(item.get("raw") or item)
        row = DeviceUpdateOffer(
            tenant_id=tenant_id,
            device_id=device_id,
            source=normalized_source,
            update_key=update_key,
            title=title,
            classification=str(item.get("classification") or "").strip().lower() or None,
            kb_ids_json=[str(value).strip() for value in kb_ids if str(value).strip()],
            current_version=str(item.get("current_version") or "").strip() or None,
            available_version=str(item.get("available_version") or "").strip() or None,
            reboot_required=bool(item.get("reboot_required")),
            status=str(item.get("status") or "available").strip().lower() or "available",
            raw=raw,
            detected_at=now,
            last_seen_at=now,
        )
        db.add(row)


def sync_update_offers_from_command(
    db: Session,
    *,
    row: DeviceCommand,
) -> None:
    if not is_update_command(row):
        return
    output = _command_output_json(row)
    offers_by_source = output.get("offers_by_source")
    if not isinstance(offers_by_source, dict):
        return
    for source, offers in offers_by_source.items():
        if not isinstance(offers, list):
            continue
        replace_device_update_offers(
            db,
            tenant_id=row.tenant_id,
            device_id=row.device_id,
            source=str(source),
            offers=[offer for offer in offers if isinstance(offer, dict)],
        )


def summarize_updates(db: Session, *, tenant_id: uuid.UUID) -> dict[str, Any]:
    total_available = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceUpdateOffer)
            .where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
            )
        )
        or 0
    )
    winget_available = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceUpdateOffer)
            .where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
                DeviceUpdateOffer.source == "winget",
            )
        )
        or 0
    )
    windows_update_available = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceUpdateOffer)
            .where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
                DeviceUpdateOffer.source == "windows_update",
            )
        )
        or 0
    )
    reboot_required_devices = int(
        db.scalar(
            select(func.count(func.distinct(DeviceUpdateOffer.device_id))).where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
                DeviceUpdateOffer.reboot_required.is_(True),
            )
        )
        or 0
    )
    approved_scopes = int(
        db.scalar(
            select(func.count())
            .select_from(UpdateApproval)
            .where(UpdateApproval.tenant_id == tenant_id, UpdateApproval.status == "approved")
        )
        or 0
    )
    paused_scopes = int(
        db.scalar(
            select(func.count())
            .select_from(UpdateApproval)
            .where(UpdateApproval.tenant_id == tenant_id, UpdateApproval.status == "paused")
        )
        or 0
    )
    intune_open_insights = int(
        db.scalar(
            select(func.count())
            .select_from(TenantIntegrationInsight)
            .where(
                TenantIntegrationInsight.tenant_id == tenant_id,
                TenantIntegrationInsight.provider == "microsoft365",
                TenantIntegrationInsight.category == "software_update",
                TenantIntegrationInsight.status.in_(
                    ["open", "accepted", "in_progress", "remediating"]
                ),
            )
        )
        or 0
    )
    now = utcnow()
    stale_cutoff = now - timedelta(hours=FRESHNESS_STALE_HOURS)
    aging_cutoff = now - timedelta(hours=FRESHNESS_AGING_HOURS)
    stale_offer_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceUpdateOffer)
            .where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
                DeviceUpdateOffer.detected_at < stale_cutoff,
            )
        )
        or 0
    )
    stale_device_count = int(
        db.scalar(
            select(func.count(func.distinct(DeviceUpdateOffer.device_id)))
            .select_from(DeviceUpdateOffer)
            .where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
                DeviceUpdateOffer.detected_at < stale_cutoff,
            )
        )
        or 0
    )
    aging_offer_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceUpdateOffer)
            .where(
                DeviceUpdateOffer.tenant_id == tenant_id,
                DeviceUpdateOffer.status == "available",
                DeviceUpdateOffer.detected_at >= stale_cutoff,
                DeviceUpdateOffer.detected_at < aging_cutoff,
            )
        )
        or 0
    )
    return {
        "total_available": total_available,
        "winget_available": winget_available,
        "windows_update_available": windows_update_available,
        "reboot_required_devices": reboot_required_devices,
        "approved_scopes": approved_scopes,
        "paused_scopes": paused_scopes,
        "intune_open_insights": intune_open_insights,
        "stale_offer_count": stale_offer_count,
        "stale_device_count": stale_device_count,
        "aging_offer_count": aging_offer_count,
    }


def list_update_history(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    limit: int = 50,
) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(DeviceCommand)
            .where(
                DeviceCommand.tenant_id == tenant_id,
                DeviceCommand.type == DeviceCommandType.one_off,
            )
            .order_by(DeviceCommand.created_at.desc())
            .limit(limit * 5)
        ).all()
    )
    rows = [row for row in rows if is_update_command(row)][:limit]
    device_ids = {row.device_id for row in rows}
    devices = {
        row.id: row
        for row in db.scalars(select(Device).where(Device.id.in_(list(device_ids)))).all()
        if device_ids
    }
    items: list[dict[str, Any]] = []
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        output = _command_output_json(row)
        device = devices.get(row.device_id)
        action = (
            "scan" if str(payload.get("op") or "").strip().lower() == "update_scan" else "install"
        )
        lifecycle_state, failure_class, summary = classify_update_history_entry(
            row=row,
            action=action,
            output=output,
        )
        items.append(
            {
                "command_id": str(row.id),
                "device_id": str(row.device_id),
                "device_hostname": device.hostname if device is not None else None,
                "action": action,
                "trigger": str(payload.get("trigger") or "unknown"),
                "status": row.status.value,
                "lifecycle_state": lifecycle_state,
                "failure_class": failure_class,
                "summary": summary,
                "created_at": row.created_at,
                "finished_at": row.finished_at,
                "payload": payload,
                "output": output,
                "error": clean_update_terminal_output(row.error) or None,
            }
        )
    return items


def build_command_completion_summary(output: dict[str, Any]) -> str:
    counts = output.get("counts")
    if not isinstance(counts, dict):
        return ""
    parts: list[str] = []
    for key in ("available", "installed", "failed", "remaining"):
        value = counts.get(key)
        if isinstance(value, int):
            parts.append(f"{key}={value}")
    return ", ".join(parts)


def _output_count(output: dict[str, Any], key: str) -> int | None:
    counts = output.get("counts")
    if not isinstance(counts, dict):
        return None
    value = counts.get(key)
    return value if isinstance(value, int) else None


def classify_update_failure(row: DeviceCommand, *, output: dict[str, Any]) -> str | None:
    if row.status != DeviceCommandStatus.failed:
        return None
    haystack = " ".join(
        [
            str(row.error or ""),
            str(output.get("stderr") or ""),
            str(output.get("stdout") or ""),
        ]
    ).lower()
    if "convertfrom-json" in haystack or "parser" in haystack:
        return "parser_failure"
    if "winget is not available" in haystack:
        return "missing_dependency"
    if "winget" in haystack:
        return "winget_failure"
    if "windows update" in haystack or "microsoft.update.session" in haystack:
        return "windows_update_failure"
    return "execution_failure"


def classify_update_history_entry(
    *,
    row: DeviceCommand,
    action: str,
    output: dict[str, Any],
) -> tuple[str, str | None, str | None]:
    if row.status == DeviceCommandStatus.pending:
        return "queued", None, None
    if row.status == DeviceCommandStatus.leased:
        return ("installing" if action == "install" else "scanning"), None, None
    if row.status == DeviceCommandStatus.canceled:
        return "canceled", None, clean_update_terminal_output(row.error) or None
    if row.status == DeviceCommandStatus.expired:
        return "expired", None, clean_update_terminal_output(row.error) or None
    if row.status == DeviceCommandStatus.failed:
        return (
            "failed",
            classify_update_failure(row, output=output),
            clean_update_terminal_output(row.error) or None,
        )

    summary = build_command_completion_summary(output) or None
    if action == "scan":
        available = _output_count(output, "available")
        if available == 0:
            return "scan_succeeded", None, "available=0"
        return "scan_succeeded", None, summary

    failed = _output_count(output, "failed") or 0
    remaining = _output_count(output, "remaining") or 0
    reboot_pending = bool(output.get("reboot_required") or output.get("reboot_deferred"))
    installed = _output_count(output, "installed") or 0
    if reboot_pending:
        return "reboot_pending", None, summary or "reboot pending"
    if failed > 0 or remaining > 0:
        return "install_partial", None, summary
    if installed >= 0:
        return "verified", None, summary or "installed=0"
    return "verified", None, summary
