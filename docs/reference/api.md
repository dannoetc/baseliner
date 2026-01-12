# API reference

Placeholder for API docs.

## TODO

- Summarize authentication:
  - Admin: `X-Admin-Key`
  - Device: `Authorization: Bearer <token>`
- Document the most important routes:
  - enrollment
  - device policy fetch
  - report ingestion
  - admin devices/policies/assignments/runs
    - POST /api/v1/admin/assign-policy
    - GET /api/v1/admin/devices/{device_id}/assignments
    - DELETE /api/v1/admin/devices/{device_id}/assignments
    - DELETE /api/v1/admin/devices/{device_id}/assignments/{policy_id}
  - audit log


## Enroll tokens (admin)

- `POST /api/v1/admin/enroll-tokens` → mint an enroll token (returns the raw token once)
- `GET /api/v1/admin/enroll-tokens` → list tokens (metadata only)
- `POST /api/v1/admin/enroll-tokens/{token_id}/revoke` → revoke/expire a token immediately
- `POST /api/v1/admin/enroll-tokens/{token_id}/rotate-secret` → rotate bulk token secret (returns it once)

Enroll tokens are **single-use** by default (`kind="single"`). Bulk tokens (`kind="bulk"`) must set
`max_uses >= 1`, increment `uses_count` on each successful enrollment, and are considered **used**
once `used_at` is set or (for bulk) when `uses_count >= max_uses`. Tokens may also constrain
enrollment via `allowed_prefix`, `allowed_tags`, or `device_group_id`.

Bulk tokens return a `bulk_secret` **only at creation/rotation**. Operators must store it securely
and derive per-device enroll tokens using:

```
<token_id>.<HMAC_SHA256(bulk_secret, device_key)>
```

Server-side encryption at rest requires `BASELINER_BULK_SECRET_KEY` (a Fernet key).

Minimal bulk token request:

```json
{
  "kind": "bulk",
  "max_uses": 3
}
```

## Enrollment (device bootstrap)

- `POST /api/v1/enroll` → exchange enroll token + device metadata for a device token



## Device auth tokens (admin)

Baseliner stores **device auth token history** (hashes only) so operators can audit token rotation events
and see when a token was last used.

* `GET /api/v1/admin/devices/{device_id}/tokens`
  * Returns token history **without** exposing raw tokens (only a short hash prefix + timestamps).
  * `last_used_at` updates on successful `POST /api/v1/device/reports` requests.
