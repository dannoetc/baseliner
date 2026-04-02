from __future__ import annotations

import base64
import uuid

import httpx
import pytest
from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    FeedSyncState,
    ScriptLibraryItem,
    ScriptLibraryScope,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareSourceType,
)
from baseliner_server.feed.signing import sign_bundle, verify_bundle
from baseliner_server.services.feed_sync import sync_feed_once
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def _public_key_b64(private_key: Ed25519PrivateKey) -> str:
    public_key = private_key.public_key()
    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(raw).decode("utf-8")


def test_feed_signature_round_trip() -> None:
    private_key = Ed25519PrivateKey.generate()
    bundle = {
        "schema_version": 1,
        "feed_revision": "rev-1",
        "published_at": "2025-02-10T18:00:00Z",
        "channel": "stable",
        "global_scripts": [],
        "global_software": [],
    }
    signature = sign_bundle(bundle, private_key)
    bundle["signature"] = {"alg": "ed25519", "sig": signature}
    verify_bundle(bundle, private_key.public_key())

    bundle["feed_revision"] = "rev-2"
    with pytest.raises(ValueError):
        verify_bundle(bundle, private_key.public_key())


def test_feed_sync_applies_bundle(db, monkeypatch: pytest.MonkeyPatch) -> None:
    private_key = Ed25519PrivateKey.generate()
    public_key = _public_key_b64(private_key)
    monkeypatch.setattr(settings, "feed_public_key", public_key)

    script_item_id = uuid.uuid4()
    script_version_id = uuid.uuid4()
    software_item_id = uuid.uuid4()
    software_version_id = uuid.uuid4()

    bundle = {
        "schema_version": 1,
        "feed_revision": "rev-1",
        "published_at": "2025-02-10T18:00:00Z",
        "channel": "stable",
        "global_scripts": [
            {
                "id": str(script_item_id),
                "name": "Global Script",
                "support_tier": "supported",
                "language": "powershell",
                "active": True,
                "deprecated": False,
                "latest_published_version_id": str(script_version_id),
                "body": "Write-Host 'hi'",
                "sha256": "abc123",
                "versions": [
                    {
                        "version_id": str(script_version_id),
                        "created_at": "2025-02-10T18:00:00Z",
                        "status": "published",
                        "sha256": "abc123",
                        "content": "Write-Host 'hi'",
                        "feed_channel": "stable",
                    }
                ],
            }
        ],
        "global_software": [
            {
                "id": str(software_item_id),
                "name": "Global Software",
                "support_tier": "supported",
                "source_type": "winget",
                "winget_id": "Git.Git",
                "winget_source": "winget",
                "latest_published_version_id": str(software_version_id),
                "active": True,
                "deprecated": False,
                "versions": [
                    {
                        "version_id": str(software_version_id),
                        "created_at": "2025-02-10T18:00:00Z",
                        "status": "published",
                        "schema_version": 1,
                        "sha256": "def456",
                        "definition_json": {"type": "winget.package"},
                        "feed_channel": "stable",
                    }
                ],
            }
        ],
    }
    bundle["signature"] = {"alg": "ed25519", "sig": sign_bundle(bundle, private_key)}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/latest.meta"):
            return httpx.Response(status_code=404)
        return httpx.Response(status_code=200, json=bundle)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = sync_feed_once(
        db,
        base_url="https://feed.test/feed/v1",
        channel="stable",
        public_key=public_key,
        http_client=client,
    )
    assert outcome.applied is True

    script = db.get(ScriptLibraryItem, script_item_id)
    assert script is not None
    assert script.scope == ScriptLibraryScope.global_
    software = db.get(SoftwareLibraryItem, software_item_id)
    assert software is not None
    assert software.scope == SoftwareLibraryScope.global_

    state = db.get(FeedSyncState, 1)
    assert state is not None
    assert state.last_applied_revision == "rev-1"


def test_feed_status_endpoint(client) -> None:
    resp = client.get("/api/v1/admin/feed/status")
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["channel"] == "stable"


def test_feed_sync_defaults_missing_winget_source_for_existing_item(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    private_key = Ed25519PrivateKey.generate()
    public_key = _public_key_b64(private_key)
    monkeypatch.setattr(settings, "feed_public_key", public_key)

    software_item_id = uuid.uuid4()
    software_version_id = uuid.uuid4()

    db.add(
        SoftwareLibraryItem(
            id=software_item_id,
            scope=SoftwareLibraryScope.global_,
            tenant_id=None,
            name="Mozilla Firefox",
            source_type=SoftwareSourceType.winget,
            winget_id="Mozilla.Firefox",
            winget_source="winget",
            active=True,
            created_by_actor_type="feed",
            created_by_actor_id="feed",
        )
    )
    db.commit()

    bundle = {
        "schema_version": 1,
        "feed_revision": "rev-missing-winget-source",
        "published_at": "2026-04-02T18:00:00Z",
        "channel": "stable",
        "global_scripts": [],
        "global_software": [
            {
                "id": str(software_item_id),
                "name": "Mozilla Firefox",
                "support_tier": "supported",
                "source_type": "winget",
                "winget_id": "Mozilla.Firefox",
                "winget_source": None,
                "latest_published_version_id": str(software_version_id),
                "active": True,
                "deprecated": False,
                "versions": [
                    {
                        "version_id": str(software_version_id),
                        "created_at": "2026-04-02T18:00:00Z",
                        "status": "published",
                        "schema_version": 1,
                        "sha256": "def456",
                        "definition_json": {"type": "winget.package"},
                        "feed_channel": "stable",
                    }
                ],
            }
        ],
    }
    bundle["signature"] = {"alg": "ed25519", "sig": sign_bundle(bundle, private_key)}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/latest.meta"):
            return httpx.Response(status_code=404)
        return httpx.Response(status_code=200, json=bundle)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = sync_feed_once(
        db,
        base_url="https://feed.test/feed/v1",
        channel="stable",
        public_key=public_key,
        http_client=client,
    )

    assert outcome.applied is True
    software = db.get(SoftwareLibraryItem, software_item_id)
    assert software is not None
    assert software.winget_source == "winget"
