from __future__ import annotations

from datetime import datetime, timedelta, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, DeviceStatus, Run, RunStatus


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mk_device(db, key: str, seen_hours_ago: int) -> Device:
    now = utcnow()
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=key,
        hostname=f"pulse-{key}",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.1.0",
        tags={},
        enrolled_at=now - timedelta(days=3),
        last_seen_at=now - timedelta(hours=seen_hours_ago),
        auth_token_hash="hash",
        status=DeviceStatus.active,
    )
    db.add(row)
    db.flush()
    return row


def _mk_run(db, device_id, hours_ago: int, status: RunStatus):
    now = utcnow()
    started = now - timedelta(hours=hours_ago)
    db.add(
        Run(
            tenant_id=DEFAULT_TENANT_ID,
            device_id=device_id,
            started_at=started,
            ended_at=started + timedelta(minutes=2),
            status=status,
            effective_policy_hash="hash",
            policy_snapshot={},
            summary={},
        )
    )


def test_dashboard_pulse_windows(client, db, admin_headers):
    d1 = _mk_device(db, "A", seen_hours_ago=1)
    d2 = _mk_device(db, "B", seen_hours_ago=30)

    _mk_run(db, d1.id, hours_ago=2, status=RunStatus.succeeded)
    _mk_run(db, d1.id, hours_ago=4, status=RunStatus.failed)
    _mk_run(db, d2.id, hours_ago=40, status=RunStatus.failed)
    db.commit()

    resp_24 = client.get("/api/v1/admin/dashboard/pulse?window=24h", headers=admin_headers)
    assert resp_24.status_code == 200, resp_24.text
    data_24 = resp_24.json()
    assert data_24["window"] == "24h"
    assert len(data_24["bands"]) == 4
    assert len(data_24["points"]) > 0

    keys_24 = {band["key"] for band in data_24["bands"]}
    assert "run_success_rate" in keys_24
    assert "failure_burst" in keys_24
    assert "device_freshness" in keys_24
    assert "unhealthy_load" in keys_24

    resp_7d = client.get("/api/v1/admin/dashboard/pulse?window=7d", headers=admin_headers)
    assert resp_7d.status_code == 200, resp_7d.text
    data_7d = resp_7d.json()
    assert data_7d["window"] == "7d"
    assert len(data_7d["bands"]) == 4
