import uuid
from datetime import datetime, timedelta, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AssignmentMode,
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    Policy,
    PolicyAssignment,
    PolicyGroupAssignment,
)
from baseliner_server.services.policy_compiler import compile_effective_policy


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(db, *, key: str, tenant_id=DEFAULT_TENANT_ID) -> Device:
    d = Device(
        tenant_id=tenant_id,
        device_key=key,
        hostname=f"host-{key}",
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version="0.1.0",
        tags={},
        enrolled_at=_utcnow(),
        last_seen_at=_utcnow(),
        auth_token_hash="test",
    )
    db.add(d)
    db.flush()
    return d


def _create_policy(db, *, name: str, resource_name: str, tenant_id=DEFAULT_TENANT_ID) -> Policy:
    p = Policy(
        tenant_id=tenant_id,
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={"resources": [{"type": "winget.package", "id": name, "name": resource_name}]},
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def _first_resource_name(snap) -> str:
    return (snap.policy or {}).get("resources", [{}])[0].get("name")


def test_device_group_crud_and_membership(client, db):
    tenant_id = DEFAULT_TENANT_ID

    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups",
        json={"name": "eng", "description": "engineering"},
    )
    assert r.status_code == 200
    group_id = r.json()["id"]

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups")
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["name"] == "eng"

    r = client.patch(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}",
        json={"name": "eng-updated", "description": "updated"},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "eng-updated"

    dev = _create_device(db, key="DEV-GRP")
    db.commit()

    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships",
        json={"device_ids": [str(dev.id)]},
    )
    assert r.status_code == 201
    created = r.json()
    assert len(created) == 1
    assert created[0]["device_id"] == str(dev.id)
    assert created[0]["group_id"] == group_id

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships")
    assert r.status_code == 200
    memberships = r.json()
    assert len(memberships) == 1
    assert memberships[0]["device_id"] == str(dev.id)

    r = client.delete(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships/{dev.id}",
    )
    assert r.status_code == 204

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships")
    assert r.status_code == 200
    assert r.json() == []

    # Isolation: a group from a different tenant should not be visible
    other_tenant = uuid.uuid4()
    other_group = DeviceGroup(
        tenant_id=other_tenant,
        name="other",
        description=None,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(other_group)
    db.commit()

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{other_group.id}")
    assert r.status_code == 404

    r = client.delete(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}")
    assert r.status_code == 200
    assert r.json()["id"] == group_id

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups")
    assert r.status_code == 200
    assert r.json()["items"] == []


def test_device_group_membership_rejects_cross_tenant_devices(client, db):
    tenant_id = DEFAULT_TENANT_ID

    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups",
        json={"name": "isolation", "description": None},
    )
    assert r.status_code == 200
    group_id = r.json()["id"]

    other_device = _create_device(db, key="CROSS", tenant_id=uuid.uuid4())
    db.commit()

    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships",
        json={"device_ids": [str(other_device.id)]},
    )
    assert r.status_code == 404

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships")
    assert r.status_code == 200
    assert r.json() == []


def test_device_group_members_endpoint_removed(client, db):
    tenant_id = DEFAULT_TENANT_ID
    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups",
        json={"name": "obsolete", "description": None},
    )
    assert r.status_code == 200
    group_id = r.json()["id"]

    device = _create_device(db, key="MISSING-MEMBERS-ROUTE")
    db.commit()

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/members")
    assert r.status_code == 404

    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/members",
        json={"device_ids": [str(device.id)]},
    )
    assert r.status_code == 404

    r = client.delete(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/members/{device.id}",
    )
    assert r.status_code == 404


def test_device_group_membership_cross_tenant_rejected(client, db):
    tenant_id = DEFAULT_TENANT_ID
    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups",
        json={"name": "cross-tenant", "description": None},
    )
    assert r.status_code == 200
    group_id = r.json()["id"]

    other_tenant = uuid.uuid4()
    other_device = _create_device(db, key="OTHER-TENANT", tenant_id=other_tenant)
    db.commit()

    r = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships",
        json={"device_ids": [str(other_device.id)]},
    )
    assert r.status_code == 404

    r = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships")
    assert r.status_code == 200
    assert r.json() == []


def test_policy_resolution_prefers_device_assignment(db):
    device = _create_device(db, key="RESOLVE-DEVICE")
    group = DeviceGroup(
        tenant_id=device.tenant_id,
        name="prefers-device",
        description=None,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(group)
    db.flush()
    db.add(
        DeviceGroupMembership(
            tenant_id=device.tenant_id,
            group_id=group.id,
            device_id=device.id,
            created_at=_utcnow(),
        )
    )

    direct_policy = _create_policy(db, name="direct", resource_name="DIRECT")
    group_policy = _create_policy(db, name="group", resource_name="GROUP")

    db.add(
        PolicyAssignment(
            tenant_id=device.tenant_id,
            device_id=device.id,
            policy_id=direct_policy.id,
            mode=AssignmentMode.enforce,
            priority=50,
            created_at=_utcnow(),
        )
    )
    db.add(
        PolicyGroupAssignment(
            tenant_id=device.tenant_id,
            group_id=group.id,
            policy_id=group_policy.id,
            priority=50,
            created_at=_utcnow(),
            updated_at=_utcnow(),
        )
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    assert _first_resource_name(snap) == "DIRECT"


def test_policy_resolution_uses_latest_group_assignment(db):
    device = _create_device(db, key="RESOLVE-GROUP")
    group = DeviceGroup(
        tenant_id=device.tenant_id,
        name="group-only",
        description=None,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(group)
    db.flush()
    db.add(
        DeviceGroupMembership(
            tenant_id=device.tenant_id,
            group_id=group.id,
            device_id=device.id,
            created_at=_utcnow(),
        )
    )

    old_policy = _create_policy(db, name="old", resource_name="OLD")
    new_policy = _create_policy(db, name="new", resource_name="NEW")

    base_time = _utcnow()
    db.add(
        PolicyGroupAssignment(
            tenant_id=device.tenant_id,
            group_id=group.id,
            policy_id=old_policy.id,
            created_at=base_time,
            updated_at=base_time,
        )
    )
    db.add(
        PolicyGroupAssignment(
            tenant_id=device.tenant_id,
            group_id=group.id,
            policy_id=new_policy.id,
            created_at=base_time + timedelta(seconds=5),
            updated_at=base_time + timedelta(seconds=5),
        )
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    assert _first_resource_name(snap) == "NEW"


def test_group_assignment_applies_when_no_device_assignment(db):
    device = _create_device(db, key="RESOLVE-GROUP-ONLY")
    group = DeviceGroup(
        tenant_id=device.tenant_id,
        name="group-only-apply",
        description=None,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(group)
    db.flush()
    db.add(
        DeviceGroupMembership(
            tenant_id=device.tenant_id,
            group_id=group.id,
            device_id=device.id,
            created_at=_utcnow(),
        )
    )

    policy = _create_policy(db, name="group-only-policy", resource_name="FROM-GROUP")
    db.add(
        PolicyGroupAssignment(
            tenant_id=device.tenant_id,
            group_id=group.id,
            policy_id=policy.id,
            created_at=_utcnow(),
            updated_at=_utcnow(),
        )
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    assert _first_resource_name(snap) == "FROM-GROUP"


def test_admin_list_device_assignments_ordering_matches_compiler(
    client, db, assignment_ordering_scenario
):
    device = assignment_ordering_scenario["device"]
    expected_ids = assignment_ordering_scenario["expected_order_ids"]
    assignments_by_id = assignment_ordering_scenario["assignments_by_id"]

    expected_policy_ids = [str(assignments_by_id[i].policy_id) for i in expected_ids]
    expected_priorities = [int(assignments_by_id[i].priority) for i in expected_ids]

    resp = client.get(f"/api/v1/admin/devices/{device.id}/assignments")
    assert resp.status_code == 200
    body = resp.json()
    assignments = body["assignments"]

    assert len(assignments) == len(expected_ids)
    assert [a["policy_id"] for a in assignments] == expected_policy_ids
    assert [a["priority"] for a in assignments] == expected_priorities

    snap = compile_effective_policy(db, device)
    compile_assignments = snap.meta.get("compile", {}).get("assignments") or []

    assert [str(a["policy_id"]) for a in compile_assignments] == expected_policy_ids
    assert [a["target_type"] for a in compile_assignments] == assignment_ordering_scenario[
        "expected_target_types"
    ]


def test_admin_debug_device_bundle_assignment_ordering_matches_compiler(
    client, assignment_ordering_scenario
):
    device = assignment_ordering_scenario["device"]
    expected_ids = assignment_ordering_scenario["expected_order_ids"]
    assignments_by_id = assignment_ordering_scenario["assignments_by_id"]

    resp = client.get(f"/api/v1/admin/devices/{device.id}/debug")
    assert resp.status_code == 200
    payload = resp.json()
    assignments = payload["assignments"]

    assert [a["assignment_id"] for a in assignments] == [str(i) for i in expected_ids]

    resolved_target_types = [
        "device" if assignments_by_id[uuid.UUID(a["assignment_id"])].device_id else "device_group"
        for a in assignments
    ]
    assert resolved_target_types == assignment_ordering_scenario["expected_target_types"]
