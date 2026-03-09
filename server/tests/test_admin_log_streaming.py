from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, LogEvent, LogLevel, Run, RunKind, RunStatus
from baseliner_server.services.log_streams import LogTailStreamRegistry


def _seed_log_event(db):
    now = datetime.now(timezone.utc)
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key="LOG-STREAM-1",
        hostname="log-stream-host",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.14.0",
        tags={},
        enrolled_at=now,
        last_seen_at=now,
        auth_token_hash="hash",
    )
    db.add(device)
    db.flush()

    run = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        started_at=now,
        kind=RunKind.apply,
        status=RunStatus.running,
        summary={},
        policy_snapshot={},
        correlation_id="corr-log-stream",
    )
    db.add(run)
    db.flush()

    log_event = LogEvent(
        tenant_id=DEFAULT_TENANT_ID,
        run_id=run.id,
        ts=now,
        level=LogLevel.error,
        message="streamed failure",
        data={"step": "detect"},
    )
    db.add(log_event)
    db.commit()
    return run, log_event


def test_tail_logs_streams_matching_events(client, db, admin_headers, monkeypatch):
    run, log_event = _seed_log_event(db)
    monkeypatch.setattr(settings, "admin_log_stream_max_session_seconds", 1)

    with client.stream(
        "GET",
        "/api/v1/admin/logs/tail",
        params={
            "run_id": str(run.id),
            "start_ts": (log_event.ts - timedelta(seconds=1)).isoformat(),
            "interval_ms": 250,
        },
        headers=admin_headers,
    ) as resp:
        assert resp.status_code == 200
        assert resp.headers["x-baseliner-budget-class"] == "live-log-stream"
        payload = None
        for line in resp.iter_lines():
            if not line or not line.startswith("data: "):
                continue
            payload = json.loads(line[6:])
            break

    assert payload is not None
    assert payload["id"] == str(log_event.id)
    assert payload["message"] == "streamed failure"
    assert payload["correlation_id"] == "corr-log-stream"


def test_tail_logs_rejects_when_tenant_limit_is_exhausted(client, admin_headers):
    client.app.state.log_tail_stream_registry = LogTailStreamRegistry(
        max_global=2, max_per_tenant=1
    )
    lease = asyncio.run(client.app.state.log_tail_stream_registry.acquire(str(DEFAULT_TENANT_ID)))
    try:
        resp = client.get(
            "/api/v1/admin/logs/tail",
            params={"interval_ms": 250},
            headers=admin_headers,
        )
    finally:
        asyncio.run(client.app.state.log_tail_stream_registry.release(lease))

    assert resp.status_code == 429
    assert (
        resp.json()["detail"]
        == "Tenant live log stream limit reached. Close another stream and retry."
    )
