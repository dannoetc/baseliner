from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    FeedChannel,
    FeedSyncState,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibrarySupportTier,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareLibrarySupportTier,
    SoftwareLibraryVersion,
    SoftwareSourceType,
    SoftwareVersionStatus,
)
from baseliner_server.feed.signing import load_ed25519_public_key, verify_bundle
from baseliner_server.observability.metrics import record_feed_sync

logger = logging.getLogger(__name__)


@dataclass
class FeedSyncCounts:
    scripts_added: int = 0
    script_versions_added: int = 0
    software_added: int = 0
    software_versions_added: int = 0


@dataclass
class FeedSyncOutcome:
    applied: bool
    feed_revision: str | None
    counts: FeedSyncCounts
    message: str | None = None


def _ensure_state(db: Session) -> FeedSyncState:
    state = db.scalar(select(FeedSyncState).where(FeedSyncState.id == 1))
    if state is None:
        state = FeedSyncState(
            id=1,
            channel=settings.feed_channel,
            frozen=bool(settings.feed_freeze),
            last_checked_at=None,
            last_applied_revision=None,
            last_applied_at=None,
            last_error=None,
        )
        db.add(state)
        db.commit()
        db.refresh(state)
    return state


def get_feed_sync_state(db: Session) -> FeedSyncState:
    return _ensure_state(db)


def _fetch_latest_meta(client: httpx.Client, base_url: str, channel: str) -> dict[str, Any] | None:
    meta_url = f"{base_url.rstrip('/')}/{channel}/latest.meta"
    resp = client.get(meta_url, timeout=10)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()


def _fetch_latest_bundle(client: httpx.Client, base_url: str, channel: str) -> dict[str, Any]:
    bundle_url = f"{base_url.rstrip('/')}/{channel}/latest.json"
    resp = client.get(bundle_url, timeout=20)
    resp.raise_for_status()
    return resp.json()


def _sha256_json(bundle: dict[str, Any]) -> str:
    raw = json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return hashlib.sha256(raw).hexdigest()


def _parse_feed_channel(value: str) -> FeedChannel:
    try:
        return FeedChannel(value)
    except Exception as exc:
        raise ValueError("invalid feed channel") from exc


def _apply_scripts(db: Session, scripts: list[dict[str, Any]]) -> FeedSyncCounts:
    counts = FeedSyncCounts()
    for payload in scripts:
        item_id = _parse_uuid(payload.get("id"), label="script item id")
        if not item_id:
            raise ValueError("script item id missing")
        item = db.get(ScriptLibraryItem, item_id)
        if item is not None and item.scope != ScriptLibraryScope.global_:
            logger.warning("skipping script id=%s due to local scope", item_id)
            continue
        if item is None:
            item = ScriptLibraryItem(
                id=item_id,
                scope=ScriptLibraryScope.global_,
                tenant_id=None,
                name=payload.get("name") or "",
                description=payload.get("description"),
                support_tier=ScriptLibrarySupportTier(payload.get("support_tier") or "supported"),
                language=payload.get("language") or "powershell",
                body=payload.get("body") or "",
                sha256=payload.get("sha256") or "",
                active=bool(payload.get("active", True)),
                deprecated=bool(payload.get("deprecated", False)),
                created_by_actor_type="feed",
                created_by_actor_id="feed",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            db.add(item)
            counts.scripts_added += 1
        else:
            item.name = payload.get("name") or item.name
            item.description = payload.get("description")
            item.support_tier = ScriptLibrarySupportTier(payload.get("support_tier") or "supported")
            item.language = payload.get("language") or item.language
            item.active = bool(payload.get("active", True))
            item.deprecated = bool(payload.get("deprecated", False))

        versions_payload = payload.get("versions") or []
        versions_by_id = {v.get("version_id"): v for v in versions_payload}
        for version_payload in versions_payload:
            version_id = _parse_uuid(version_payload.get("version_id"), label="script version id")
            if not version_id:
                raise ValueError("script version id missing")
            version = db.get(ScriptLibraryVersion, version_id)
            if version is not None and version.script_item_id != item.id:
                logger.warning("skipping script version id=%s due to mismatched item", version_id)
                continue
            if version is None:
                version = ScriptLibraryVersion(
                    id=version_id,
                    script_item_id=item.id,
                    created_at=_parse_datetime(version_payload.get("created_at")),
                    created_by="feed",
                    content=version_payload.get("content") or "",
                    content_sha256=version_payload.get("sha256") or "",
                    status=ScriptVersionStatus(version_payload.get("status") or "published"),
                    message=version_payload.get("message"),
                    feed_channel=_parse_feed_channel(
                        version_payload.get("feed_channel") or "stable"
                    ),
                )
                db.add(version)
                counts.script_versions_added += 1

        latest_id = payload.get("latest_published_version_id")
        if latest_id:
            latest_uuid = _parse_uuid(latest_id, label="latest script version id")
            item.latest_published_version_id = latest_uuid
            latest_payload = versions_by_id.get(latest_id)
            if latest_payload:
                item.body = latest_payload.get("content") or item.body
                item.sha256 = latest_payload.get("sha256") or item.sha256
        item.updated_at = utcnow()
    return counts


def _apply_software(db: Session, software_items: list[dict[str, Any]]) -> FeedSyncCounts:
    counts = FeedSyncCounts()
    for payload in software_items:
        item_id = _parse_uuid(payload.get("id"), label="software item id")
        if not item_id:
            raise ValueError("software item id missing")
        source_type = SoftwareSourceType(payload.get("source_type") or "winget")
        winget_source = payload.get("winget_source")
        if source_type == SoftwareSourceType.winget:
            winget_source = str(winget_source or "").strip() or "winget"
        else:
            winget_source = None
        item = db.get(SoftwareLibraryItem, item_id)
        if item is not None and item.scope != SoftwareLibraryScope.global_:
            logger.warning("skipping software id=%s due to local scope", item_id)
            continue
        if item is None:
            item = SoftwareLibraryItem(
                id=item_id,
                scope=SoftwareLibraryScope.global_,
                tenant_id=None,
                name=payload.get("name") or "",
                publisher=payload.get("publisher"),
                description=payload.get("description"),
                category=payload.get("category"),
                support_tier=SoftwareLibrarySupportTier(payload.get("support_tier") or "supported"),
                source_type=source_type,
                winget_id=payload.get("winget_id"),
                winget_source=winget_source,
                winget_version=payload.get("winget_version"),
                pre_install_script_id=_parse_optional_uuid(payload.get("pre_install_script_id")),
                post_install_script_id=_parse_optional_uuid(payload.get("post_install_script_id")),
                ps_script=payload.get("ps_script"),
                ps_uninstall_script=payload.get("ps_uninstall_script"),
                detect_script=payload.get("detect_script"),
                install_timeout_seconds=payload.get("install_timeout_seconds"),
                active=bool(payload.get("active", True)),
                deprecated=bool(payload.get("deprecated", False)),
                created_by_actor_type="feed",
                created_by_actor_id="feed",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            db.add(item)
            counts.software_added += 1
        else:
            item.name = payload.get("name") or item.name
            item.publisher = payload.get("publisher")
            item.description = payload.get("description")
            item.category = payload.get("category")
            item.support_tier = SoftwareLibrarySupportTier(
                payload.get("support_tier") or "supported"
            )
            item.source_type = source_type
            item.winget_id = payload.get("winget_id")
            item.winget_source = winget_source
            item.winget_version = payload.get("winget_version")
            item.pre_install_script_id = _parse_optional_uuid(payload.get("pre_install_script_id"))
            item.post_install_script_id = _parse_optional_uuid(
                payload.get("post_install_script_id")
            )
            item.ps_script = payload.get("ps_script")
            item.ps_uninstall_script = payload.get("ps_uninstall_script")
            item.detect_script = payload.get("detect_script")
            item.install_timeout_seconds = payload.get("install_timeout_seconds")
            item.active = bool(payload.get("active", True))
            item.deprecated = bool(payload.get("deprecated", False))

        versions_payload = payload.get("versions") or []
        versions_by_id = {v.get("version_id"): v for v in versions_payload}
        for version_payload in versions_payload:
            version_id = _parse_uuid(version_payload.get("version_id"), label="software version id")
            if not version_id:
                raise ValueError("software version id missing")
            version = db.get(SoftwareLibraryVersion, version_id)
            if version is not None and version.software_item_id != item.id:
                logger.warning("skipping software version id=%s due to mismatched item", version_id)
                continue
            if version is None:
                version = SoftwareLibraryVersion(
                    id=version_id,
                    software_item_id=item.id,
                    created_at=_parse_datetime(version_payload.get("created_at")),
                    created_by="feed",
                    status=SoftwareVersionStatus(version_payload.get("status") or "published"),
                    schema_version=int(version_payload.get("schema_version") or 1),
                    definition_json=version_payload.get("definition_json") or {},
                    definition_sha256=version_payload.get("sha256") or "",
                    message=version_payload.get("message"),
                    feed_channel=_parse_feed_channel(
                        version_payload.get("feed_channel") or "stable"
                    ),
                )
                db.add(version)
                counts.software_versions_added += 1

        latest_id = payload.get("latest_published_version_id")
        if latest_id:
            latest_uuid = _parse_uuid(latest_id, label="latest software version id")
            item.latest_published_version_id = latest_uuid
            latest_payload = versions_by_id.get(latest_id)
            if latest_payload:
                item.latest_published_version_id = latest_uuid
        item.updated_at = utcnow()
    return counts


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except Exception as exc:
            raise ValueError("invalid datetime") from exc
    raise ValueError("invalid datetime")


def _parse_uuid(value: Any, *, label: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, str):
        try:
            return uuid.UUID(value)
        except Exception as exc:
            raise ValueError(f"invalid {label}") from exc
    raise ValueError(f"invalid {label}")


def _parse_optional_uuid(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    return _parse_uuid(value, label="uuid")


def sync_feed_once(
    db: Session,
    *,
    force: bool = False,
    base_url: str | None = None,
    channel: str | None = None,
    public_key: str | None = None,
    http_client: httpx.Client | None = None,
) -> FeedSyncOutcome:
    base_url = base_url or settings.feed_base_url
    channel = channel or settings.feed_channel
    public_key = public_key or settings.feed_public_key
    if not public_key:
        raise ValueError("FEED_PUBLIC_KEY is required for feed sync")

    state = _ensure_state(db)
    if state.frozen or settings.feed_freeze:
        state.last_checked_at = utcnow()
        state.last_error = None
        db.add(state)
        db.commit()
        logger.info("feed sync skipped (frozen)")
        record_feed_sync(outcome="skipped")
        return FeedSyncOutcome(
            applied=False, feed_revision=state.last_applied_revision, counts=FeedSyncCounts()
        )

    client = http_client or httpx.Client()
    close_client = http_client is None
    counts = FeedSyncCounts()
    feed_revision: str | None = None
    try:
        meta = _fetch_latest_meta(client, base_url, channel)
        if meta:
            feed_revision = meta.get("feed_revision")
            if feed_revision and feed_revision == state.last_applied_revision and not force:
                state.last_checked_at = utcnow()
                state.last_error = None
                state.channel = channel
                db.add(state)
                db.commit()
                logger.info("feed sync no-op (revision already applied)")
                record_feed_sync(outcome="noop")
                return FeedSyncOutcome(
                    applied=False, feed_revision=feed_revision, counts=FeedSyncCounts()
                )

        bundle = _fetch_latest_bundle(client, base_url, channel)
        if meta and meta.get("sha256"):
            bundle_sha = _sha256_json(bundle)
            if bundle_sha != meta.get("sha256"):
                raise ValueError("bundle checksum mismatch")

        if str(bundle.get("schema_version")) != "1":
            raise ValueError("unsupported bundle schema")
        if bundle.get("channel") != channel:
            raise ValueError("bundle channel mismatch")
        feed_revision = str(bundle.get("feed_revision") or "")
        if not feed_revision:
            raise ValueError("feed revision missing")

        verify_bundle(bundle, load_ed25519_public_key(public_key))

        if feed_revision == state.last_applied_revision and not force:
            state.last_checked_at = utcnow()
            state.last_error = None
            db.add(state)
            db.commit()
            logger.info("feed sync no-op (revision already applied)")
            record_feed_sync(outcome="noop")
            return FeedSyncOutcome(
                applied=False, feed_revision=feed_revision, counts=FeedSyncCounts()
            )

        scripts_payload = bundle.get("global_scripts") or []
        software_payload = bundle.get("global_software") or []

        counts = _apply_scripts(db, scripts_payload)
        software_counts = _apply_software(db, software_payload)
        counts.software_added = software_counts.software_added
        counts.software_versions_added = software_counts.software_versions_added

        state.last_checked_at = utcnow()
        state.last_applied_revision = feed_revision
        state.last_applied_at = utcnow()
        state.last_error = None
        state.channel = channel
        db.add(state)
        db.commit()

        logger.info(
            "feed sync applied revision=%s scripts_added=%s script_versions_added=%s software_added=%s software_versions_added=%s",
            feed_revision,
            counts.scripts_added,
            counts.script_versions_added,
            counts.software_added,
            counts.software_versions_added,
        )
        record_feed_sync(outcome="success")
        return FeedSyncOutcome(applied=True, feed_revision=feed_revision, counts=counts)
    except Exception as exc:
        db.rollback()
        state.last_checked_at = utcnow()
        state.last_error = str(exc)
        state.channel = channel
        db.add(state)
        db.commit()
        logger.exception("feed sync failed")
        record_feed_sync(outcome="error")
        raise
    finally:
        if close_client:
            client.close()
