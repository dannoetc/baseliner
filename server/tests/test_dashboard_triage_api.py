from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    Device,
    DeviceStatus,
    MembershipRole,
    Run,
    RunStatus,
    TenantMembership,
    User,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mk_device(db, key: str, seen_minutes_ago: int) -> Device:
    now = utcnow()
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=key,
        hostname=f"host-{key}",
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


def _mk_member(db, email: str) -> User:
    user = User(id=uuid.uuid4(), email=email, display_name="Ops Member")
    db.add(user)
    db.flush()
    db.add(
        TenantMembership(
            tenant_id=DEFAULT_TENANT_ID,
            user_id=user.id,
            role=MembershipRole.member,
        )
    )
    db.flush()
    return user


def test_dashboard_triage_list_and_workflow_patch(client, db, admin_headers):
    device = _mk_device(db, "TRIAGE-1", seen_minutes_ago=180)
    _mk_failed_run(db, device.id, minutes_ago=10)
    _mk_failed_run(db, device.id, minutes_ago=20)
    _mk_failed_run(db, device.id, minutes_ago=30)
    db.commit()

    listed = client.get("/api/v1/admin/dashboard/triage?window=24h&limit=50", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] >= 1
    first = body["items"][0]
    assert first["incident_id"]
    assert first["severity"] in {"Critical", "Warning", "Info"}

    incident_id = first["incident_id"]

    member = _mk_member(db, "ops@baseliner.local")
    db.commit()

    assigned = client.patch(
        f"/api/v1/admin/dashboard/triage/{incident_id}",
        headers=admin_headers,
        json={
            "action": "assign",
            "assignee_user_id": str(member.id),
            "note": "Taking ownership",
        },
    )
    assert assigned.status_code == 200, assigned.text

    snoozed_until = (utcnow() + timedelta(hours=2)).isoformat()
    snoozed = client.patch(
        f"/api/v1/admin/dashboard/triage/{incident_id}",
        headers=admin_headers,
        json={"action": "snooze", "snoozed_until": snoozed_until},
    )
    assert snoozed.status_code == 200, snoozed.text

    resolved = client.patch(
        f"/api/v1/admin/dashboard/triage/{incident_id}",
        headers=admin_headers,
        json={"action": "resolve"},
    )
    assert resolved.status_code == 200, resolved.text

    relisted = client.get(
        "/api/v1/admin/dashboard/triage?window=24h&limit=50", headers=admin_headers
    )
    assert relisted.status_code == 200, relisted.text
    updated = next((i for i in relisted.json()["items"] if i["incident_id"] == incident_id), None)
    assert updated is not None
    assert updated["workflow"]["assignee"] == "Ops Member"
    assert updated["workflow"]["assignee_user_id"] == str(member.id)
    assert updated["workflow"]["assignee_email"] == "ops@baseliner.local"


def test_dashboard_triage_bad_requests(client, db, admin_headers):
    device = _mk_device(db, "TRIAGE-2", seen_minutes_ago=200)
    _mk_failed_run(db, device.id, minutes_ago=15)
    db.commit()

    listed = client.get("/api/v1/admin/dashboard/triage?window=24h", headers=admin_headers)
    incident_id = listed.json()["items"][0]["incident_id"]

    missing_assignee = client.patch(
        f"/api/v1/admin/dashboard/triage/{incident_id}",
        headers=admin_headers,
        json={"action": "assign"},
    )
    assert missing_assignee.status_code == 400

    invalid_assignee = client.patch(
        f"/api/v1/admin/dashboard/triage/{incident_id}",
        headers=admin_headers,
        json={"action": "assign", "assignee_user_id": str(uuid.uuid4())},
    )
    assert invalid_assignee.status_code == 400

    missing_snooze_until = client.patch(
        f"/api/v1/admin/dashboard/triage/{incident_id}",
        headers=admin_headers,
        json={"action": "snooze"},
    )
    assert missing_snooze_until.status_code == 400
