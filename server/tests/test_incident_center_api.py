from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    Device,
    DeviceStatus,
    IncidentRecord,
    MembershipRole,
    RemediationPlaybook,
    RemediationPlaybookRun,
    Run,
    RunItem,
    RunStatus,
    StepStatus,
    TenantMembership,
    User,
)
from baseliner_server.services.incident_center import sync_queue_item_for_playbook_run
from sqlalchemy import func, select


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mk_device(db, key: str, seen_minutes_ago: int) -> Device:
    now = utcnow()
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=key,
        hostname=f"ic-{key}",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.1.0",
        tags={},
        enrolled_at=now - timedelta(days=1),
        last_seen_at=now - timedelta(minutes=seen_minutes_ago),
        auth_token_hash=f"hash-{key}",
        status=DeviceStatus.active,
    )
    db.add(row)
    db.flush()
    return row


def _mk_failed_run(
    db,
    *,
    device_id,
    minutes_ago: int,
    resource_type: str = "script.powershell",
    resource_id: str = "repair-network",
) -> Run:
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
    db.flush()
    db.add(
        RunItem(
            tenant_id=DEFAULT_TENANT_ID,
            run_id=row.id,
            resource_type=resource_type,
            resource_id=resource_id,
            ordinal=1,
            changed=False,
            reboot_required=False,
            status_detect=StepStatus.ok,
            status_remediate=StepStatus.fail,
            status_validate=StepStatus.not_run,
            error={"type": "remediation_failed"},
            evidence={},
            controls_json=[],
        )
    )
    return row


def _mk_member(db, *, email: str, display_name: str = "Ops Member") -> User:
    user = User(id=uuid.uuid4(), email=email, display_name=display_name)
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


def test_incident_center_list_detail_actions_and_queue(client, db, admin_headers):
    device = _mk_device(db, "C1", seen_minutes_ago=120)
    _mk_failed_run(db, device_id=device.id, minutes_ago=10)
    _mk_failed_run(db, device_id=device.id, minutes_ago=20)
    _mk_failed_run(db, device_id=device.id, minutes_ago=30)
    playbook = RemediationPlaybook(
        tenant_id=DEFAULT_TENANT_ID,
        resource_type="script.powershell",
        resource_id="repair-network",
        fix_script_id=None,
        fix_params_json={"mode": "quick"},
        enabled=True,
        created_by="test",
    )
    db.add(playbook)
    db.commit()

    listed = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&limit=50", headers=admin_headers
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] >= 1
    incident_id = body["items"][0]["incident_id"]
    assert body["items"][0]["confidence_score"] >= 35

    detail = client.get(
        f"/api/v1/admin/incident-center/incidents/{incident_id}", headers=admin_headers
    )
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["incident"]["incident_id"] == incident_id
    assert isinstance(detail_body["evidence_packs"], list)
    assert isinstance(detail_body["recommendations"], list)
    assert isinstance(detail_body["action_history"], list)

    timeline = client.get(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/timeline", headers=admin_headers
    )
    assert timeline.status_code == 200, timeline.text
    assert "items" in timeline.json()

    member = _mk_member(db, email="ops@baseliner.local")
    db.commit()

    assigned = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={
            "action_type": "assign",
            "assignee_user_id": str(member.id),
            "note": "Taking this",
        },
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["incident"]["workflow"]["assignee_user_id"] == str(member.id)
    assert assigned.json()["incident"]["workflow"]["assignee"] == "Ops Member"
    assert assigned.json()["incident"]["workflow"]["assignee_email"] == "ops@baseliner.local"
    assert assigned.json()["incident"]["workflow"]["status"] == "acknowledged"

    noted = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={"action_type": "add_note", "note": "Tracking manually"},
    )
    assert noted.status_code == 200, noted.text
    assert noted.json()["incident"]["workflow"]["status"] == "acknowledged"

    queued = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={
            "action_type": "execute_remediation",
            "remediation_id": str(playbook.id),
            "note": "Manual incident response",
        },
    )
    assert queued.status_code == 200, queued.text
    queued_body = queued.json()
    assert queued_body["queued_playbook_run_id"]

    queue = client.get("/api/v1/admin/incident-center/action-queue?limit=50", headers=admin_headers)
    assert queue.status_code == 200, queue.text
    queue_items = queue.json()["items"]
    queue_item = next(
        (
            item
            for item in queue_items
            if item.get("playbook_run_id") == queued_body["queued_playbook_run_id"]
        ),
        None,
    )
    assert queue_item is not None
    assert queue_item["target_label"] == "ic-C1"
    assert queue_item["requested_by"]

    approved = client.post(
        f"/api/v1/admin/incident-center/action-queue/{queue_item['item_id']}/approve",
        headers=admin_headers,
        json={"note": "Operator approved"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["item"]["status"] == "approved"

    resolved = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={"action_type": "resolve", "note": "Closed out"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["incident"]["workflow"]["status"] == "resolved"

    active = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&status=active&limit=50",
        headers=admin_headers,
    )
    assert active.status_code == 200, active.text
    active_ids = {item["incident_id"] for item in active.json()["items"]}
    assert incident_id not in active_ids

    resolved_list = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&status=resolved&limit=50",
        headers=admin_headers,
    )
    assert resolved_list.status_code == 200, resolved_list.text
    resolved_ids = {item["incident_id"] for item in resolved_list.json()["items"]}
    assert incident_id in resolved_ids


def test_incident_center_does_not_recommend_unrelated_recent_playbooks(client, db, admin_headers):
    device = _mk_device(db, "WEBEX-1", seen_minutes_ago=30)
    _mk_failed_run(
        db,
        device_id=device.id,
        minutes_ago=10,
        resource_type="winget.package",
        resource_id="Cisco.Webex",
    )
    unrelated = RemediationPlaybook(
        tenant_id=DEFAULT_TENANT_ID,
        resource_type="winget.package",
        resource_id="Mozilla.Firefox",
        fix_script_id=None,
        fix_params_json={"mode": "stable"},
        enabled=True,
        created_by="test",
    )
    db.add(unrelated)
    db.commit()

    listed = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&limit=50", headers=admin_headers
    )
    assert listed.status_code == 200, listed.text
    incident_id = listed.json()["items"][0]["incident_id"]

    detail = client.get(
        f"/api/v1/admin/incident-center/incidents/{incident_id}", headers=admin_headers
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["recommendations"] == []


def test_approved_queue_item_completes_after_playbook_success(client, db, admin_headers):
    device = _mk_device(db, "COMPLETE-1", seen_minutes_ago=30)
    _mk_failed_run(
        db,
        device_id=device.id,
        minutes_ago=10,
        resource_type="winget.package",
        resource_id="Vendor.App",
    )
    playbook = RemediationPlaybook(
        tenant_id=DEFAULT_TENANT_ID,
        resource_type="winget.package",
        resource_id="Vendor.App",
        enabled=True,
        created_by="test",
    )
    db.add(playbook)
    db.commit()

    listed = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&limit=50", headers=admin_headers
    )
    assert listed.status_code == 200, listed.text
    incident_id = listed.json()["items"][0]["incident_id"]

    queued = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={
            "action_type": "execute_remediation",
            "remediation_id": str(playbook.id),
            "note": "Manual incident response",
        },
    )
    assert queued.status_code == 200, queued.text
    playbook_run_id = queued.json()["queued_playbook_run_id"]

    queue = client.get("/api/v1/admin/incident-center/action-queue?limit=50", headers=admin_headers)
    assert queue.status_code == 200, queue.text
    queue_item = next(
        item for item in queue.json()["items"] if item.get("playbook_run_id") == playbook_run_id
    )

    approved = client.post(
        f"/api/v1/admin/incident-center/action-queue/{queue_item['item_id']}/approve",
        headers=admin_headers,
        json={"note": "Operator approved"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["item"]["status"] == "approved"

    playbook_run = db.get(RemediationPlaybookRun, playbook_run_id)
    assert playbook_run is not None
    playbook_run.status = "succeeded"
    playbook_run.human_action_required = False
    db.add(playbook_run)
    db.commit()

    sync_queue_item_for_playbook_run(db, playbook_run=playbook_run)
    db.commit()

    queue_after = client.get(
        "/api/v1/admin/incident-center/action-queue?limit=50", headers=admin_headers
    )
    assert queue_after.status_code == 200, queue_after.text
    queue_item_after = next(
        item
        for item in queue_after.json()["items"]
        if item.get("playbook_run_id") == playbook_run_id
    )
    assert queue_item_after["status"] == "completed"


def test_incident_center_assignment_requires_tenant_member(client, db, admin_headers):
    device = _mk_device(db, "C3", seen_minutes_ago=120)
    _mk_failed_run(db, device_id=device.id, minutes_ago=10)
    _mk_failed_run(db, device_id=device.id, minutes_ago=20)
    _mk_failed_run(db, device_id=device.id, minutes_ago=30)
    db.commit()

    listed = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&limit=50", headers=admin_headers
    )
    incident_id = listed.json()["items"][0]["incident_id"]

    rejected = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={
            "action_type": "assign",
            "assignee_user_id": str(uuid.uuid4()),
            "note": "Should fail",
        },
    )
    assert rejected.status_code == 400, rejected.text
    assert "tenant member" in rejected.json()["detail"]


def test_incident_center_get_routes_do_not_materialize_incident_records(client, db, admin_headers):
    device = _mk_device(db, "READ-ONLY", seen_minutes_ago=90)
    _mk_failed_run(db, device_id=device.id, minutes_ago=10)
    _mk_failed_run(db, device_id=device.id, minutes_ago=20)
    _mk_failed_run(db, device_id=device.id, minutes_ago=30)
    db.commit()

    before = db.scalar(
        select(func.count())
        .select_from(IncidentRecord)
        .where(IncidentRecord.tenant_id == DEFAULT_TENANT_ID)
    )
    assert int(before or 0) == 0

    listed = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&limit=50", headers=admin_headers
    )
    assert listed.status_code == 200, listed.text
    incident_id = listed.json()["items"][0]["incident_id"]

    detail = client.get(
        f"/api/v1/admin/incident-center/incidents/{incident_id}", headers=admin_headers
    )
    assert detail.status_code == 200, detail.text

    timeline = client.get(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/timeline", headers=admin_headers
    )
    assert timeline.status_code == 200, timeline.text

    after = db.scalar(
        select(func.count())
        .select_from(IncidentRecord)
        .where(IncidentRecord.tenant_id == DEFAULT_TENANT_ID)
    )
    assert int(after or 0) == 0


def test_remediation_catalog_bindings_and_execute(client, db, admin_headers):
    device = _mk_device(db, "C2", seen_minutes_ago=100)
    run = _mk_failed_run(db, device_id=device.id, minutes_ago=5)
    db.commit()

    create_catalog = client.post(
        "/api/v1/admin/remediation/catalog",
        headers=admin_headers,
        json={
            "resource_type": "script.powershell",
            "resource_id": "repair-dns",
            "enabled": True,
            "fix_params_json": {"mode": "safe"},
        },
    )
    assert create_catalog.status_code == 200, create_catalog.text
    remediation_id = create_catalog.json()["remediation_id"]

    listed_catalog = client.get("/api/v1/admin/remediation/catalog", headers=admin_headers)
    assert listed_catalog.status_code == 200, listed_catalog.text
    assert listed_catalog.json()["total"] >= 1

    patched = client.patch(
        f"/api/v1/admin/remediation/catalog/{remediation_id}",
        headers=admin_headers,
        json={"enabled": False},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["enabled"] is False

    clone = client.post(
        f"/api/v1/admin/remediation/catalog/{remediation_id}/clone-template", headers=admin_headers
    )
    assert clone.status_code == 200, clone.text
    assert clone.json()["remediation_id"] != remediation_id

    bindings = client.get("/api/v1/admin/remediation/bindings", headers=admin_headers)
    assert bindings.status_code == 200, bindings.text
    binding_id = bindings.json()["items"][0]["binding_id"]

    updated_binding = client.put(
        f"/api/v1/admin/remediation/bindings/{binding_id}",
        headers=admin_headers,
        json={"enabled": True, "priority": 200},
    )
    assert updated_binding.status_code == 200, updated_binding.text
    assert updated_binding.json()["enabled"] is True

    execute = client.post(
        "/api/v1/admin/remediation/execute",
        headers=admin_headers,
        json={
            "remediation_id": remediation_id,
            "device_id": str(device.id),
            "resource_type": "script.powershell",
            "resource_id": "repair-dns",
            "note": "Operator launch",
        },
    )
    assert execute.status_code == 200, execute.text
    assert execute.json()["playbook_run_id"]

    # Ensure incident-driven execution path can also resolve incident IDs.
    incidents = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h", headers=admin_headers
    )
    assert incidents.status_code == 200, incidents.text
    incident_id = incidents.json()["items"][0]["incident_id"]
    execute_from_incident = client.post(
        "/api/v1/admin/remediation/execute",
        headers=admin_headers,
        json={
            "incident_id": incident_id,
            "remediation_id": remediation_id,
        },
    )
    assert execute_from_incident.status_code == 200, execute_from_incident.text
    assert execute_from_incident.json()["status"] == "queued"
    assert run.id is not None


def test_incident_center_filters_support_assignee_silenced_and_sort(client, db, admin_headers):
    device = _mk_device(db, "C3", seen_minutes_ago=140)
    _mk_failed_run(db, device_id=device.id, minutes_ago=8)
    _mk_failed_run(db, device_id=device.id, minutes_ago=18)
    _mk_failed_run(db, device_id=device.id, minutes_ago=28)
    db.commit()

    listed = client.get("/api/v1/admin/incident-center/incidents?window=24h", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    incident_id = listed.json()["items"][0]["incident_id"]
    member = _mk_member(db, email="ops2@baseliner.local", display_name="Ops Two")
    db.commit()

    assigned = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={"action_type": "assign", "assignee_user_id": str(member.id)},
    )
    assert assigned.status_code == 200, assigned.text

    suppressed = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={
            "action_type": "suppress",
            "suppress_until": (utcnow() + timedelta(hours=4)).isoformat(),
        },
    )
    assert suppressed.status_code == 200, suppressed.text

    by_assignee = client.get(
        f"/api/v1/admin/incident-center/incidents?window=24h&assignee={member.id}&sort=event_desc",
        headers=admin_headers,
    )
    assert by_assignee.status_code == 200, by_assignee.text
    assert incident_id in {item["incident_id"] for item in by_assignee.json()["items"]}

    silenced = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&silenced=yes",
        headers=admin_headers,
    )
    assert silenced.status_code == 200, silenced.text
    assert incident_id in {item["incident_id"] for item in silenced.json()["items"]}


def test_incident_center_reopens_resolved_incident_when_new_evidence_arrives(
    client, db, admin_headers
):
    device = _mk_device(db, "C4", seen_minutes_ago=40)
    _mk_failed_run(db, device_id=device.id, minutes_ago=30)
    _mk_failed_run(db, device_id=device.id, minutes_ago=20)
    _mk_failed_run(db, device_id=device.id, minutes_ago=10)
    db.commit()

    listed = client.get("/api/v1/admin/incident-center/incidents?window=24h", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    incident = listed.json()["items"][0]
    incident_id = incident["incident_id"]
    assert incident["workflow"]["status"] == "open"

    resolved = client.post(
        f"/api/v1/admin/incident-center/incidents/{incident_id}/actions",
        headers=admin_headers,
        json={"action_type": "resolve", "note": "Temporarily closed"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["incident"]["workflow"]["status"] == "resolved"

    active_before = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&status=active&limit=50",
        headers=admin_headers,
    )
    assert active_before.status_code == 200, active_before.text
    assert incident_id not in {item["incident_id"] for item in active_before.json()["items"]}

    _mk_failed_run(db, device_id=device.id, minutes_ago=0)
    db.commit()

    active_after = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&status=active&limit=50",
        headers=admin_headers,
    )
    assert active_after.status_code == 200, active_after.text
    active_item = next(
        (item for item in active_after.json()["items"] if item["incident_id"] == incident_id),
        None,
    )
    assert active_item is not None
    assert active_item["workflow"]["status"] == "open"
    assert active_item["evidence"]["failed_runs_24h"] >= 4

    detail_after = client.get(
        f"/api/v1/admin/incident-center/incidents/{incident_id}", headers=admin_headers
    )
    assert detail_after.status_code == 200, detail_after.text
    assert detail_after.json()["incident"]["workflow"]["status"] == "open"

    resolved_after = client.get(
        "/api/v1/admin/incident-center/incidents?window=24h&status=resolved&limit=50",
        headers=admin_headers,
    )
    assert resolved_after.status_code == 200, resolved_after.text
    assert incident_id not in {item["incident_id"] for item in resolved_after.json()["items"]}
