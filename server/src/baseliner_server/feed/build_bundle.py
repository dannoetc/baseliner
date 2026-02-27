from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, selectinload

from baseliner_server.core.config import settings
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    FeedChannel,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareLibraryVersion,
    SoftwareVersionStatus,
)
from baseliner_server.feed.signing import (
    canonical_json_bytes,
    load_ed25519_private_key,
    sign_bundle,
)


def _isoformat(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_channel(channel: str) -> FeedChannel:
    try:
        return FeedChannel(channel)
    except Exception as exc:
        raise ValueError("channel must be stable or beta") from exc


def _version_allowed(version_channel: FeedChannel, bundle_channel: FeedChannel) -> bool:
    if bundle_channel == FeedChannel.stable:
        return version_channel == FeedChannel.stable
    return version_channel in {FeedChannel.stable, FeedChannel.beta}


def _script_versions_for_bundle(
    versions: list[ScriptLibraryVersion], channel: FeedChannel
) -> list[ScriptLibraryVersion]:
    filtered = [
        v
        for v in versions
        if v.status == ScriptVersionStatus.published and _version_allowed(v.feed_channel, channel)
    ]
    filtered.sort(key=lambda v: v.created_at)
    return filtered


def _software_versions_for_bundle(
    versions: list[SoftwareLibraryVersion], channel: FeedChannel
) -> list[SoftwareLibraryVersion]:
    filtered = [
        v
        for v in versions
        if v.status == SoftwareVersionStatus.published and _version_allowed(v.feed_channel, channel)
    ]
    filtered.sort(key=lambda v: v.created_at)
    return filtered


def build_bundle(*, db: Session, channel: FeedChannel, feed_revision: str) -> dict[str, Any]:
    published_at = utcnow()

    scripts: list[dict[str, Any]] = []
    script_rows = db.scalars(
        select(ScriptLibraryItem)
        .where(ScriptLibraryItem.scope == ScriptLibraryScope.global_)
        .options(selectinload(ScriptLibraryItem.versions))
    ).all()
    for item in script_rows:
        versions = _script_versions_for_bundle(item.versions, channel)
        if not versions:
            continue
        latest_version = versions[-1]
        scripts.append(
            {
                "id": str(item.id),
                "name": item.name,
                "description": item.description,
                "support_tier": getattr(item.support_tier, "value", item.support_tier),
                "language": item.language,
                "active": bool(item.active),
                "deprecated": bool(item.deprecated),
                "latest_published_version_id": str(latest_version.id),
                "body": latest_version.content,
                "sha256": latest_version.content_sha256,
                "versions": [
                    {
                        "version_id": str(v.id),
                        "created_at": _isoformat(v.created_at),
                        "status": getattr(v.status, "value", v.status),
                        "sha256": v.content_sha256,
                        "content": v.content,
                        "message": v.message,
                        "feed_channel": getattr(v.feed_channel, "value", v.feed_channel),
                    }
                    for v in versions
                ],
            }
        )

    software_items: list[dict[str, Any]] = []
    software_rows = db.scalars(
        select(SoftwareLibraryItem)
        .where(SoftwareLibraryItem.scope == SoftwareLibraryScope.global_)
        .options(selectinload(SoftwareLibraryItem.versions))
    ).all()
    for item in software_rows:
        versions = _software_versions_for_bundle(item.versions, channel)
        if not versions:
            continue
        latest_version = versions[-1]
        software_items.append(
            {
                "id": str(item.id),
                "name": item.name,
                "publisher": item.publisher,
                "description": item.description,
                "category": item.category,
                "support_tier": getattr(item.support_tier, "value", item.support_tier),
                "source_type": getattr(item.source_type, "value", item.source_type),
                "winget_id": item.winget_id,
                "winget_source": item.winget_source,
                "winget_version": item.winget_version,
                "pre_install_script_id": str(item.pre_install_script_id)
                if item.pre_install_script_id
                else None,
                "post_install_script_id": str(item.post_install_script_id)
                if item.post_install_script_id
                else None,
                "ps_script": item.ps_script,
                "ps_uninstall_script": item.ps_uninstall_script,
                "detect_script": item.detect_script,
                "install_timeout_seconds": item.install_timeout_seconds,
                "active": bool(item.active),
                "deprecated": bool(item.deprecated),
                "latest_published_version_id": str(latest_version.id),
                "versions": [
                    {
                        "version_id": str(v.id),
                        "created_at": _isoformat(v.created_at),
                        "status": getattr(v.status, "value", v.status),
                        "schema_version": int(v.schema_version),
                        "sha256": v.definition_sha256,
                        "definition_json": v.definition_json,
                        "message": v.message,
                        "feed_channel": getattr(v.feed_channel, "value", v.feed_channel),
                    }
                    for v in versions
                ],
            }
        )

    return {
        "schema_version": 1,
        "feed_revision": feed_revision,
        "published_at": _isoformat(published_at),
        "channel": getattr(channel, "value", channel),
        "global_scripts": scripts,
        "global_software": software_items,
    }


def _write_bundle_files(
    *, output_dir: Path, channel: FeedChannel, feed_revision: str, bundle: dict[str, Any]
) -> Path:
    channel_dir = output_dir / channel.value
    channel_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = channel_dir / f"{feed_revision}.json"
    bundle_path.write_bytes(canonical_json_bytes(bundle))
    latest_path = channel_dir / "latest.json"
    latest_path.write_bytes(bundle_path.read_bytes())
    latest_meta = {
        "feed_revision": bundle.get("feed_revision"),
        "published_at": bundle.get("published_at"),
        "channel": bundle.get("channel"),
    }
    latest_meta_path = channel_dir / "latest.meta"
    latest_meta_path.write_text(
        json.dumps(latest_meta, separators=(",", ":"), ensure_ascii=False),
        encoding="utf-8",
    )
    return bundle_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a signed GLOBAL feed bundle.")
    parser.add_argument("--database-url", default=settings.database_url)
    parser.add_argument("--output-dir", default=settings.feed_data_dir)
    parser.add_argument("--channel", default=settings.feed_channel)
    parser.add_argument("--feed-revision", default=None)
    parser.add_argument("--private-key", default=None)
    parser.add_argument("--private-key-path", default=None)
    args = parser.parse_args()

    channel = _normalize_channel(args.channel)
    feed_revision = args.feed_revision or utcnow().isoformat().replace("+00:00", "Z")

    private_key_value: str | None = None
    if args.private_key_path:
        private_key_value = Path(args.private_key_path).read_text(encoding="utf-8")
    elif args.private_key:
        private_key_value = args.private_key

    if not private_key_value:
        raise SystemExit("Private key is required via --private-key or --private-key-path")

    private_key = load_ed25519_private_key(private_key_value)

    engine = create_engine(args.database_url, future=True, pool_pre_ping=True)
    with Session(engine, future=True) as db:
        bundle = build_bundle(db=db, channel=channel, feed_revision=feed_revision)

    signature = sign_bundle(bundle, private_key)
    bundle["signature"] = {"alg": "ed25519", "sig": signature}

    output_dir = Path(args.output_dir)
    bundle_path = _write_bundle_files(
        output_dir=output_dir, channel=channel, feed_revision=feed_revision, bundle=bundle
    )
    payload = {
        "bundle_path": str(bundle_path),
        "feed_revision": feed_revision,
        "channel": channel.value,
    }
    sys.stdout.write(json.dumps(payload, indent=2))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
