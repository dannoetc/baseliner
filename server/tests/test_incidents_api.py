from __future__ import annotations

from datetime import datetime, timedelta, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, DeviceStatus, Run, RunStatus


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mk_device(db, key: str, seen_minutes_ago: int) -> Device:
    now = utcnow()
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=key,
        hostname=f"incident-{key}",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.1.0",
        tags={},
        enrolled_at=now - timedelta(days=1),
        last_seen_at=now - timedelta(minutes=seen_minutes_ago),
        auth_token_hash="hash",
        status=DeviceStatus.active,
    )
    db.add(row)
    db.flush()
    return row


def _mk_failed_run(db, device_id, minutes_ago: int) -> None:
    now = utcnow()
    started = now - timedelta(minutes=minutes_ago)
    row = Run(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device_id,
        started_at=started,
        ended_at=started + timedelta(minutes=1),
        status=RunStatus.failed,
        effective_policy_hash="hash",
        policy_snapshot={},
        summary={},
    )
    db.add(row)


def test_incidents_list_detail_patch_summary(client, db, admin_headers):
    device = _mk_device(db, "API-1", seen_minutes_ago=180)
    _mk_failed_run(db, device.id, minutes_ago=10)
    _mk_failed_run(db, device.id, minutes_ago=20)
    _mk_failed_run(db, device.id, minutes_ago=30)
    db.commit()

    listed = client.get("/api/v1/admin/incidents?window=24h&limit=50", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] >= 1
    first = body["items"][0]
    assert first["incident_id"]
    assert first["severity"] in {"Critical", "Warning", "Info"}
    assert first["workflow"]["status"] in {"open", "acknowledged", "silenced", "resolved"}

    incident_id = first["incident_id"]

    detail = client.get(f"/api/v1/admin/incidents/{incident_id}?window=24h", headers=admin_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["incident_id"] == incident_id

    assigned = client.patch(
        f"/api/v1/admin/incidents/{incident_id}?window=24h",
        headers=admin_headers,
        json={"action": "assign", "assignee": "ops@baseliner.local", "note": "Taking ownership"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["workflow"]["assignee"] == "ops@baseliner.local"

    silenced_until = (utcnow() + timedelta(hours=2)).isoformat()
    silenced = client.patch(
        f"/api/v1/admin/incidents/{incident_id}?window=24h",
        headers=admin_headers,
        json={"action": "silence", "silenced_until": silenced_until},
    )
    assert silenced.status_code == 200, silenced.text
    assert silenced.json()["workflow"]["status"] == "silenced"

    unsilenced = client.patch(
        f"/api/v1/admin/incidents/{incident_id}?window=24h",
        headers=admin_headers,
        json={"action": "unsilence"},
    )
    assert unsilenced.status_code == 200, unsilenced.text
    assert unsilenced.json()["workflow"]["status"] in {"open", "acknowledged"}

    summary = client.get("/api/v1/admin/incidents/summary?window=24h", headers=admin_headers)
    assert summary.status_code == 200, summary.text
    summary_body = summary.json()["summary"]
    assert "total" in summary_body
    assert "critical" in summary_body
    assert "silenced" in summary_body


def test_incidents_bad_requests(client, db, admin_headers):
    device = _mk_device(db, "API-2", seen_minutes_ago=200)
    _mk_failed_run(db, device.id, minutes_ago=15)
    db.commit()

    listed = client.get("/api/v1/admin/incidents?window=24h", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    incident_id = listed.json()["items"][0]["incident_id"]

    missing_assignee = client.patch(
        f"/api/v1/admin/incidents/{incident_id}",
        headers=admin_headers,
        json={"action": "assign"},
    )
    assert missing_assignee.status_code == 400

    missing_silenced_until = client.patch(
        f"/api/v1/admin/incidents/{incident_id}",
        headers=admin_headers,
        json={"action": "silence"},
    )
    assert missing_silenced_until.status_code == 400
