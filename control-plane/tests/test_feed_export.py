from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path

from baseliner_control_plane.db import CPFeedRevision
from baseliner_control_plane.feed_export import (
    FeedExportConfig,
    build_latest_meta,
    build_signed_feed_bundle,
    publish_feed_revision_artifacts,
)
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def _revision() -> CPFeedRevision:
    return CPFeedRevision(
        revision="draft-20260315-210000",
        channel="stable",
        published_at="2026-03-15T21:00:00Z",
        notes="test revision",
        scripts_count=1,
        software_count=1,
        status="draft",
        signature="pending",
        download_url=None,
        scripts_json=[
            {
                "id": "script-1",
                "name": "Cleanup",
                "type": "script",
                "supportTier": "supported",
                "deprecated": False,
                "latestVersion": "1.0.0",
                "latestStatus": "published",
                "versions": [
                    {
                        "id": "script-1:1.0.0",
                        "version": "1.0.0",
                        "createdAt": "2026-03-15T20:00:00Z",
                        "status": "published",
                        "sha256": "abc123",
                        "notes": "initial",
                        "content": "Write-Host 'ok'",
                        "language": "powershell",
                    }
                ],
            }
        ],
        software_json=[
            {
                "id": "software-1",
                "name": "Firefox",
                "type": "software",
                "supportTier": "supported",
                "deprecated": False,
                "latestVersion": "136.0",
                "latestStatus": "published",
                "versions": [
                    {
                        "id": "software-1:136.0",
                        "version": "136.0",
                        "createdAt": "2026-03-15T20:10:00Z",
                        "status": "published",
                        "sha256": "def456",
                        "notes": "validated",
                        "sourceType": "winget",
                        "wingetId": "Mozilla.Firefox",
                        "definitionJson": {"type": "winget"},
                    }
                ],
            }
        ],
    )


def _private_key() -> str:
    private_key = Ed25519PrivateKey.generate()
    raw_key = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return base64.b64encode(raw_key).decode("utf-8")


def test_publish_feed_revision_artifacts_writes_local_export(tmp_path: Path) -> None:
    config = FeedExportConfig(
        public_base_url="https://feed.baseliner.online/feed/v1",
        local_export_dir=str(tmp_path),
        private_key=_private_key(),
    )

    signature, download_url = publish_feed_revision_artifacts(_revision(), config=config)

    channel_dir = tmp_path / "feed" / "v1" / "stable"
    bundle_path = channel_dir / "draft-20260315-210000.json"
    latest_path = channel_dir / "latest.json"
    latest_meta_path = channel_dir / "latest.meta"

    assert signature
    assert download_url == "https://feed.baseliner.online/feed/v1/stable/draft-20260315-210000.json"
    assert bundle_path.exists()
    assert latest_path.exists()
    assert latest_meta_path.exists()
    assert latest_path.read_bytes() == bundle_path.read_bytes()
    assert json.loads(latest_meta_path.read_text(encoding="utf-8"))["sha256"]


def test_build_signed_feed_bundle_and_meta_include_signature_and_checksum() -> None:
    bundle, bundle_bytes = build_signed_feed_bundle(_revision(), _private_key())
    latest_meta, latest_meta_bytes = build_latest_meta(bundle, bundle_bytes)

    assert bundle["signature"]["alg"] == "ed25519"
    assert latest_meta["feed_revision"] == "draft-20260315-210000"
    assert latest_meta["sha256"]
    assert json.loads(latest_meta_bytes.decode("utf-8"))["sha256"] == latest_meta["sha256"]
    script = bundle["global_scripts"][0]
    software = bundle["global_software"][0]
    assert str(uuid.UUID(script["id"])) == script["id"]
    assert (
        str(uuid.UUID(script["latest_published_version_id"]))
        == script["latest_published_version_id"]
    )
    assert (
        str(uuid.UUID(script["versions"][0]["version_id"])) == script["versions"][0]["version_id"]
    )
    assert str(uuid.UUID(software["id"])) == software["id"]
    assert (
        str(uuid.UUID(software["latest_published_version_id"]))
        == software["latest_published_version_id"]
    )
    assert (
        str(uuid.UUID(software["versions"][0]["version_id"]))
        == software["versions"][0]["version_id"]
    )
