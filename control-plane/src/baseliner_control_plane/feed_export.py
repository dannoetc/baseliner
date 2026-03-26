from __future__ import annotations

import base64
import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import google.auth
import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from google.auth import impersonated_credentials
from google.auth.credentials import Credentials
from google.auth.transport.requests import Request as GoogleAuthRequest

from .db import CPFeedRevision
from .models import LibraryItem

_GCS_SCOPE = "https://www.googleapis.com/auth/devstorage.read_write"
_FEED_UUID_NAMESPACE = uuid.UUID("6c87e86a-91c8-4b53-8f25-76fc5340a6ec")


@dataclass(frozen=True)
class FeedExportConfig:
    public_base_url: str
    local_export_dir: str
    private_key: str
    gcs_bucket: str = ""
    gcs_prefix: str = ""
    gcs_project: str = ""
    gcs_impersonate_service_account: str = ""


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _load_ed25519_private_key(value: str) -> Ed25519PrivateKey:
    raw = value.strip()
    if raw.startswith("-----BEGIN"):
        return serialization.load_pem_private_key(raw.encode("utf-8"), password=None)
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(raw))


def _stable_feed_uuid(kind: str, value: str | None) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return str(uuid.uuid5(_FEED_UUID_NAMESPACE, f"{kind}:{raw}"))


def _published_script_item(entry: dict[str, Any], channel: str) -> dict[str, Any] | None:
    item = LibraryItem.model_validate(entry)
    versions = [version for version in item.versions if version.status == "published"]
    if not versions:
        return None
    latest = versions[-1]
    return {
        "id": _stable_feed_uuid("script-item", item.id),
        "name": item.name,
        "description": item.description,
        "support_tier": item.supportTier,
        "language": latest.language,
        "active": not item.deprecated,
        "deprecated": item.deprecated,
        "latest_published_version_id": _stable_feed_uuid("script-version", latest.id),
        "body": latest.content,
        "sha256": latest.sha256,
        "versions": [
            {
                "version_id": _stable_feed_uuid("script-version", version.id),
                "created_at": version.createdAt,
                "status": version.status,
                "sha256": version.sha256,
                "content": version.content,
                "message": version.notes,
                "feed_channel": channel,
            }
            for version in versions
        ],
    }


def _published_software_item(entry: dict[str, Any], channel: str) -> dict[str, Any] | None:
    item = LibraryItem.model_validate(entry)
    versions = [version for version in item.versions if version.status == "published"]
    if not versions:
        return None
    latest = versions[-1]
    return {
        "id": _stable_feed_uuid("software-item", item.id),
        "name": item.name,
        "publisher": None,
        "description": item.description,
        "category": None,
        "support_tier": item.supportTier,
        "source_type": latest.sourceType,
        "winget_id": latest.wingetId,
        "winget_source": latest.wingetSource,
        "winget_version": latest.wingetVersion,
        "pre_install_script_id": _stable_feed_uuid("script-item", latest.preInstallScriptId),
        "post_install_script_id": _stable_feed_uuid("script-item", latest.postInstallScriptId),
        "ps_script": latest.installScript,
        "ps_uninstall_script": latest.uninstallScript,
        "detect_script": latest.detectScript,
        "install_timeout_seconds": latest.installTimeoutSeconds,
        "active": not item.deprecated,
        "deprecated": item.deprecated,
        "latest_published_version_id": _stable_feed_uuid("software-version", latest.id),
        "versions": [
            {
                "version_id": _stable_feed_uuid("software-version", version.id),
                "created_at": version.createdAt,
                "status": version.status,
                "schema_version": 1,
                "sha256": version.sha256,
                "definition_json": version.definitionJson,
                "message": version.notes,
                "feed_channel": channel,
            }
            for version in versions
        ],
    }


def build_signed_feed_bundle(row: CPFeedRevision, private_key: str) -> tuple[dict[str, Any], bytes]:
    bundle = {
        "schema_version": 1,
        "feed_revision": row.revision,
        "published_at": row.published_at,
        "channel": row.channel,
        "global_scripts": [
            item
            for item in (
                _published_script_item(dict(entry), row.channel)
                for entry in (row.scripts_json or [])
            )
            if item is not None
        ],
        "global_software": [
            item
            for item in (
                _published_software_item(dict(entry), row.channel)
                for entry in (row.software_json or [])
            )
            if item is not None
        ],
    }
    signer = _load_ed25519_private_key(private_key)
    signature = base64.b64encode(signer.sign(_canonical_json_bytes(bundle))).decode("utf-8")
    bundle["signature"] = {"alg": "ed25519", "sig": signature}
    return bundle, _canonical_json_bytes(bundle)


def build_latest_meta(bundle: dict[str, Any], bundle_bytes: bytes) -> tuple[dict[str, str], bytes]:
    meta = {
        "feed_revision": str(bundle.get("feed_revision") or ""),
        "published_at": str(bundle.get("published_at") or ""),
        "channel": str(bundle.get("channel") or ""),
        "sha256": hashlib.sha256(bundle_bytes).hexdigest(),
    }
    return meta, _canonical_json_bytes(meta)


def write_local_feed_export(
    *,
    root_dir: str,
    channel: str,
    revision: str,
    bundle_bytes: bytes,
    latest_meta_bytes: bytes,
) -> None:
    channel_dir = Path(root_dir) / "feed" / "v1" / channel
    channel_dir.mkdir(parents=True, exist_ok=True)
    (channel_dir / f"{revision}.json").write_bytes(bundle_bytes)
    (channel_dir / "latest.json").write_bytes(bundle_bytes)
    (channel_dir / "latest.meta").write_bytes(latest_meta_bytes)


def _build_gcs_credentials(config: FeedExportConfig) -> Credentials:
    credentials, _ = google.auth.default(scopes=[_GCS_SCOPE])
    target_principal = config.gcs_impersonate_service_account.strip()
    if target_principal:
        credentials = impersonated_credentials.Credentials(
            source_credentials=credentials,
            target_principal=target_principal,
            target_scopes=[_GCS_SCOPE],
            lifetime=3600,
        )
    credentials.refresh(GoogleAuthRequest())
    return credentials


def _upload_gcs_object(
    *,
    client: httpx.Client,
    credentials: Credentials,
    bucket: str,
    object_name: str,
    body: bytes,
    content_type: str,
    cache_control: str,
    create_only: bool,
) -> None:
    encoded_name = quote(object_name.lstrip("/"), safe="/")
    response = client.put(
        f"https://storage.googleapis.com/{bucket}/{encoded_name}",
        content=body,
        headers={
            "Authorization": f"Bearer {credentials.token}",
            "Content-Type": content_type,
            "Cache-Control": cache_control,
            **({"x-goog-if-generation-match": "0"} if create_only else {}),
        },
        timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"GCS upload failed for {bucket}/{object_name}: "
            f"{response.status_code} {response.text[:200]}"
        )


def upload_gcs_feed_export(
    *,
    config: FeedExportConfig,
    channel: str,
    revision: str,
    bundle_bytes: bytes,
    latest_meta_bytes: bytes,
) -> None:
    bucket = config.gcs_bucket.strip()
    if not bucket:
        return
    credentials = _build_gcs_credentials(config)
    prefix = config.gcs_prefix.strip().strip("/")

    def object_name(relative_path: str) -> str:
        path = relative_path.lstrip("/")
        return f"{prefix}/{path}" if prefix else path

    with httpx.Client() as client:
        _upload_gcs_object(
            client=client,
            credentials=credentials,
            bucket=bucket,
            object_name=object_name(f"feed/v1/{channel}/{revision}.json"),
            body=bundle_bytes,
            content_type="application/json",
            cache_control="public, max-age=31536000, immutable",
            create_only=True,
        )
        _upload_gcs_object(
            client=client,
            credentials=credentials,
            bucket=bucket,
            object_name=object_name(f"feed/v1/{channel}/latest.json"),
            body=bundle_bytes,
            content_type="application/json",
            cache_control="public, max-age=60, must-revalidate",
            create_only=False,
        )
        _upload_gcs_object(
            client=client,
            credentials=credentials,
            bucket=bucket,
            object_name=object_name(f"feed/v1/{channel}/latest.meta"),
            body=latest_meta_bytes,
            content_type="application/json",
            cache_control="public, max-age=60, must-revalidate",
            create_only=False,
        )


def publish_feed_revision_artifacts(
    row: CPFeedRevision, *, config: FeedExportConfig
) -> tuple[str, str]:
    bundle, bundle_bytes = build_signed_feed_bundle(row, config.private_key)
    _, latest_meta_bytes = build_latest_meta(bundle, bundle_bytes)
    if config.local_export_dir.strip():
        write_local_feed_export(
            root_dir=config.local_export_dir.strip(),
            channel=row.channel,
            revision=row.revision,
            bundle_bytes=bundle_bytes,
            latest_meta_bytes=latest_meta_bytes,
        )
    if config.gcs_bucket.strip():
        upload_gcs_feed_export(
            config=config,
            channel=row.channel,
            revision=row.revision,
            bundle_bytes=bundle_bytes,
            latest_meta_bytes=latest_meta_bytes,
        )
    return (
        str(bundle["signature"]["sig"]),
        f"{config.public_base_url.rstrip('/')}/{row.channel}/{row.revision}.json",
    )
