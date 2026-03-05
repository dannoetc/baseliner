# GLOBAL Feed (Control Plane Phase 1)

Baseliner uses a signed **GLOBAL feed** to distribute shared script/software library items to every
tenant instance (e.g., `<slug>.baseliner.online`). Tenants **pull** from the feed and apply updates
locally as GLOBAL scope items and versions (read-only).

## Domains

- Feed publisher: `https://feed.baseliner.online/feed/v1`

## Bundle schema (v1)

Each bundle is JSON with `schema_version = 1`:

```json
{
  "schema_version": 1,
  "feed_revision": "2025-02-10T18:00:00Z",
  "published_at": "2025-02-10T18:00:00Z",
  "channel": "stable",
  "global_scripts": [
    {
      "id": "uuid",
      "name": "Example Script",
      "support_tier": "supported",
      "language": "powershell",
      "latest_published_version_id": "uuid",
      "body": "...",
      "sha256": "hex",
      "versions": [
        {
          "version_id": "uuid",
          "created_at": "2025-02-10T18:00:00Z",
          "status": "published",
          "sha256": "hex",
          "content": "...",
          "feed_channel": "stable"
        }
      ]
    }
  ],
  "global_software": [
    {
      "id": "uuid",
      "name": "Example Software",
      "support_tier": "supported",
      "source_type": "winget",
      "latest_published_version_id": "uuid",
      "versions": [
        {
          "version_id": "uuid",
          "created_at": "2025-02-10T18:00:00Z",
          "status": "published",
          "schema_version": 1,
          "sha256": "hex",
          "definition_json": {},
          "feed_channel": "stable"
        }
      ]
    }
  ],
  "signature": {
    "alg": "ed25519",
    "sig": "base64..."
  }
}
```

The signature is computed over canonical JSON bytes **excluding** the `signature` field:

- Stable key ordering
- No insignificant whitespace
- UTF-8 encoding

## Signing & verification

- **Publisher** holds the Ed25519 private key and signs the bundle.
- **Tenants** hold the Ed25519 public key in `FEED_PUBLIC_KEY`.
- Tenants reject unsigned/invalid bundles.

Public keys may be provided as:

- PEM (e.g., `-----BEGIN PUBLIC KEY-----...`) **or**
- Base64-encoded raw Ed25519 public key bytes.

## Tenant configuration

Configure on each tenant instance:

```bash
FEED_BASE_URL=https://feed.baseliner.online/feed/v1
FEED_CHANNEL=stable
FEED_PUBLIC_KEY=base64-or-pem
FEED_SYNC_INTERVAL_SECONDS=3600
FEED_FREEZE=false
```

## Publisher configuration

Bundles are served from a local directory on the feed service host:

```bash
FEED_DATA_DIR=/var/baseliner/feed_data
```

Directory layout:

```
feed_data/
  stable/
    <feed_revision>.json
    latest.json
  beta/
    <feed_revision>.json
    latest.json
```

## Build + publish a new revision

1. Ensure the curation DB has GLOBAL items + published versions (optionally mark versions as beta).
2. Build a signed bundle:

```bash
python -m baseliner_server.feed.build_bundle \
  --database-url "$DATABASE_URL" \
  --output-dir /var/baseliner/feed_data \
  --channel stable \
  --private-key-path /secrets/feed_ed25519_private.pem
```

3. Deploy `/var/baseliner/feed_data` with the feed publisher service.

## Feed publisher service (read-only)

Run the publisher:

```bash
uvicorn baseliner_server.feed.publisher:app --host 0.0.0.0 --port 8001
```

Endpoints:

- `GET /feed/v1/{channel}/latest.json`
- `GET /feed/v1/{channel}/{feed_revision}.json`
- `GET /feed/v1/{channel}/latest.meta`

## Tenant sync worker

Run the sync worker process:

```bash
python -m baseliner_server.feed.sync_worker
```

Manual admin endpoints:

- `GET /api/v1/admin/feed/status`
- `POST /api/v1/admin/feed/sync-now`
- `POST /api/v1/admin/feed/freeze`

## Troubleshooting

- **Signature failure**: verify `FEED_PUBLIC_KEY` matches the publisher private key and the bundle
  was not modified after signing.
- **Import conflicts**: if a LOCAL item shares an ID with a GLOBAL item, the feed sync skips it and
  logs a warning (LOCAL content is never overwritten).
- **Freeze mode**: set `FEED_FREEZE=true` or call `/admin/feed/freeze` to pause syncs while
  investigating issues.
