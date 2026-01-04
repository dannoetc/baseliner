import uuid
from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    AssignmentMode,
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    Policy,
    PolicyAssignment,
    Tenant,
)
from baseliner_server.services.policy_compiler import compile_effective_policy


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(db, *, device_key: str, tenant_id: uuid.UUID = DEFAULT_TENANT_ID) -> Device:
    d = Device(
        tenant_id=tenant_id,
        device_key=device_key,
        hostname=f"host-{device_key}",
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version="0.1.0-dev",
        tags={},
        enrolled_at=_utcnow(),
        last_seen_at=_utcnow(),
        auth_token_hash="testhash",
    )
    db.add(d)
    db.flush()
    return d


def _create_policy(
    db,
    *,
    name: str,
    resource_name: str,
    tenant_id: uuid.UUID = DEFAULT_TENANT_ID,
) -> Policy:
    p = Policy(
        tenant_id=tenant_id,
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": f"pkg-{name}",
                    "package_id": f"pkg-{name}",
                    "ensure": "present",
                    "name": resource_name,
                }
            ]
        },
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def _create_group(
    db,
    *,
    name: str,
    tenant_id: uuid.UUID = DEFAULT_TENANT_ID,
    is_active: bool = True,
) -> DeviceGroup:
    g = DeviceGroup(
        tenant_id=tenant_id,
        name=name,
        description=None,
        is_active=is_active,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(g)
    db.flush()
    return g


def _add_membership(
    db, *, tenant_id: uuid.UUID, group_id: uuid.UUID, device_id: uuid.UUID
) -> DeviceGroupMembership:
    m = DeviceGroupMembership(
        tenant_id=tenant_id,
        group_id=group_id,
        device_id=device_id,
        created_at=_utcnow(),
    )
    db.add(m)
    db.flush()
    return m


def _assign_group_policy(
    db,
    *,
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    policy_id: uuid.UUID,
    priority: int,
) -> PolicyAssignment:
    a = PolicyAssignment(
        tenant_id=tenant_id,
        group_id=group_id,
        policy_id=policy_id,
        mode=AssignmentMode.enforce,
        priority=priority,
        created_at=_utcnow(),
    )
    db.add(a)
    db.flush()
    return a


def _assign_device_policy(
    db,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    policy_id: uuid.UUID,
    priority: int,
) -> PolicyAssignment:
    a = PolicyAssignment(
        tenant_id=tenant_id,
        device_id=device_id,
        policy_id=policy_id,
        mode=AssignmentMode.enforce,
        priority=priority,
        created_at=_utcnow(),
    )
    db.add(a)
    db.flush()
    return a


def _first_resource_name(snap) -> str:
    res = (snap.policy or {}).get("resources") or []
    assert res, "policy resources empty"
    return str(res[0].get("name") or "")


def test_group_assignment_applied_then_removed(db):
    d = _create_device(db, device_key="DEV-GROUP")
    p = _create_policy(db, name="group-pol", resource_name="FROM-GROUP")
    g = _create_group(db, name="group-a")
    _add_membership(db, tenant_id=g.tenant_id, group_id=g.id, device_id=d.id)
    _assign_group_policy(db, tenant_id=g.tenant_id, group_id=g.id, policy_id=p.id, priority=100)
    db.commit()

    snap = compile_effective_policy(db, d)
    assert _first_resource_name(snap) == "FROM-GROUP"

    db.query(DeviceGroupMembership).filter_by(group_id=g.id, device_id=d.id).delete()
    db.commit()

    snap = compile_effective_policy(db, d)
    assert (snap.policy or {}).get("resources") == []

    g.is_active = False
    db.add(g)
    db.commit()

    snap = compile_effective_policy(db, d)
    assert (snap.policy or {}).get("resources") == []


def test_device_assignment_beats_group_at_same_priority(db):
    d = _create_device(db, device_key="DEV-TIE")
    p_group = _create_policy(db, name="group-pol", resource_name="FROM-GROUP")
    p_device = _create_policy(db, name="device-pol", resource_name="FROM-DEVICE")
    g = _create_group(db, name="group-b")
    _add_membership(db, tenant_id=g.tenant_id, group_id=g.id, device_id=d.id)
    _assign_group_policy(
        db, tenant_id=g.tenant_id, group_id=g.id, policy_id=p_group.id, priority=100
    )
    _assign_device_policy(
        db, tenant_id=d.tenant_id, device_id=d.id, policy_id=p_device.id, priority=100
    )
    db.commit()

    snap = compile_effective_policy(db, d)
    assert _first_resource_name(snap) == "FROM-DEVICE"


def test_priority_overrides_target_type(db):
    d = _create_device(db, device_key="DEV-PRIO")
    p_group = _create_policy(db, name="group-high", resource_name="FROM-GROUP")
    p_device = _create_policy(db, name="device-low", resource_name="FROM-DEVICE")
    g = _create_group(db, name="group-c")
    _add_membership(db, tenant_id=g.tenant_id, group_id=g.id, device_id=d.id)
    _assign_group_policy(
        db, tenant_id=g.tenant_id, group_id=g.id, policy_id=p_group.id, priority=200
    )
    _assign_device_policy(
        db, tenant_id=d.tenant_id, device_id=d.id, policy_id=p_device.id, priority=100
    )
    db.commit()

    snap = compile_effective_policy(db, d)
    assert _first_resource_name(snap) == "FROM-GROUP"


def test_cross_tenant_group_memberships_ignored(db):
    other_tenant = Tenant(id=uuid.uuid4(), name="other", is_active=True, created_at=_utcnow())
    db.add(other_tenant)
    db.flush()

    d = _create_device(db, device_key="DEV-TENANT")
    p_other = _create_policy(
        db,
        name="other-pol",
        resource_name="FROM-OTHER",
        tenant_id=other_tenant.id,
    )
    g_other = _create_group(db, name="group-other", tenant_id=other_tenant.id)
    _add_membership(db, tenant_id=other_tenant.id, group_id=g_other.id, device_id=d.id)
    _assign_group_policy(
        db,
        tenant_id=other_tenant.id,
        group_id=g_other.id,
        policy_id=p_other.id,
        priority=500,
    )
    db.commit()

    snap = compile_effective_policy(db, d)
    assert (snap.policy or {}).get("resources") == []


def test_compiler_and_admin_ordering_agree_on_top_assignment(
    client, db, assignment_ordering_scenario
):
    device = assignment_ordering_scenario["device"]
    assignments_by_id = assignment_ordering_scenario["assignments_by_id"]
    top_expected_id = assignment_ordering_scenario["expected_order_ids"][0]
    top_assignment = assignments_by_id[top_expected_id]

    snap = compile_effective_policy(db, device)
    compile_assignments = snap.meta.get("compile", {}).get("assignments") or []
    assert compile_assignments, "compile metadata missing assignments"
    assert compile_assignments[0]["assignment_id"] == str(top_expected_id)

    resp = client.get(f"/api/v1/admin/devices/{device.id}/assignments")
    assert resp.status_code == 200
    assignments = resp.json()["assignments"]
    assert assignments, "admin assignments empty"

    first_admin = assignments[0]
    assert first_admin["policy_id"] == str(top_assignment.policy_id)
    assert int(first_admin["priority"]) == int(top_assignment.priority)
