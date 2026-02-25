# Webhooks (Outbound Signals)

Baseliner can deliver outbound events to your MSP workflow tools by posting signed JSON payloads to configured webhook endpoints.

## Configuration

Endpoints are per-tenant (single-tenant by default) and managed via admin APIs.

### Create an endpoint

```bash
curl -X POST "${BASE_URL}/api/v1/admin/webhooks" \
  -H "X-Admin-Key: ${ADMIN_KEY}" \
  -H "Content-Type: application/json" \
  -d '             
  {
    "name": "PSA ticketing",
    "url": "https://hooks.example.com/baseliner",
    "is_enabled": true,
    "event_types": ["run.failed", "drift.detected", "device.offline"],
    "headers": {
      "X-PSA-Integration": "baseliner"
    }
  }'
```

The response includes a `secret` **only once** at creation. Store it securely.

### List endpoints

```bash
curl -X GET "${BASE_URL}/api/v1/admin/webhooks" \
  -H "X-Admin-Key: ${ADMIN_KEY}"
```

### Update or disable

```bash
curl -X PATCH "${BASE_URL}/api/v1/admin/webhooks/${WEBHOOK_ID}" \
  -H "X-Admin-Key: ${ADMIN_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"is_enabled": false}'
```

### Delete

```bash
curl -X DELETE "${BASE_URL}/api/v1/admin/webhooks/${WEBHOOK_ID}" \
  -H "X-Admin-Key: ${ADMIN_KEY}"
```

### Delivery log

```bash
curl -X GET "${BASE_URL}/api/v1/admin/webhooks/${WEBHOOK_ID}/deliveries?limit=50&offset=0" \
  -H "X-Admin-Key: ${ADMIN_KEY}"
```

## Event Types

Minimum supported events:

- `device.offline`
- `run.failed`
- `run.succeeded`
- `drift.detected`
- `remediation.failed`
- `remediation.playbook`
- `policy.changed` (reserved)

If `event_types` is empty, the endpoint receives all events.

## Payload Schema

Each event is a versioned JSON payload with a stable schema:

```json
{
  "schema_version": 1,
  "event_id": "<uuid>",
  "event_type": "run.failed",
  "occurred_at": "2026-02-10T12:00:00Z",
  "instance_id": "https://baseliner.example.com",
  "environment": "production",
  "device": {
    "id": "<uuid>",
    "device_key": "HOST-ABC",
    "hostname": "host-abc",
    "last_seen_at": "2026-02-10T11:59:40Z",
    "agent_version": "1.4.0"
  },
  "run": {
    "id": "<uuid>",
    "started_at": "2026-02-10T11:58:00Z",
    "ended_at": "2026-02-10T11:59:00Z",
    "status": "failed",
    "kind": "apply",
    "summary": {
      "items_total": 5,
      "items_failed": 1,
      "items_changed": 2
    },
    "correlation_id": "req-123",
    "policy_hash": "<sha256>",
    "policy_id": "<uuid>",
    "policy_name": "Baseline"
  },
  "links": {
    "run": "https://baseliner.example.com/logs?tab=runs&runId=<uuid>",
    "evidence": "https://baseliner.example.com/api/v1/admin/runs/<uuid>/evidence.json"
  }
}
```

### `remediation.playbook` extension

For `event_type=remediation.playbook`, payload adds:

- `playbook.id`, `playbook.status`, `playbook.terminal_reason`
- `playbook.human_action_required`, `playbook.human_action_hint`
- `playbook.resource_type`, `playbook.resource_id`
- `playbook.steps[]` timeline:
  - `step_ordinal`, `step_type`, `status`
  - `command_id` and `run_id` when available
  - `result` and `error`
- `diagnostics` metadata from the diagnostics collection step

This event is intended for ticket creation/escalation workflows when auto-remediation cannot close the issue.

## Signing & Verification

Baseliner signs the payload using HMAC-SHA256. The signature covers `"<timestamp>.<payload>"` where the payload is the JSON body.

Headers:

- `X-Baseliner-Event-Id`
- `X-Baseliner-Event-Type`
- `X-Baseliner-Timestamp` (unix seconds)
- `X-Baseliner-Signature: v1=<hex>`

Verification example (Python):

```python
import hashlib
import hmac

payload = request.data  # raw bytes
secret = "<webhook_secret>"
msg = f"{request.headers['X-Baseliner-Timestamp']}.".encode() + payload
expected = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
assert hmac.compare_digest(expected, request.headers["X-Baseliner-Signature"].split("=")[1])
```

## Retry Semantics

- `2xx` → delivered (`sent`)
- `408`, `429`, `5xx`, or network errors → retried with exponential backoff + jitter
- other `4xx` → `permanent_failed`

Defaults retry at **1m, 5m, 15m, 1h, 4h**, then permanent failure.

## Configuration Settings

Environment variables (defaults shown):

```bash
WEBHOOK_WORKER_ENABLED=true
WEBHOOK_POLL_INTERVAL_SECONDS=10
WEBHOOK_OFFLINE_CHECK_INTERVAL_SECONDS=60
OFFLINE_THRESHOLD_SECONDS=3600
WEBHOOK_MAX_DELIVERIES_PER_MINUTE=120
WEBHOOK_BATCH_SIZE=25
WEBHOOK_REQUEST_TIMEOUT_SECONDS=10
WEBHOOK_MAX_PAYLOAD_BYTES=200000
WEBHOOK_RESPONSE_SNIPPET_BYTES=2000
WEBHOOK_RETRY_SCHEDULE_SECONDS='[60,300,900,3600,14400]'
ALLOW_INSECURE_WEBHOOKS=false
BASELINER_ENVIRONMENT=development
```

Set `ALLOW_INSECURE_WEBHOOKS=true` to allow HTTP endpoints (not recommended).

## Troubleshooting

- Check `/api/v1/admin/webhooks/{id}/deliveries` for `last_error`, `status`, and `last_response_snippet`.
- Ensure the endpoint responds within `WEBHOOK_REQUEST_TIMEOUT_SECONDS`.
- Verify your receiver validates the signature.
