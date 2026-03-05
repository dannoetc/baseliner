# Evidence Exports

Evidence exports provide ticket-ready artifacts for a specific run.

## Endpoints

### JSON (machine-readable)

```bash
curl -X GET "${BASE_URL}/api/v1/admin/runs/${RUN_ID}/evidence.json" \
  -H "X-Admin-Key: ${ADMIN_KEY}"
```

### Text (human-readable)

```bash
curl -X GET "${BASE_URL}/api/v1/admin/runs/${RUN_ID}/evidence.txt" \
  -H "X-Admin-Key: ${ADMIN_KEY}"
```

## JSON Schema (high-level)

```json
{
  "schema_version": 2,
  "generated_at": "2026-02-10T12:00:00Z",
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
    "status": "failed",
    "kind": "apply",
    "started_at": "2026-02-10T11:58:00Z",
    "ended_at": "2026-02-10T11:59:00Z",
    "correlation_id": "req-123",
    "summary": {
      "items_total": 5,
      "items_failed": 1,
      "items_changed": 2
    }
  },
  "policy": {
    "hash": "<sha256>",
    "id": "<uuid>",
    "name": "Baseline"
  },
  "summary": {
    "items_total": 5,
    "items_failed": 1,
    "items_changed": 2,
    "duration_ms": 240000
  },
  "items": [
    {
      "ordinal": 1,
      "name": "Ensure firewall enabled",
      "status_detect": "ok",
      "status_remediate": "ok",
      "status_validate": "ok",
      "compliant_before": false,
      "compliant_after": true,
      "observed": "Disabled",
      "desired": "Enabled",
      "outcome": {
        "compliant_before": false,
        "compliant_after": true
      },
      "controls": [
        {
          "framework": "NIST-800-53",
          "control_id": "AC-2",
          "title": "Account Management",
          "severity": "high"
        }
      ]
    }
  ],
  "logs": [
    {
      "ts": "2026-02-10T11:58:30Z",
      "level": "info",
      "message": "Firewall enabled"
    }
  ],
  "links": {
    "run": "https://baseliner.example.com/logs?tab=runs&runId=<uuid>",
    "logs": "https://baseliner.example.com/api/v1/admin/logs?run_id=<uuid>",
    "evidence_json": "https://baseliner.example.com/api/v1/admin/runs/<uuid>/evidence.json",
    "evidence_txt": "https://baseliner.example.com/api/v1/admin/runs/<uuid>/evidence.txt"
  }
}
```

## Notes

- Evidence responses are bounded by `EVIDENCE_ITEM_LIMIT` and `EVIDENCE_LOG_LIMIT`.
- Log messages are truncated at `EVIDENCE_LOG_MESSAGE_BYTES` to keep payloads safe.
- The policy hash is included prominently for audit correlation.
