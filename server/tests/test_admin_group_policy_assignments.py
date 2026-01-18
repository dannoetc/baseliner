import uuid
from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import AssignmentMode, PolicyAssignment, Tenant
from sqlalchemy import select, update

from .test_device_groups_and_policy_targets import _create_policy
from .test_policy_compiler_groups import _create_group


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_list_group_assignments_empty(client, db):
    group = _create_group(db, name="empty-list")
    db.commit()

    resp = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-groups/{group.id}/assignments"
    )
    assert resp.status_code == 200
    assert resp.json() == []


def test_upsert_group_assignment_create_and_update(client, db):
    group = _create_group(db, name="upsert-group")
    policy = _create_policy(db, name="upsert-policy", resource_name="UP", tenant_id=group.tenant_id)
    db.commit()

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 10, "mode": "audit"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["priority"] == 10
    assert body["mode"] == "audit"
    first_updated = _parse_dt(body["updated_at"])

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 20, "mode": "enforce", "active": False},
    )
    assert resp.status_code == 200
    updated = resp.json()
    assert updated["id"] == body["id"]
    assert updated["priority"] == 20
    assert updated["active"] is False
    assert _parse_dt(updated["updated_at"]) > first_updated

    assignment = db.get(PolicyAssignment, uuid.UUID(body["id"]))
    assert assignment is not None
    assert assignment.priority == 20
    assert assignment.mode == AssignmentMode.enforce
    assert assignment.active is False


def test_group_assignment_validation_errors(client, db):
    group = _create_group(db, name="validation-group")
    policy = _create_policy(
        db, name="validation-policy", resource_name="VAL", tenant_id=group.tenant_id
    )
    db.commit()

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": -1, "mode": "audit"},
    )
    assert resp.status_code == 400

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 1, "mode": "not-a-mode"},
    )
    assert resp.status_code == 400

    inactive_group = _create_group(db, name="inactive-group", is_active=False)
    db.commit()
    resp = client.put(
        f"/api/v1/admin/tenants/{inactive_group.tenant_id}/device-groups/{inactive_group.id}/assignments/{policy.id}",
        json={"priority": 1, "mode": "audit"},
    )
    assert resp.status_code == 409


def test_group_assignment_remove_and_include_inactive(client, db):
    group = _create_group(db, name="remove-group")
    policy = _create_policy(
        db, name="remove-policy", resource_name="REM", tenant_id=group.tenant_id
    )
    db.commit()

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 5, "mode": "audit"},
    )
    assert resp.status_code == 200

    resp = client.delete(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}"
    )
    assert resp.status_code == 204

    resp = client.delete(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}"
    )
    assert resp.status_code == 204

    resp = client.get(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments",
    )
    assert resp.status_code == 200
    assert resp.json() == []

    resp = client.get(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments",
        params={"include_inactive": "true"},
    )
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["active"] is False


def test_group_assignment_ordering_coalesce_and_id_desc(client, db):
    group = _create_group(db, name="ordering-group")
    policy_a = _create_policy(db, name="policy-a", resource_name="A", tenant_id=group.tenant_id)
    policy_b = _create_policy(db, name="policy-b", resource_name="B", tenant_id=group.tenant_id)
    db.commit()

    for policy in (policy_a, policy_b):
        resp = client.put(
            f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
            json={"priority": 50, "mode": "audit"},
        )
        assert resp.status_code == 200

    base_time = datetime.now(tz=timezone.utc)
    higher_id = uuid.UUID("00000000-0000-0000-0000-0000000000aa")
    lower_id = uuid.UUID("00000000-0000-0000-0000-000000000009")

    assignments = {
        row.policy_id: row
        for row in db.scalars(select(PolicyAssignment).where(PolicyAssignment.group_id == group.id))
    }
    assignment_a = assignments[policy_a.id]
    assignment_b = assignments[policy_b.id]

    db.execute(
        update(PolicyAssignment)
        .where(PolicyAssignment.id == assignment_a.id)
        .values(id=higher_id, created_at=base_time, updated_at=base_time)
    )
    db.execute(
        update(PolicyAssignment)
        .where(PolicyAssignment.id == assignment_b.id)
        .values(id=lower_id, created_at=base_time, updated_at=base_time)
    )
    db.commit()
    db.expire_all()

    resp = client.get(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments",
    )
    assert resp.status_code == 200
    items = resp.json()
    assert [uuid.UUID(it["id"]) for it in items] == [higher_id, lower_id]


def test_group_assignment_active_omitted_preserves_state(client, db):
    group = _create_group(db, name="active-omit")
    policy = _create_policy(
        db, name="active-omit-policy", resource_name="AO", tenant_id=group.tenant_id
    )
    db.commit()

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 7, "mode": "enforce", "active": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["active"] is False

    resp = client.put(
        f"/api/v1/admin/tenants/{group.tenant_id}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 8, "mode": "audit"},
    )
    assert resp.status_code == 200
    updated = resp.json()
    assert updated["priority"] == 8
    assert updated["mode"] == "audit"
    assert updated["active"] is False

    assignment = db.get(PolicyAssignment, uuid.UUID(updated["id"]))
    assert assignment is not None
    assert assignment.priority == 8
    assert assignment.mode == AssignmentMode.audit
    assert assignment.active is False


def test_group_assignment_cross_tenant_protection(client, db):
    other_tenant = Tenant(name="other")
    db.add(other_tenant)
    db.flush()

    foreign_group = _create_group(db, name="foreign-group", tenant_id=other_tenant.id)
    foreign_policy = _create_policy(
        db, name="foreign-policy", resource_name="F", tenant_id=other_tenant.id
    )
    local_group = _create_group(db, name="local-group")
    db.commit()

    resp = client.get(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-groups/{foreign_group.id}/assignments"
    )
    assert resp.status_code == 404

    resp = client.put(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-groups/{local_group.id}/assignments/{foreign_policy.id}",
        json={"priority": 1, "mode": "audit"},
    )
    assert resp.status_code == 404
